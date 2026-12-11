"""Droits par module (créer / modifier / supprimer), confidentialité des données, fiches de membres, site public, photos de partenaires."""
import io
import unittest

from PIL import Image

from common import TODAY, Env

ROLES = ["lecteur", "contributeur", "tresorier", "secretaire", "president"]
NOMS = {"lecteur": "lect1", "contributeur": "contr1", "tresorier": "caisse", "secretaire": "secr1"}
LARGE = {"contributeur", "tresorier", "secretaire", "president"}
# Politique voulue, écrite à la main (et non déduite du code) : qui peut créer / modifier / supprimer dans chaque module.
CREER = {"activites": LARGE, "partenaires": LARGE, "projets": LARGE, "ressources": LARGE, "courriers": {"secretaire", "president"}, "reunions": {"secretaire", "president"},
         "membres": {"tresorier"}, "finances": {"tresorier"}, "transactions": set()}
MODIFIER = {**CREER, "membres": LARGE}
SUPPRIMER = {c: {"president"} for c in CREER}
SUPPRIMER["finances"] = {"tresorier"}


def echantillon(m, col):
    """Une fiche valide pour ce module, fabriquée à partir de la définition des champs."""
    out = {}
    for k, ty in m.FIELDS[col].items():
        if (col, k) in m.ENUMS:
            out[k] = m.ENUMS[(col, k)][0][0]
        elif ty == "n":
            out[k] = 10
        elif k in ("date", "echeance", "date_adhesion"):
            out[k] = TODAY
        elif k in ("image", "publie", "exercice", "projet", "reference"):
            out[k] = "" if k != "publie" else "Non"
        else:
            out[k] = "Valeur " + k
    return out


class DroitsParModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = Env()
        cls.m = cls.e.m
        cls.c = {"president": cls.e.pres}
        for role, name in NOMS.items():
            cls.c[role] = cls.e.user(name, role)

    def test_creer(self):
        for col, ok in CREER.items():
            for role in ROLES:
                r = self.c[role].post(f"/api/c/{col}", json=echantillon(self.m, col))
                self.assertEqual(r.status_code, 201 if role in ok else 403, f"créer {col} en tant que {role} : {r.get_json()}")

    def test_modifier(self):
        for col in CREER:
            if col == "transactions":
                continue
            owner = sorted(CREER[col])[0]
            rid = self.c[owner].post(f"/api/c/{col}", json=echantillon(self.m, col)).get_json()["id"]
            for role in ROLES:
                fiche = echantillon(self.m, col)
                r = self.c[role].put(f"/api/c/{col}/{rid}", json=fiche)
                self.assertEqual(r.status_code, 200 if role in MODIFIER[col] else 403, f"modifier {col} en tant que {role} : {r.get_json()}")

    def test_supprimer(self):
        for col in CREER:
            if col == "transactions":
                continue
            for role in ROLES:
                owner = sorted(CREER[col])[0]
                rid = self.c[owner].post(f"/api/c/{col}", json=echantillon(self.m, col)).get_json()["id"]
                r = self.c[role].delete(f"/api/c/{col}/{rid}")
                self.assertEqual(r.status_code, 200 if role in SUPPRIMER[col] else 403, f"supprimer {col} en tant que {role} : {r.get_json()}")
                if role not in SUPPRIMER[col]:
                    self.c[owner if owner in SUPPRIMER[col] else sorted(SUPPRIMER[col])[0]].delete(f"/api/c/{col}/{rid}")   # nettoyage

    def test_inconnu_donne_404_et_non_un_faux_ok(self):
        for col in CREER:
            if col == "transactions":
                continue
            for role in sorted(MODIFIER[col]):
                self.assertEqual(self.c[role].put(f"/api/c/{col}/inconnu", json=echantillon(self.m, col)).status_code, 404, f"modifier {col}/{role}")
            for role in sorted(SUPPRIMER[col]):
                self.assertEqual(self.c[role].delete(f"/api/c/{col}/inconnu").status_code, 404, f"supprimer {col}/{role}")   # avant : « ok » + journal trompeur
        self.assertNotIn("inconnu", str(self.e.pres.get("/api/audit").get_json()))

    def test_module_inexistant_et_anciens_apports(self):
        self.assertEqual(self.c["president"].post("/api/c/inexistant", json={}).status_code, 404)
        self.assertEqual(self.c["president"].put("/api/c/inexistant/x", json={}).status_code, 404)
        self.assertEqual(self.c["president"].post("/api/c/transactions", json=echantillon(self.m, "transactions")).status_code, 403)   # remplacé par les contributions

    def test_un_nombre_vide_reste_zero(self):
        for valeur in ("", None, 0, "0"):
            r = self.c["contributeur"].post("/api/c/activites", json={**echantillon(self.m, "activites"), "presents": valeur})
            self.assertEqual((r.status_code, r.get_json()["presents"]), (201, 0), repr(valeur))

    def test_valeurs_invalides_refusees(self):
        for col, champ, valeur in (("projets", "statut", "Inventé"), ("activites", "statut", "Inventé"), ("partenaires", "type", "Inventé"), ("membres", "statut", "Inventé"),
                                   ("projets", "budget", "abc"), ("projets", "budget", "4OO000"), ("projets", "budget", -5), ("projets", "budget", [1]), ("projets", "budget", "inf"),
                                   ("activites", "presents", "beaucoup"), ("finances", "montant", "12 000"), ("finances", "montant", "abc"), ("finances", "type", "Inventé")):
            fiche = {**echantillon(self.m, col), champ: valeur}
            owner = sorted(CREER[col])[0]
            self.assertEqual(self.c[owner].post(f"/api/c/{col}", json=fiche).status_code, 400, f"{col}.{champ}={valeur!r}")


class ConfidentialiteDesDonnees(unittest.TestCase):
    """Chaque rôle ne reçoit que les modules qui le concernent : aucun secret ne doit fuir dans /api/data."""

    @classmethod
    def setUpClass(cls):
        cls.e = Env()
        cls.m = cls.e.m
        cls.c = {"president": cls.e.pres}
        for role, name in NOMS.items():
            cls.c[role] = cls.e.user(name, role)
        for col, role, champ, mot in (("finances", "tresorier", "libelle", "SECRET-FINANCES"), ("courriers", "secretaire", "objet", "SECRET-COURRIER"),
                                      ("reunions", "secretaire", "titre", "SECRET-REUNION")):
            fiche = {**echantillon(cls.m, col), champ: mot}
            r = cls.c[role].post(f"/api/c/{col}", json=fiche)
            assert r.status_code == 201, r.get_json()

    def texte(self, role):
        return self.c[role].get("/api/data").get_data(as_text=True)

    def test_chaque_role_voit_ce_qui_le_concerne(self):
        voit = {"president": {"SECRET-FINANCES", "SECRET-COURRIER", "SECRET-REUNION"}, "tresorier": {"SECRET-FINANCES"}, "secretaire": {"SECRET-COURRIER", "SECRET-REUNION"},
                "contributeur": set(), "lecteur": set()}
        for role, attendu in voit.items():
            texte = self.texte(role)
            for mot in ("SECRET-FINANCES", "SECRET-COURRIER", "SECRET-REUNION"):
                self.assertEqual(mot in texte, mot in attendu, f"{role} / {mot}")

    def test_champs_de_gouvernance_reserves(self):
        for role in ROLES:
            d = self.c[role].get("/api/data").get_json()
            self.assertEqual("_gov" in d, role in ("president", "tresorier"), role)
            self.assertEqual("_mandate" in d, role in ("president", "tresorier"), role)
            self.assertEqual("_snapshot" in d, role == "president", role)

    def test_aucun_hachage_ni_compte_dans_les_donnees(self):
        for role in ROLES:
            texte = self.texte(role)
            for interdit in ("password_hash", "scrypt:", "secret_enc", "VAULT_KEY", "SECRET_KEY"):
                self.assertNotIn(interdit, texte, f"{role} / {interdit}")

    def test_les_modifications_recentes_respectent_aussi_les_droits(self):
        for role in ("contributeur", "lecteur"):
            recents = self.c[role].get("/api/data").get_json()["_recent"]
            self.assertFalse(any(x["col"] in ("finances", "courriers", "reunions") for x in recents), role)


class FichesDeMembres(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.tre = self.e.user("caisse", "tresorier")
        self.con = self.e.user("contr1", "contributeur")
        self.fiche = {"nom": "Kone", "prenoms": "Awa", "promotion": "2025", "telephone": "+2250102030405", "fonction": "Membre", "statut": "Actif",
                      "attendu": 5000, "paye": 5000, "date_adhesion": "2026-01-10", "exercice": "2026"}
        r = self.tre.post("/api/c/membres", json=self.fiche)
        self.assertEqual(r.status_code, 201, r.get_json())
        self.mid = r.get_json()["id"]

    def membre(self):
        return {x["id"]: x for x in self.e.pres.get("/api/data").get_json()["membres"]}[self.mid]

    def test_champs_financiers_et_statut_proteges_pour_un_contributeur(self):
        r = self.con.put(f"/api/c/membres/{self.mid}", json={**self.fiche, "nom": "Koné", "telephone": "+2250909090909", "paye": 999999, "attendu": 1, "exercice": "1999",
                                                             "date_adhesion": "1999-01-01", "statut": "Ancien membre"})
        self.assertEqual(r.status_code, 200, r.get_json())
        m = self.membre()
        self.assertEqual((m["nom"], m["telephone"]), ("Koné", "+2250909090909"))                      # l'état civil se corrige
        self.assertEqual((m["paye"], m["attendu"], m["exercice"], m["date_adhesion"], m["statut"]), (5000, 5000, "2026", "2026-01-10", "Actif"))   # pas la trésorerie

    def test_le_president_change_le_statut_mais_pas_les_montants(self):
        r = self.e.pres.put(f"/api/c/membres/{self.mid}", json={**self.fiche, "statut": "Suspendu", "paye": 1})
        self.assertEqual(r.status_code, 200)
        m = self.membre()
        self.assertEqual((m["statut"], m["paye"]), ("Suspendu", 5000))

    def test_le_tresorier_gere_les_montants(self):
        self.assertEqual(self.tre.put(f"/api/c/membres/{self.mid}", json={**self.fiche, "paye": 2000, "statut": "Inactif"}).status_code, 200)
        m = self.membre()
        self.assertEqual((m["paye"], m["statut"]), (2000, "Inactif"))

    def test_sans_tresorier_le_president_gere_tout(self):
        e = Env()
        r = e.pres.post("/api/c/membres", json=self.fiche)
        self.assertEqual(r.status_code, 201)
        mid = r.get_json()["id"]
        self.assertEqual(e.pres.put(f"/api/c/membres/{mid}", json={**self.fiche, "paye": 100}).status_code, 200)
        self.assertEqual({x["id"]: x for x in e.pres.get("/api/data").get_json()["membres"]}[mid]["paye"], 100)

    def test_nouvelle_adhesion_reservee_a_la_tresorerie(self):
        r = self.con.post("/api/c/membres", json=self.fiche)
        self.assertEqual(r.status_code, 403)
        self.assertIn("trésorerie", r.get_json()["error"])


class SitePublic(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.con = self.e.user("contr1", "contributeur")
        self.anon = self.e.m.app.test_client()
        self.base = {"nom": "Forage de Bonoua", "responsable": "Awa Kone", "echeance": "2026-12-31", "statut": "En cours", "budget": 400000, "avancement": 60,
                     "lieu": "Bonoua", "description": "Un forage pour le village", "image": ""}

    def creer(self, client=None, **kw):
        r = (client or self.pres).post("/api/c/projets", json={**self.base, **kw})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def publics(self):
        return self.anon.get("/api/public/projets").get_json()

    def test_seul_un_projet_publie_par_le_president_est_visible_sans_connexion(self):
        self.creer(publie="Non")
        self.assertEqual(self.publics(), [])
        pid = self.creer(publie="Oui", nom="Visible")
        self.assertEqual([p["id"] for p in self.publics()], [pid])
        self.creer(client=self.con, publie="Oui", nom="Tentative d'un contributeur")      # le contributeur ne publie pas
        self.assertEqual([p["nom"] for p in self.publics()], ["Visible"])

    def test_seuls_les_champs_publics_sortent(self):
        self.creer(publie="Oui")
        p = self.publics()[0]
        self.assertEqual(sorted(p), sorted(["id", "nom", "description", "lieu", "echeance", "statut", "image"]))
        texte = self.anon.get("/api/public/projets").get_data(as_text=True)
        for interdit in ("400000", "Awa Kone", "budget", "avancement", "responsable", "publie"):
            self.assertNotIn(interdit, texte, interdit)

    def test_projet_annule_ou_retire_disparait(self):
        pid = self.creer(publie="Oui")
        self.pres.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Oui", "statut": "Annulée"})
        self.assertEqual(self.publics(), [])
        self.pres.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Oui", "statut": "En cours"})
        self.assertEqual(len(self.publics()), 1)
        self.pres.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Non"})
        self.assertEqual(self.publics(), [])
        self.pres.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Oui"})
        self.pres.delete(f"/api/c/projets/{pid}")
        self.assertEqual(self.publics(), [])

    def test_modifier_un_projet_publie_le_remet_hors_ligne_sauf_champ_interne(self):
        pid = self.creer(publie="Oui")
        r = self.con.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Oui", "budget": 500000, "avancement": 70, "responsable": "Autre"})  # champs internes seulement
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.publics()), 1)                                           # reste en ligne
        r = self.con.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Oui", "description": "Texte modifié par un contributeur"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["publie"], "Non")
        self.assertEqual(self.publics(), [])                                                # retiré tant que le président n'a pas revalidé
        self.assertIn("Projet retiré du site public", str(self.pres.get("/api/audit").get_json()))
        self.pres.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Oui", "description": "Texte modifié par un contributeur"})
        self.assertEqual(self.publics()[0]["description"], "Texte modifié par un contributeur")   # le président republie

    def test_un_contributeur_ne_peut_pas_publier_un_projet_existant(self):
        pid = self.creer(publie="Non")
        self.con.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Oui"})
        self.assertEqual(self.publics(), [])

    def test_le_president_garde_le_projet_en_ligne_en_le_modifiant(self):
        pid = self.creer(publie="Oui")
        self.pres.put(f"/api/c/projets/{pid}", json={**self.base, "publie": "Oui", "description": "Nouveau texte"})
        self.assertEqual(self.publics()[0]["description"], "Nouveau texte")

    def test_tri_par_echeance_et_en_tetes(self):
        self.creer(publie="Oui", nom="C", echeance="")
        self.creer(publie="Oui", nom="B", echeance="2027-01-01")
        self.creer(publie="Oui", nom="A", echeance="2026-06-01")
        r = self.anon.get("/api/public/projets")
        self.assertEqual([p["nom"] for p in r.get_json()], ["A", "B", "C"])                  # sans échéance : à la fin
        self.assertEqual(r.headers["Cache-Control"], "public, max-age=60")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("application/json", r.headers["Content-Type"])

    def test_texte_pirate_reste_du_texte(self):
        self.creer(publie="Oui", nom="<script>alert(1)</script>", description='"><img src=x onerror=alert(1)>')
        r = self.anon.get("/api/public/projets")
        self.assertIn("application/json", r.headers["Content-Type"])                         # servi en JSON : jamais interprété comme une page
        self.assertEqual(r.get_json()[0]["nom"], "<script>alert(1)</script>")

    def test_la_page_publique_ne_lit_que_les_projets(self):
        self.creer(publie="Oui")
        self.e.m.store.records = lambda: (_ for _ in ()).throw(AssertionError("la page publique ne doit pas lire toute la base"))
        self.assertEqual(len(self.publics()), 1)


def png(size=(8, 8)):
    b = io.BytesIO()
    Image.new("RGB", size, (31, 111, 235)).save(b, "PNG")
    return b.getvalue()


class PhotosPartenaires(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.con = self.e.user("contr1", "contributeur")
        self.lec = self.e.user("lect1", "lecteur")
        self.pid = self.e.partner()

    def put(self, data, name="photo.png", client=None, pid=None):
        return (client or self.con).put(f"/api/partners/{pid or self.pid}/photo", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")

    def test_envoi_lecture_et_cache(self):
        data = png()
        r = self.put(data)
        self.assertEqual(r.status_code, 200, r.get_json())
        v = r.get_json()["v"]
        g = self.lec.get(f"/api/partners/{self.pid}/photo")                                    # un lecteur peut la voir
        self.assertEqual((g.status_code, g.mimetype, g.data), (200, "image/png", data))
        self.assertEqual(g.headers["Cache-Control"], "private, no-cache")
        self.assertEqual(self.lec.get(f"/api/partners/{self.pid}/photo", headers={"If-None-Match": g.headers["ETag"]}).status_code, 304)
        self.assertEqual(self.put(png((9, 9))).get_json()["v"] != v, True)                     # nouvelle photo : nouvelle version
        self.assertIn("Photo de partenaire enregistrée", str(self.pres.get("/api/audit").get_json()))

    def test_formats_et_tailles_refuses(self):
        for data, name in ((b"<html><script>x</script></html>", "photo.png"), (b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', "photo.svg"), (b"GIF89a" + b"\x00" * 20, "photo.gif"), (b"", "photo.png")):
            self.assertEqual(self.put(data, name).status_code, 400, name)
        r = self.put(b"\x89PNG\r\n\x1a\n" + b"x" * (2 * 1024 * 1024 + 10))
        self.assertEqual(r.status_code, 400)
        self.assertIn("2 Mo", r.get_json()["error"])
        self.assertEqual(self.con.put(f"/api/partners/{self.pid}/photo", data={}, content_type="multipart/form-data").status_code, 400)
        self.assertEqual(self.lec.get(f"/api/partners/{self.pid}/photo").status_code, 404)     # rien n'a été enregistré

    def test_partenaire_inconnu_et_droits(self):
        self.assertEqual(self.put(png(), pid="inconnu").status_code, 404)
        self.assertEqual(self.put(png(), client=self.lec).status_code, 403)
        self.assertEqual(self.lec.get("/api/partners/inconnu/photo").status_code, 404)
        self.assertEqual(self.e.m.app.test_client().get(f"/api/partners/{self.pid}/photo").status_code, 401)

    def test_suppression_du_partenaire_supprime_sa_photo(self):
        self.put(png())
        self.assertEqual(self.pres.delete(f"/api/c/partenaires/{self.pid}").status_code, 200)
        self.assertEqual(self.lec.get(f"/api/partners/{self.pid}/photo").status_code, 404)


if __name__ == "__main__":
    unittest.main()

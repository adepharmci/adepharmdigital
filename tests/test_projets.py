"""Dépenses rattachées aux projets, référence de transaction (Mobile Money…) et suivi budgétaire."""
import unittest
from datetime import date

from test_2fa import load_app

PRES, PW = "pres", "MotDePasse2026ok"
TODAY = date.today().isoformat()


def fin(montant, type_="Dépense", projet="", reference="", **kw):
    return {"date": TODAY, "type": type_, "categorie": "Divers", "montant": montant, "libelle": "Test", "mode": "Wave",
            "reference": reference, "projet": projet, **kw}


class Calcul(unittest.TestCase):
    """budget_report seul, sans serveur."""

    @classmethod
    def setUpClass(cls):
        cls.m = load_app()

    def rep(self, projets, finances):
        return self.m.budget_report(projets, [(f"f{i}", f) for i, f in enumerate(finances)])

    def test_budget_depense_reste(self):
        r = self.rep([("p1", {"nom": "Forage", "budget": 100000, "statut": "En cours"})],
                     [fin(30000, projet="p1"), fin(20000, projet="p1"), fin(5000, "Recette", projet="p1")])
        p = r["items"][0]
        self.assertEqual((p["depense"], p["recette"], p["nb"], p["reste"], p["pct"], p["depasse"]), (50000, 5000, 3, 50000, 50, False))
        self.assertEqual(r["totaux"], {"budget": 100000, "depense": 50000})

    def test_depassement(self):
        p = self.rep([("p1", {"nom": "X", "budget": 100000})], [fin(120000, projet="p1")])["items"][0]
        self.assertEqual((p["depasse"], p["reste"], p["pct"]), (True, -20000, 120))

    def test_pile_au_budget_n_est_pas_un_depassement(self):
        p = self.rep([("p1", {"nom": "X", "budget": 1000})], [fin(1000, projet="p1")])["items"][0]
        self.assertEqual((p["depasse"], p["reste"], p["pct"]), (False, 0, 100))

    def test_sans_budget(self):
        p = self.rep([("p1", {"nom": "X", "budget": 0})], [fin(500, projet="p1")])["items"][0]
        self.assertEqual((p["pct"], p["depasse"], p["depense"]), (None, False, 500))

    def test_sans_projet_ne_compte_que_les_depenses(self):
        r = self.rep([("p1", {"nom": "X", "budget": 10})], [fin(700), fin(300), fin(9999, "Recette")])
        self.assertEqual(r["sans_projet"], {"depense": 1000, "nb": 2})  # la recette sans projet n'est pas une dépense non rattachée
        self.assertEqual(r["items"][0]["depense"], 0)

    def test_projet_disparu(self):
        r = self.rep([("p1", {"nom": "X", "budget": 10})], [fin(400, projet="fantome"), fin(100, "Recette", projet="fantome")])
        self.assertEqual(r["inconnu"], {"depense": 400, "nb": 2})
        self.assertEqual(r["totaux"]["depense"], 0)

    def test_montants_decimaux_et_donnees_anciennes(self):
        old = {"date": TODAY, "type": "Dépense", "montant": 100.5, "libelle": "ancienne écriture sans projet ni référence"}
        r = self.rep([("p1", {"nom": "X", "budget": 1000})], [fin(250.25, projet="p1"), fin(None, projet="p1"), old])
        self.assertEqual(r["items"][0]["depense"], 250.25)
        self.assertEqual(r["sans_projet"], {"depense": 100.5, "nb": 1})

    def test_aucun_projet(self):
        r = self.rep([], [fin(5)])
        self.assertEqual((r["items"], r["totaux"]), ([], {"budget": 0, "depense": 0}))


class Api(unittest.TestCase):
    def setUp(self):
        self.m = load_app()
        self.pres = self.m.app.test_client()
        self.assertEqual(self.pres.post("/api/login", json={"username": PRES, "password": PW}).status_code, 200)
        for name, pw, role in (("caisse", "Fonds2026Secure", "tresorier"), ("simple", "Passif2026Secure", "lecteur")):
            self.assertEqual(self.pres.post("/api/users", json={"username": name, "password": pw, "role": role}).status_code, 201)
        self.tre, self.lec = self.m.app.test_client(), self.m.app.test_client()
        self.tre.post("/api/login", json={"username": "caisse", "password": "Fonds2026Secure"})
        self.lec.post("/api/login", json={"username": "simple", "password": "Passif2026Secure"})
        self.pid = self.projet("Forage du village", 100000)

    def projet(self, nom, budget):
        r = self.pres.post("/api/c/projets", json={"nom": nom, "budget": budget, "statut": "En cours", "avancement": 10})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def depense(self, montant, ref="", projet=None, client=None):
        return (client or self.tre).post("/api/c/finances", json=fin(montant, projet=self.pid if projet is None else projet, reference=ref))

    def budget(self, client=None):
        r = (client or self.tre).get("/api/projets/budget")
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def mine(self, rep=None):
        return {i["id"]: i for i in (rep or self.budget())["items"]}[self.pid]

    # ------------------------------------------------------------------ rattachement et suivi
    def test_depense_rattachee_apparait_dans_le_budget(self):
        r = self.depense(30000, "OM-101")
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual((r.get_json()["projet"], r.get_json()["reference"]), (self.pid, "OM-101"))
        self.depense(20000, "OM-102")
        p = self.mine()
        self.assertEqual((p["depense"], p["reste"], p["pct"], p["nb"]), (50000, 50000, 50, 2))
        rows = {x["id"]: x for x in self.tre.get("/api/data").get_json()["finances"]}
        self.assertEqual(rows[r.get_json()["id"]]["reference"], "OM-101")  # les champs sont bien renvoyés à l'interface

    def test_projet_inexistant_refuse(self):
        r = self.depense(1000, projet="nexistepas")
        self.assertEqual(r.status_code, 404, r.get_json())
        self.assertEqual(self.depense(1000, projet="").status_code, 201)  # sans projet : permis

    def test_reference_normalisee_et_tronquee(self):
        r = self.depense(1000, ref="  OM   123  ")
        self.assertEqual(r.get_json()["reference"], "OM 123")
        self.assertEqual(len(self.depense(1000, ref="X" * 200).get_json()["reference"]), 60)

    # ------------------------------------------------------------------ doublons de référence
    def test_reference_en_double_refusee(self):
        self.assertEqual(self.depense(1000, "WAVE-9").status_code, 201)
        for ref in ("WAVE-9", "wave-9", "  Wave-9 "):
            r = self.depense(1000, ref)
            self.assertEqual(r.status_code, 409, ref)
            self.assertIn("duplicate_reference", r.get_json())
        self.assertIn("WAVE-9-2", self.depense(1000, "WAVE-9").get_json()["error"])   # le message propose un suffixe
        self.assertEqual(self.depense(1000, "WAVE-9-2").status_code, 201)
        self.assertEqual(self.depense(1000, "").status_code, 201)
        self.assertEqual(self.depense(1000, "").status_code, 201)                      # plusieurs écritures sans référence : permis

    def test_modifier_une_ecriture_ne_bloque_pas_sur_sa_propre_reference(self):
        rid = self.depense(1000, "OM-1").get_json()["id"]
        other = self.depense(2000, "OM-2").get_json()["id"]
        r = self.tre.put(f"/api/c/finances/{rid}", json=fin(1500, projet=self.pid, reference="OM-1"))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.tre.put(f"/api/c/finances/{rid}", json=fin(1500, projet=self.pid, reference="OM-2"))   # celle d'une autre écriture
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.tre.put(f"/api/c/finances/{other}", json=fin(2000, projet="", reference="OM-2")).status_code, 200)

    # ------------------------------------------------------------------ dépense au-dessus du seuil : toute la chaîne de validation
    def test_depense_au_dessus_du_seuil_validee_garde_projet_et_reference(self):
        self.m.store.add("config", "gouvernance", {"proof_required": False}, "test")
        data = fin(250000, projet=self.pid, reference="VIR-2026-77")
        r = self.tre.post("/api/c/finances", json=data)
        self.assertEqual((r.status_code, r.get_json().get("needs_validation")), (409, "depense"))
        v = self.tre.post("/api/validations", json={"kind": "depense", "motif": "Pompe immergée", "data": data})
        self.assertEqual(v.status_code, 201, v.get_json())
        vid = v.get_json()["id"]
        self.assertEqual(self.tre.post(f"/api/validations/{vid}/submit").status_code, 200)
        self.assertEqual(self.budget()["items"][0]["depense"], 0)                      # tant que ce n'est pas approuvé, rien n'est compté
        r = self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "approuver"})
        self.assertEqual(r.status_code, 200, r.get_json())
        p = self.mine()
        self.assertEqual((p["depense"], p["nb"], p["depasse"]), (250000, 1, True))     # 250 000 sur un budget de 100 000
        rec = [x for x in self.tre.get("/api/data").get_json()["finances"] if x.get("reference") == "VIR-2026-77"]
        self.assertEqual((len(rec), rec[0]["projet"]), (1, self.pid))

    def test_demande_avec_reference_deja_utilisee_refusee(self):
        self.m.store.add("config", "gouvernance", {"proof_required": False}, "test")
        self.assertEqual(self.depense(1000, "CH-5").status_code, 201)
        r = self.tre.post("/api/validations", json={"kind": "depense", "motif": "x", "data": fin(250000, projet=self.pid, reference="ch-5")})
        self.assertEqual(r.status_code, 409, r.get_json())

    def test_modification_detecte_un_vrai_changement_meme_sur_ancienne_ecriture(self):
        self.m.store.add("config", "gouvernance", {"proof_required": False}, "test")
        # écriture d'avant cette version : pas de champs « projet » ni « référence »
        self.m.store.add("finances", "ancien1", {"date": TODAY, "type": "Dépense", "categorie": "Divers", "montant": 5000, "libelle": "Ancienne", "mode": "Espèces"}, "x")
        same = {"date": TODAY, "type": "Dépense", "categorie": "Divers", "montant": 5000, "libelle": "Ancienne", "mode": "Espèces", "reference": "", "projet": ""}
        r = self.tre.post("/api/validations", json={"kind": "modification", "target": "ancien1", "motif": "Aucun changement", "data": same})
        self.assertEqual(r.status_code, 400, r.get_json())                              # avant la correction : « changement » imaginaire
        self.assertIn("Aucune modification", r.get_json()["error"])
        r = self.tre.post("/api/validations", json={"kind": "modification", "target": "ancien1", "motif": "Rattacher au projet", "data": {**same, "projet": self.pid}})
        self.assertEqual(r.status_code, 201, r.get_json())

    # ------------------------------------------------------------------ suppression d'un projet
    def test_projet_avec_ecritures_non_supprimable(self):
        rid = self.depense(1000, "A-1").get_json()["id"]
        r = self.pres.delete(f"/api/c/projets/{self.pid}")
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertIn("1 écriture", r.get_json()["error"])
        self.assertIsNotNone(self.m.store.get("projets", self.pid))
        self.tre.put(f"/api/c/finances/{rid}", json=fin(1000, projet="", reference="A-1"))        # on détache l'écriture
        self.assertEqual(self.pres.delete(f"/api/c/projets/{self.pid}").status_code, 200)
        self.assertEqual(self.pres.delete(f"/api/c/projets/{self.projet('Vide', 1)}").status_code, 200)

    # ------------------------------------------------------------------ droits
    def test_droits_du_suivi_budgetaire(self):
        self.assertEqual(self.lec.get("/api/projets/budget").status_code, 403)
        self.assertEqual(self.budget(self.pres)["totaux"]["budget"], 100000)

    def test_le_site_public_n_expose_ni_budget_ni_depenses(self):
        self.pres.put(f"/api/c/projets/{self.pid}", json={"nom": "Forage du village", "budget": 100000, "statut": "En cours", "avancement": 10, "publie": "Oui"})
        self.depense(30000, "OM-9")
        pub = self.m.app.test_client().get("/api/public/projets")
        self.assertEqual(pub.status_code, 200)
        txt = pub.get_data(as_text=True)
        self.assertIn("Forage du village", txt)
        for secret in ("100000", "30000", "OM-9", "budget", "depense", "reference"):
            self.assertNotIn(secret, txt, secret)

    # ------------------------------------------------------------------ reçus
    def recu(self, ref, rq=None, kind="autre", **kw):
        body = {"kind": kind, "mode": "Orange Money", "pay_date": TODAY, "amount": 2000, "payer": "Awa Kone", "label": "Don", "reference": ref}
        if rq:
            body["request_id"] = rq
        body.update(kw)
        return self.tre.post("/api/receipts", json=body)

    def test_recu_conserve_la_reference(self):
        r = self.recu("OM-5550")
        self.assertEqual(r.status_code, 201, r.get_json())
        rec = [x for x in self.tre.get("/api/data").get_json()["finances"] if x.get("reference") == "OM-5550"]
        self.assertEqual(len(rec), 1)
        self.assertTrue(rec[0].get("_recu"))

    def test_recu_meme_reference_refuse_mais_renvoi_idempotent_accepte(self):
        self.assertEqual(self.recu("OM-1", rq="req-1").status_code, 201)
        again = self.recu("OM-1", rq="req-1")                                           # double clic : même demande
        self.assertEqual(again.status_code, 200, again.get_json())                      # on rend le reçu déjà émis, sans erreur
        other = self.recu("OM-1", rq="req-2")                                           # autre demande, même transaction : doublon
        self.assertEqual(other.status_code, 409, other.get_json())
        self.assertEqual(len([x for x in self.tre.get("/api/data").get_json()["finances"] if x.get("reference") == "OM-1"]), 1)

    def test_adhesion_avec_cotisation_partage_une_reference(self):
        fees = self.tre.get("/api/receipts").get_json()["fees"]
        r = self.recu("MOMO-88", kind="adhesion", amount=fees["adhesion"], member={"nom": "Traore", "prenoms": "Ali", "telephone": "+2250102030405"},
                      with_cotisation=True, cotisation_amount=fees["cotisation"], label="")
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(len(r.get_json()["items"]), 2)
        self.assertEqual(len([x for x in self.tre.get("/api/data").get_json()["finances"] if x.get("reference") == "MOMO-88"]), 2)  # un paiement, deux écritures
        self.assertEqual(self.recu("MOMO-88").status_code, 409)                         # mais pas un second paiement avec la même référence

    # ------------------------------------------------------------------ contributions de partenaires
    def partenaire(self):
        r = self.pres.post("/api/c/partenaires", json={"nom": "Société Alpha", "type": "Entreprise", "statut": "Actif"})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def test_contribution_reference_doublon_et_correction(self):
        pid = self.partenaire()
        body = {"partner_id": pid, "amount": 50000, "received_date": TODAY, "mode": "Virement", "motif": "Don pour le forage", "reference": "VIR-A1"}
        r = self.tre.post("/api/contributions", json=body)
        self.assertEqual(r.status_code, 201, r.get_json())
        cid = r.get_json()["contribution"]["id"]
        self.assertEqual(self.tre.post("/api/contributions", json={**body, "request_id": "z9"}).status_code, 409)   # même virement saisi deux fois
        # correction : le montant change, la référence (non renvoyée) est conservée et ne se bloque pas sur elle-même
        r = self.tre.put(f"/api/contributions/{cid}", json={"amount": 45000, "mode": "Virement", "motif": "Don pour le forage", "reason": "Montant corrigé"})
        self.assertEqual(r.status_code, 200, r.get_json())
        refs = [x["reference"] for x in self.tre.get("/api/data").get_json()["finances"] if x.get("_contrib")]
        self.assertEqual(refs, ["VIR-A1"])
        # correction avec une référence qui appartient à une autre écriture : refusée
        self.depense(1000, "AUTRE-1")
        valid = [c for c in self.m.store.ctb_list(pid) if c["status"] == "valide"][0]["id"]
        r = self.tre.put(f"/api/contributions/{valid}", json={"amount": 45000, "mode": "Virement", "motif": "Don pour le forage", "reason": "Test de doublon", "reference": "AUTRE-1"})
        self.assertEqual(r.status_code, 409, r.get_json())


if __name__ == "__main__":
    unittest.main()

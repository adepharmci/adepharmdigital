"""Sauvegarde / restauration (et son annulation) et coffre des accès : chiffrement, affichage protégé, jamais dans les sauvegardes."""
import unittest

from common import TODAY, Env, fin


class Restauration(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres

    def projet(self, nom, **kw):
        r = self.pres.post("/api/c/projets", json={"nom": nom, "budget": 1000, "statut": "En cours", "avancement": 10, **kw})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def noms(self, client=None):
        return sorted(x["nom"] for x in (client or self.pres).get("/api/data").get_json()["projets"])

    def export(self):
        return self.pres.get("/api/data").get_json()

    def restore(self, payload, client=None):
        return (client or self.pres).post("/api/restore", json=payload)

    def test_aller_retour_complet(self):
        a, b = self.projet("Forage"), self.projet("Bibliothèque")
        sauvegarde = self.export()
        self.projet("Ajouté après la sauvegarde")
        self.assertEqual(len(self.noms()), 3)
        r = self.restore(sauvegarde)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.noms(), ["Bibliothèque", "Forage"])                      # le projet ajouté après a disparu
        self.assertEqual({x["id"] for x in self.export()["projets"]}, {a, b})          # mêmes identifiants
        self.assertIn("projets", r.get_json()["collections"])
        self.assertIn("Restauration de sauvegarde", str(self.pres.get("/api/audit").get_json()))

    def test_annulation_de_la_restauration(self):
        self.projet("Forage")
        sauvegarde = self.export()
        self.projet("Récent")
        self.restore(sauvegarde)
        self.assertEqual(self.noms(), ["Forage"])
        r = self.pres.post("/api/restore/undo")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.noms(), ["Forage", "Récent"])                            # les données d'avant sont revenues
        self.assertEqual(self.pres.post("/api/restore/undo").status_code, 404)         # on n'annule qu'une fois
        self.assertIn("Restauration annulée", str(self.pres.get("/api/audit").get_json()))

    def test_annuler_sans_restauration_prealable(self):
        self.assertEqual(self.pres.post("/api/restore/undo").status_code, 404)

    def test_une_collection_absente_du_fichier_n_est_pas_touchee(self):
        self.projet("Forage")
        pid = self.e.partner("Société Alpha")
        self.assertEqual(self.restore({"projets": []}).status_code, 200)               # on ne restaure que les projets
        self.assertEqual(self.noms(), [])
        self.assertEqual([x["id"] for x in self.export()["partenaires"]], [pid])

    def test_fichiers_invalides_refuses_sans_rien_modifier(self):
        self.projet("Forage")
        cas = [{}, {"inconnu": []}, {"projets": "pas une liste"}, {"projets": ["texte"]}, {"projets": [1, 2]}, {"projets": [None]}, {"projets": {"a": 1}}]
        for c in cas:
            self.assertEqual(self.restore(c).status_code, 400, c)
        self.assertEqual(self.pres.post("/api/restore", data="[1,2]", content_type="application/json").status_code, 400)
        self.assertEqual(self.noms(), ["Forage"])
        self.assertEqual(self.pres.post("/api/restore/undo").status_code, 404)         # aucune copie de sécurité n'a été prise pour un fichier refusé

    def test_trop_volumineux(self):
        r = self.restore({"projets": [{"nom": "x"}] * 50001})
        self.assertEqual(r.status_code, 400)
        self.assertIn("volumineuse", r.get_json()["error"])

    def test_les_valeurs_restaurees_sont_nettoyees(self):
        r = self.restore({"projets": [{"id": "p1", "nom": "x" * 900, "budget": "abc", "avancement": 999, "evil": "<script>", "password_hash": "x"},
                                      {"nom": "Sans identifiant"}]})
        self.assertEqual(r.status_code, 200, r.get_json())
        p = {x["nom"][:5]: x for x in self.export()["projets"]}
        self.assertEqual((len(p["xxxxx"]["nom"]), p["xxxxx"]["budget"], p["xxxxx"]["avancement"]), (500, 0, 100))   # texte coupé, nombre corrigé, avancement plafonné
        self.assertNotIn("evil", p["xxxxx"])                                             # champs inconnus ignorés
        self.assertNotIn("password_hash", p["xxxxx"])
        self.assertTrue(p["Sans "]["id"])                                                # un identifiant est créé si absent

    def test_ne_touche_ni_aux_comptes_ni_aux_recus_ni_au_coffre(self):
        self.e.user("caisse", "tresorier")
        self.e.users["caisse"].post("/api/receipts", json={"kind": "autre", "mode": "Wave", "pay_date": TODAY, "amount": 1000, "payer": "Awa", "label": "Don"})
        self.pres.post("/api/vault", json={"platform": self.pres.get("/api/vault").get_json()["platforms"][0], "label": "Page officielle", "secret": "MotSecret-123"})
        avant = (len(self.pres.get("/api/users").get_json()["users"]), self.e.users["caisse"].get("/api/receipts").get_json()["total"], len(self.pres.get("/api/vault").get_json()["items"]))
        self.restore({"projets": []})
        apres = (len(self.pres.get("/api/users").get_json()["users"]), self.e.users["caisse"].get("/api/receipts").get_json()["total"], len(self.pres.get("/api/vault").get_json()["items"]))
        self.assertEqual(avant, apres)
        self.assertEqual(self.pres.get("/api/me").status_code, 200)                      # la session est intacte

    def test_une_sauvegarde_ne_contient_jamais_de_secret(self):
        self.pres.post("/api/vault", json={"platform": self.pres.get("/api/vault").get_json()["platforms"][0], "label": "Page", "secret": "MotSecret-123", "notes": "NoteSecrete"})
        self.e.user("caisse", "tresorier")
        texte = self.pres.get("/api/data").get_data(as_text=True)
        for interdit in ("MotSecret-123", "NoteSecrete", "password_hash", "scrypt:", "secret_enc", "VAULT"):
            self.assertNotIn(interdit, texte, interdit)

    # ------------------------------------------------------------------ domaine du trésorier
    def test_avec_un_tresorier_finances_et_membres_sont_ignores(self):
        tre = self.e.user("caisse", "tresorier")
        tre.post("/api/c/finances", json=fin(5000))
        sauvegarde = self.export()
        sauvegarde["finances"] = []                                                      # une sauvegarde qui « effacerait » la trésorerie
        sauvegarde["membres"] = []
        r = self.restore(sauvegarde)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(sorted(r.get_json()["ignorees"]), ["finances", "membres"])
        self.assertEqual(len(self.e.finances()), 1)                                      # la trésorerie est intacte

    def test_sans_tresorier_le_president_restaure_aussi_les_finances(self):
        self.pres.post("/api/c/finances", json=fin(5000))
        sauvegarde = self.export()
        self.pres.post("/api/c/finances", json=fin(7000))
        r = self.restore(sauvegarde)
        self.assertEqual((r.status_code, r.get_json()["ignorees"]), (200, []))
        self.assertEqual([f["montant"] for f in self.e.finances().values()], [5000])

    def test_partenaires_proteges_des_qu_une_contribution_existe(self):
        tre = self.e.user("caisse", "tresorier")
        pid = self.e.partner("Alpha")
        tre.post("/api/contributions", json={"partner_id": pid, "amount": 5000, "received_date": TODAY, "mode": "Virement", "motif": "Don pour le forage"})
        r = self.restore({"partenaires": [], "projets": []})
        self.assertEqual(r.status_code, 200)
        self.assertIn("partenaires", r.get_json()["ignorees"])
        self.assertEqual(len(self.export()["partenaires"]), 1)

    def test_avertissement_si_un_projet_portant_des_ecritures_disparait(self):
        tre = self.e.user("caisse", "tresorier")
        vide = self.export()                                                             # sauvegarde faite avant l'existence du projet
        pid = self.projet("Forage")
        tre.post("/api/c/finances", json=fin(5000, projet=pid))
        r = self.restore(vide)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(len(r.get_json()["avertissements"]), 1)
        self.assertIn("1 écriture", r.get_json()["avertissements"][0])
        b = self.pres.get("/api/projets/budget").get_json()                              # le suivi du budget ne plante pas : la dépense est classée à part
        self.assertEqual(b["inconnu"], {"depense": 5000, "nb": 1})
        self.assertEqual(self.restore({"projets": [{"id": pid, "nom": "Forage"}]}).get_json()["avertissements"], [])   # projet rétabli : plus d'alerte

    def test_droits(self):
        c = self.e.user("contr1", "contributeur")
        t = self.e.user("caisse", "tresorier")
        for client in (c, t):
            self.assertEqual(client.post("/api/restore", json={"projets": []}).status_code, 403)
            self.assertEqual(client.post("/api/restore/undo").status_code, 403)


class Coffre(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.plat = self.pres.get("/api/vault").get_json()["platforms"][0]

    def add(self, **kw):
        body = {"platform": self.plat, "label": "Page officielle", "login": "admin@adepharm.org", "url": "https://exemple.org/login", "recovery": "tel. du président",
                "secret": "MotSecret-123", "notes": "Code de secours : 4471", **kw}
        r = self.pres.post("/api/vault", json=body)
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def reveal(self, vid, pw="MotDePasse2026ok", client=None):
        return (client or self.pres).post(f"/api/vault/{vid}/reveal", json={"password": pw})

    def test_la_liste_ne_contient_jamais_de_secret(self):
        self.add()
        r = self.pres.get("/api/vault")
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        for interdit in ("MotSecret-123", "Code de secours", "4471", "secret", "notes_enc"):
            self.assertNotIn(interdit, r.get_data(as_text=True), interdit)
        item = r.get_json()["items"][0]
        self.assertEqual((item["label"], item["login"], item["has_notes"]), ("Page officielle", "admin@adepharm.org", True))

    def test_has_notes_vrai_seulement_s_il_y_a_des_notes(self):
        avec, sans = self.add(label="Avec", notes="une note"), self.add(label="Sans", notes="")
        items = {x["id"]: x["has_notes"] for x in self.pres.get("/api/vault").get_json()["items"]}
        self.assertEqual((items[avec], items[sans]), (True, False))

    def test_chiffre_dans_la_base(self):
        a, b = self.add(label="A"), self.add(label="B")
        ra, rb = self.e.m.store.vault_get(a), self.e.m.store.vault_get(b)
        for r in (ra, rb):
            self.assertTrue(r["secret_enc"].startswith("v1."))
            self.assertNotIn("MotSecret-123", r["secret_enc"] + r["notes_enc"])
        self.assertNotEqual(ra["secret_enc"], rb["secret_enc"])                          # même texte, chiffrés différemment (nonce aléatoire)

    def test_un_secret_copie_d_une_fiche_a_l_autre_est_refuse(self):
        a, b = self.add(label="A", secret="Secret-de-A"), self.add(label="B", secret="Secret-de-B")
        with self.e.m.store._tx() as c:                                                  # un attaquant de la base recopie le secret chiffré de A dans B
            c.execute(self.e.m.store.Q("UPDATE vault SET secret_enc=? WHERE id=?"), (self.e.m.store.vault_get(a)["secret_enc"], b))
        self.e.m.app.logger.disabled = True
        r = self.reveal(b)
        self.assertNotEqual(r.status_code, 200)
        self.assertNotIn("Secret-de-A", r.get_data(as_text=True))
        self.assertEqual(self.reveal(a).get_json()["secret"], "Secret-de-A")             # la fiche A reste lisible

    def test_affichage_protege_par_le_mot_de_passe(self):
        vid = self.add()
        ok = self.reveal(vid)
        self.assertEqual(ok.status_code, 200)
        self.assertEqual((ok.get_json()["secret"], ok.get_json()["notes"]), ("MotSecret-123", "Code de secours : 4471"))
        self.assertEqual(ok.headers["Cache-Control"], "no-store")
        for faux in ("", "mauvais-mdp-1"):
            r = self.reveal(vid, faux)
            self.assertEqual(r.status_code, 403)
            self.assertNotIn("MotSecret", r.get_data(as_text=True))
        audit = str(self.pres.get("/api/audit").get_json())
        self.assertIn("Mot de passe d'un accès consulté", audit)
        self.assertIn("refusée", audit)
        self.assertNotIn("MotSecret-123", audit)                                         # le journal ne contient jamais le secret

    def test_cinq_erreurs_bloquent_l_affichage(self):
        vid = self.add()
        for _ in range(5):
            self.assertEqual(self.reveal(vid, "mauvais-mdp-1").status_code, 403)
        r = self.reveal(vid)
        self.assertEqual(r.status_code, 429)                                             # même le bon mot de passe est refusé un moment
        self.assertNotIn("MotSecret", r.get_data(as_text=True))

    def test_acces_inconnu(self):
        self.assertEqual(self.reveal("inconnu").status_code, 404)
        self.assertEqual(self.pres.put("/api/vault/inconnu", json={"platform": self.plat, "label": "x"}).status_code, 404)
        self.assertEqual(self.pres.delete("/api/vault/inconnu").status_code, 404)

    def test_modification_conserve_ou_remplace_le_secret(self):
        vid = self.add()
        base = {"platform": self.plat, "label": "Page officielle", "login": "nouveau@adepharm.org"}
        self.assertEqual(self.pres.put(f"/api/vault/{vid}", json=base).status_code, 200)
        self.assertEqual(self.reveal(vid).get_json()["secret"], "MotSecret-123")        # champ vide : on conserve
        self.assertEqual(self.pres.put(f"/api/vault/{vid}", json={**base, "secret": "Nouveau-secret-9", "notes": "autre note"}).status_code, 200)
        out = self.reveal(vid).get_json()
        self.assertEqual((out["secret"], out["notes"]), ("Nouveau-secret-9", "autre note"))
        audit = str(self.pres.get("/api/audit").get_json())
        self.assertIn("mot de passe remplacé", audit)
        self.assertNotIn("Nouveau-secret-9", audit)

    def test_champs_invalides(self):
        cas = [({"platform": "Plateforme inventée"}, "Plateforme"), ({"label": ""}, "obligatoire"), ({"secret": ""}, "obligatoire"), ({"url": "javascript:alert(1)"}, "https://"),
               ({"url": "ftp://serveur/x"}, "https://"), ({"url": "data:text/html,<script>"}, "https://")]
        for kw, fragment in cas:
            body = {"platform": self.plat, "label": "Compte", "secret": "abc", **kw}
            r = self.pres.post("/api/vault", json=body)
            self.assertEqual(r.status_code, 400, kw)
            self.assertIn(fragment, r.get_json()["error"], kw)
        self.assertEqual(self.pres.get("/api/vault").get_json()["items"], [])            # rien n'a été enregistré
        self.add(url="http://exemple.org")                                               # http et https sont acceptés

    def test_longueurs_limitees(self):
        vid = self.add(label="L" * 500, secret="s" * 900, notes="n" * 5000)
        item = self.pres.get("/api/vault").get_json()["items"][0]
        self.assertEqual(len(item["label"]), 120)
        out = self.reveal(vid).get_json()
        self.assertEqual((len(out["secret"]), len(out["notes"])), (500, 2000))

    def test_suppression(self):
        vid = self.add()
        self.assertEqual(self.pres.delete(f"/api/vault/{vid}").status_code, 200)
        self.assertEqual(self.pres.get("/api/vault").get_json()["items"], [])
        self.assertEqual(self.reveal(vid).status_code, 404)
        self.assertEqual(self.pres.delete(f"/api/vault/{vid}").status_code, 404)

    def test_reserve_au_president(self):
        vid = self.add()
        for role in ("lecteur", "contributeur", "tresorier", "secretaire"):
            c = self.e.user(f"u_{role}", role)
            for call in (c.get("/api/vault"), c.post("/api/vault", json={}), c.put(f"/api/vault/{vid}", json={}), c.delete(f"/api/vault/{vid}"), self.reveal(vid, "Valeur2026Test", c)):
                self.assertEqual(call.status_code, 403, role)


if __name__ == "__main__":
    unittest.main()

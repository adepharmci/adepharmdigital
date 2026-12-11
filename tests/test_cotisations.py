"""Tests du suivi des cotisations par exercice, des impayés et des relances."""
import unittest
from datetime import date

from test_2fa import load_app

PRES, PW = "pres", "MotDePasse2026ok"


def rc(mid, period, amount, due_after, status="valide", pay_date="2025-03-01"):
    return {"member_id": mid, "period": period, "amount": amount, "due_after": due_after, "status": status, "pay_date": pay_date}


class Calcul(unittest.TestCase):
    """La fonction de calcul seule, sans serveur, sur les cas pièges."""

    @classmethod
    def setUpClass(cls):
        cls.m = load_app()

    def report(self, members, receipts, exercice="2026", fee=5000, relances=None):
        return self.m.cotisation_report(members, receipts, fee, exercice, "2026", relances or {})

    def by_id(self, rep):
        return {i["id"]: i for i in rep["items"]}

    def test_exercice_courant_fiche_et_recus(self):
        members = [("A", {"nom": "Aka", "exercice": "2026", "paye": 5000, "attendu": 5000, "statut": "Actif"}),
                   ("B", {"nom": "Bamba", "exercice": "2026", "paye": 2000, "attendu": 5000, "statut": "Actif"}),
                   ("C", {"nom": "Coulibaly", "exercice": "2026", "paye": 0, "attendu": 5000, "statut": "Actif"})]
        it = self.by_id(self.report(members, []))
        self.assertEqual((it["A"]["etat"], it["A"]["reste"]), ("a_jour", 0))
        self.assertEqual((it["B"]["etat"], it["B"]["reste"]), ("partiel", 3000))
        self.assertEqual((it["C"]["etat"], it["C"]["reste"]), ("impaye", 5000))

    def test_paiement_saisi_a_la_main_sans_recu_n_est_pas_un_impaye(self):
        members = [("L", {"nom": "Legacy", "exercice": "2026", "paye": 5000, "attendu": 5000, "statut": "Actif"})]
        self.assertEqual(self.by_id(self.report(members, []))["L"]["etat"], "a_jour")

    def test_fiche_sans_exercice_vaut_pour_l_exercice_courant(self):
        members = [("Z", {"nom": "Zadi", "exercice": "", "paye": 5000, "attendu": 5000, "statut": "Actif"})]
        self.assertEqual(self.by_id(self.report(members, []))["Z"]["etat"], "a_jour")
        self.assertEqual(self.by_id(self.report(members, [], exercice="2025"))["Z"]["etat"], "impaye")  # pas pour une autre année

    def test_annee_passee_calculee_depuis_les_recus(self):
        members = [("A", {"nom": "Aka", "exercice": "2026", "paye": 0, "attendu": 5000, "statut": "Actif"}),
                   ("B", {"nom": "Bamba", "exercice": "2026", "paye": 0, "attendu": 5000, "statut": "Actif"})]
        receipts = [rc("A", "2025", 3000, 2000), rc("A", "2025", 2000, 0), rc("B", "2025", 3000, 2000)]
        it = self.by_id(self.report(members, receipts, exercice="2025"))
        self.assertEqual((it["A"]["paye"], it["A"]["attendu"], it["A"]["etat"]), (5000, 5000, "a_jour"))
        self.assertEqual((it["B"]["paye"], it["B"]["attendu"], it["B"]["reste"], it["B"]["etat"]), (3000, 5000, 2000, "partiel"))

    def test_recu_intermediaire_annule_ne_fait_pas_croire_a_un_membre_a_jour(self):
        # 1er reçu (3000, reste 2000) annulé ; 2e reçu (2000, reste 0) valide : il manque 3000, pas zéro
        members = [("D", {"nom": "Diallo", "exercice": "2026", "paye": 0, "attendu": 5000, "statut": "Actif"})]
        receipts = [rc("D", "2025", 3000, 2000, status="annule"), rc("D", "2025", 2000, 0)]
        d = self.by_id(self.report(members, receipts, exercice="2025"))["D"]
        self.assertEqual((d["paye"], d["attendu"], d["reste"], d["etat"]), (2000, 5000, 3000, "partiel"))

    def test_payer_une_annee_passee_ne_fait_pas_perdre_l_annee_courante(self):
        # la fiche ne porte qu'un exercice (ici 2025, mise à jour par le dernier reçu) ; 2026 doit se lire dans les reçus
        members = [("A", {"nom": "Aka", "exercice": "2025", "paye": 5000, "attendu": 5000, "statut": "Actif"})]
        receipts = [rc("A", "2026", 5000, 0, pay_date="2026-01-10"), rc("A", "2025", 5000, 0, pay_date="2026-02-01")]
        rep = self.report(members, receipts, exercice="2026")
        self.assertEqual(rep["items"][0]["etat"], "a_jour")
        self.assertEqual([h["exercice"] for h in rep["items"][0]["hist"]], ["2026", "2025"])

    def test_anciens_membres_et_nouveaux_arrivants(self):
        members = [("O", {"nom": "Ancien", "exercice": "2026", "paye": 0, "attendu": 5000, "statut": "Ancien membre"}),
                   ("N", {"nom": "Nouveau", "exercice": "2027", "paye": 0, "attendu": 5000, "statut": "Actif", "date_adhesion": "2027-01-10"}),
                   ("P", {"nom": "Payeur", "exercice": "2025", "paye": 5000, "attendu": 5000, "statut": "Ancien membre"})]
        ids = set(self.by_id(self.report(members, [])))
        self.assertEqual(ids, set())  # aucun ne doit de cotisation 2026
        self.assertEqual(set(self.by_id(self.report(members, [], exercice="2025"))), {"P"})  # P avait payé 2025 : il reste visible
        self.assertIn("N", self.by_id(self.m.cotisation_report(members, [], 5000, "2027", "2027", {})))

    def test_totaux_et_taux(self):
        members = [("A", {"nom": "A", "exercice": "2026", "paye": 5000, "attendu": 5000, "statut": "Actif"}),
                   ("B", {"nom": "B", "exercice": "2026", "paye": 2000, "attendu": 5000, "statut": "Actif"}),
                   ("C", {"nom": "C", "exercice": "2026", "paye": 0, "attendu": 5000, "statut": "Actif"}),
                   ("D", {"nom": "D", "exercice": "2026", "paye": 6000, "attendu": 5000, "statut": "Actif"})]  # trop-perçu : plafonné
        t = self.report(members, [])["totals"]
        self.assertEqual((t["membres"], t["a_jour"], t["partiel"], t["impaye"]), (4, 2, 1, 1))
        self.assertEqual((t["attendu"], t["encaisse"], t["reste"], t["taux"]), (20000, 12000, 8000, 60))

    def test_cotisation_gratuite_et_relances(self):
        members = [("A", {"nom": "A", "exercice": "", "paye": 0, "attendu": 0, "statut": "Actif"})]
        rep = self.report(members, [], fee=0, relances={"A": {"count": 2, "last": "2026-03-01"}})
        self.assertEqual(rep["items"][0]["etat"], "a_jour")
        self.assertEqual((rep["items"][0]["relance_count"], rep["items"][0]["relance_last"]), (2, "2026-03-01"))
        self.assertEqual(rep["totals"]["taux"], 100)

    def test_exercice_universitaire(self):
        members = [("A", {"nom": "A", "exercice": "2025-2026", "paye": 5000, "attendu": 5000, "statut": "Actif"})]
        self.assertEqual(self.by_id(self.m.cotisation_report(members, [], 5000, "2025-2026", "2026", {}))["A"]["etat"], "a_jour")


class Api(unittest.TestCase):
    """De bout en bout : vrais reçus émis par le trésorier, puis lecture du suivi."""

    def setUp(self):
        self.m = load_app()
        self.cur = self.m.current_exercice()
        self.pres = self.m.app.test_client()
        self.assertEqual(self.pres.post("/api/login", json={"username": PRES, "password": PW}).status_code, 200)
        for name, pw, role in (("caisse", "Fonds2026Secure", "tresorier"), ("simple", "Passif2026Secure", "lecteur")):
            r = self.pres.post("/api/users", json={"username": name, "password": pw, "role": role})
            self.assertEqual(r.status_code, 201, r.get_json())
        self.tre, self.lec = self.m.app.test_client(), self.m.app.test_client()
        self.tre.post("/api/login", json={"username": "caisse", "password": "Fonds2026Secure"})
        self.lec.post("/api/login", json={"username": "simple", "password": "Passif2026Secure"})
        self.fees = self.tre.get("/api/receipts").get_json()["fees"]

    def adhere(self, nom, cot=None, period=None):
        body = {"kind": "adhesion", "mode": "Espèces", "pay_date": date.today().isoformat(), "amount": self.fees["adhesion"],
                "member": {"nom": nom, "prenoms": "Test", "telephone": "+2250707070707"}, "confirm_duplicate": True}
        if period:
            body["period"] = period
        if cot:
            body.update(with_cotisation=True, cotisation_amount=cot)
        r = self.tre.post("/api/receipts", json=body)
        self.assertEqual(r.status_code, 201, r.get_json())
        return next(x for x in r.get_json()["items"] if x["kind"] == "adhesion")["member_id"]

    def pay(self, mid, amount, period=None):
        body = {"kind": "cotisation", "mode": "Wave", "pay_date": date.today().isoformat(), "amount": amount, "member_id": mid}
        if period:
            body["period"] = period
        r = self.tre.post("/api/receipts", json=body)
        self.assertEqual(r.status_code, 201, r.get_json())

    def rows(self, client=None, exercice=None):
        r = (client or self.tre).get("/api/cotisations" + (f"?exercice={exercice}" if exercice else ""))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def test_flux_complet_adhesion_partielle_puis_solde(self):
        fee = self.fees["cotisation"]
        mid = self.adhere("Kone", cot=2000)
        r = {i["id"]: i for i in self.rows()["items"]}[mid]
        self.assertEqual((r["etat"], r["paye"], r["reste"]), ("partiel", 2000, fee - 2000))
        self.pay(mid, fee - 2000)
        r = {i["id"]: i for i in self.rows()["items"]}[mid]
        self.assertEqual((r["etat"], r["reste"]), ("a_jour", 0))
        self.assertEqual(r["last_pay"], date.today().isoformat())

    def test_adhesion_sans_cotisation_est_impaye_et_visible_du_president(self):
        mid = self.adhere("Traore")
        for client in (self.tre, self.pres):
            d = self.rows(client)
            r = {i["id"]: i for i in d["items"]}[mid]
            self.assertEqual((r["etat"], r["paye"]), ("impaye", 0))
            self.assertEqual((d["exercice"], d["current"], d["fee"]), (self.cur, self.cur, self.fees["cotisation"]))

    def test_payer_une_annee_passee_garde_l_annee_courante(self):
        fee = self.fees["cotisation"]
        mid = self.adhere("Yao", cot=fee)                    # exercice courant payé en entier
        self.pay(mid, fee, period="2024")                     # puis arriéré 2024 : la fiche bascule sur 2024
        cur = {i["id"]: i for i in self.rows()["items"]}[mid]
        self.assertEqual(cur["etat"], "a_jour")               # l'année courante se lit dans les reçus
        old = self.rows(exercice="2024")
        self.assertEqual({i["id"]: i for i in old["items"]}[mid]["etat"], "a_jour")
        self.assertIn("2024", old["exercices"])
        self.assertIn(self.cur, old["exercices"])

    def test_arriere_partiel_pas_de_trop_percu(self):
        fee = self.fees["cotisation"]
        mid = self.adhere("Doumbia", cot=2000, period="2024")   # 2024 : 2 000 payés, la fiche porte 2024
        self.pay(mid, fee)                                       # puis l'année courante : la fiche bascule sur l'année courante
        r = self.tre.post("/api/receipts", json={"kind": "cotisation", "mode": "Wave", "pay_date": date.today().isoformat(),
                                                 "amount": fee, "member_id": mid, "period": "2024"})
        self.assertEqual(r.status_code, 400, r.get_json())       # il ne reste que fee - 2 000 : le reste dû vient des reçus
        self.assertIn(str(fee - 2000).replace(" ", ""), r.get_json()["error"].replace(" ", "").replace("\u202f", "").replace("\xa0", ""))
        self.pay(mid, fee - 2000, period="2024")
        d = self.rows(exercice="2024")
        self.assertEqual({i["id"]: i for i in d["items"]}[mid]["etat"], "a_jour")
        self.assertEqual({i["id"]: i for i in self.rows()["items"]}[mid]["etat"], "a_jour")  # l'année courante reste à jour
        r = self.tre.post("/api/receipts", json={"kind": "cotisation", "mode": "Wave", "pay_date": date.today().isoformat(),
                                                 "amount": 1, "member_id": mid, "period": "2024"})
        self.assertEqual(r.status_code, 409, r.get_json())       # 2024 est soldée

    def test_droits_d_acces(self):
        self.assertEqual(self.rows(self.pres)["totals"]["membres"], 0)
        self.assertEqual(self.lec.get("/api/cotisations").status_code, 403)
        mid = self.adhere("Soro")
        self.assertEqual(self.lec.post("/api/cotisations/relance", json={"member_id": mid}).status_code, 403)

    def test_exercice_invalide(self):
        self.assertEqual(self.tre.get("/api/cotisations?exercice=abc").status_code, 400)
        self.assertEqual(self.tre.get("/api/cotisations?exercice=2026'%20OR%201=1").status_code, 400)

    def test_relance_comptee_et_journalisee(self):
        mid = self.adhere("Ouattara")
        r = self.tre.post("/api/cotisations/relance", json={"member_id": mid})
        self.assertEqual((r.status_code, r.get_json()["count"]), (200, 1), r.get_json())
        self.assertEqual(self.pres.post("/api/cotisations/relance", json={"member_id": mid}).get_json()["count"], 2)  # le président aussi
        row = {i["id"]: i for i in self.rows()["items"]}[mid]
        self.assertEqual((row["relance_count"], row["relance_last"]), (2, date.today().isoformat()))
        self.assertIn("Relance de cotisation", str(self.pres.get("/api/audit").get_json()))
        # une relance pour un autre exercice ne se mélange pas
        self.tre.post("/api/cotisations/relance", json={"member_id": mid, "exercice": "2024"})
        self.assertEqual({i["id"]: i for i in self.rows()["items"]}[mid]["relance_count"], 2)
        self.assertEqual(self.tre.post("/api/cotisations/relance", json={"member_id": "inconnu"}).status_code, 404)
        self.assertEqual(self.tre.post("/api/cotisations/relance", json={"member_id": mid, "exercice": "x"}).status_code, 400)

    def test_plus_de_500_recus_toujours_comptes(self):
        # receipt_list est limité à 500 ; le suivi des cotisations ne doit pas l'être
        mid = self.adhere("Sangare")
        self.m.store.receipt_issue([
            {"id": f"r{i}", "request_id": None, "kind": "cotisation", "member_id": mid, "payer": "S", "phone": "", "amount": 1, "mode": "Espèces",
             "period": "2019", "label": "x", "pay_date": "2019-01-01", "finance_id": f"f{i}", "due_after": 0, "notes": "", "ops": lambda n: []}
            for i in range(520)], "caisse", 1700000000)
        self.assertEqual(len(self.m.store.receipt_cotisations()), 520)
        d = self.rows(exercice="2019")
        self.assertEqual({i["id"]: i for i in d["items"]}[mid]["paye"], 520)


if __name__ == "__main__":
    unittest.main()

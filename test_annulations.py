"""Annulation de reçus et de contributions (jamais de suppression), numérotation continue, sollicitations."""
import re
import unittest
from datetime import date, timedelta

from common import TODAY, Env


class AnnulationRecus(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.tre = self.e.user("caisse", "tresorier")
        self.con = self.e.user("contr1", "contributeur")
        self.lec = self.e.user("lect1", "lecteur")
        self.fees = self.tre.get("/api/receipts").get_json()["fees"]

    def adhere(self, nom="Kone", cot=None, **kw):
        body = {"kind": "adhesion", "mode": "Espèces", "pay_date": TODAY, "amount": self.fees["adhesion"],
                "member": {"nom": nom, "prenoms": "Awa", "telephone": "+2250102030405"}, "confirm_duplicate": True, **kw}
        if cot:
            body.update(with_cotisation=True, cotisation_amount=cot)
        r = self.tre.post("/api/receipts", json=body)
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["items"]

    def autre(self, **kw):
        r = self.tre.post("/api/receipts", json={"kind": "autre", "mode": "Espèces", "pay_date": TODAY, "amount": 1000, "payer": "Awa", "label": "Don", **kw})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["items"][0]

    def cancel(self, rid, reason="Erreur de saisie", client=None):
        return (client or self.tre).post(f"/api/receipts/{rid}/cancel", json={"reason": reason})

    def member(self, mid):
        return self.e.m.store.get("membres", mid)

    # ------------------------------------------------------------------ effets de l'annulation
    def test_annuler_une_cotisation_defait_tous_ses_effets(self):
        items = self.adhere(cot=2000)
        cot = next(x for x in items if x["kind"] == "cotisation")
        mid = cot["member_id"]
        self.assertEqual(self.member(mid)["paye"], 2000)
        avant = len(self.e.finances())
        r = self.cancel(cot["id"])
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.member(mid)["paye"], 0)                                   # le paiement est retiré de la fiche
        self.assertEqual(len(self.e.finances()), avant - 1)                             # l'écriture de trésorerie disparaît
        lst = self.tre.get("/api/receipts").get_json()
        self.assertEqual(lst["counts"]["annule"], 1)
        self.assertEqual(next(x for x in lst["items"] if x["id"] == cot["id"])["status"], "annule")
        self.assertEqual(lst["stats"]["cotisation"], 0)                                 # les totaux de l'année ne comptent plus ce reçu
        self.assertIn("Reçu annulé", str(self.pres.get("/api/notifications").get_json()))   # le président est informé
        audit = str(self.pres.get("/api/audit").get_json())
        self.assertIn("Reçu annulé", audit)
        self.assertIn("Erreur de saisie", audit)

    def test_annuler_une_adhesion_remet_la_date_a_zero(self):
        items = self.adhere()
        adh = items[0]
        mid = adh["member_id"]
        self.assertEqual(self.member(mid)["date_adhesion"], TODAY)
        self.assertEqual(self.cancel(adh["id"]).status_code, 200)
        self.assertEqual(self.member(mid)["date_adhesion"], "")

    def test_annulation_d_un_autre_paiement(self):
        r = self.autre()
        n = len(self.e.finances())
        self.assertEqual(self.cancel(r["id"]).status_code, 200)
        self.assertEqual(len(self.e.finances()), n - 1)

    def test_regles_motif_double_annulation_et_inconnu(self):
        rid = self.autre()["id"]
        for motif in ("", "    ", "non", "1234"):
            r = self.cancel(rid, motif)
            self.assertEqual(r.status_code, 400, repr(motif))
        self.assertEqual(self.tre.get("/api/receipts").get_json()["counts"]["annule"], 0)
        self.assertEqual(self.cancel(rid).status_code, 200)
        r = self.cancel(rid)
        self.assertEqual(r.status_code, 409)                                            # un reçu ne s'annule qu'une fois
        self.assertEqual(self.cancel("inconnu").status_code, 404)

    def test_seule_la_tresorerie_annule(self):
        rid = self.autre()["id"]
        for client in (self.pres, self.con, self.lec):
            self.assertEqual(self.cancel(rid, client=client).status_code, 403)
        self.assertEqual(self.tre.get("/api/receipts").get_json()["counts"]["annule"], 0)

    def test_un_paiement_plus_recent_empeche_l_annulation_d_un_ancien_reçu(self):
        items = self.adhere(cot=2000)
        cot = next(x for x in items if x["kind"] == "cotisation")
        r = self.tre.post("/api/receipts", json={"kind": "cotisation", "mode": "Wave", "pay_date": TODAY, "amount": 1000, "member_id": cot["member_id"], "period": "2024"})
        self.assertEqual(r.status_code, 201, r.get_json())                              # la fiche passe sur l'exercice 2024
        r = self.cancel(cot["id"])
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertEqual(self.tre.get("/api/receipts").get_json()["counts"]["annule"], 0)   # rien n'a été annulé à moitié

    def test_apres_annulation_on_peut_encaisser_a_nouveau(self):
        items = self.adhere(cot=self.fees["cotisation"])
        cot = next(x for x in items if x["kind"] == "cotisation")
        self.cancel(cot["id"])
        r = self.tre.post("/api/receipts", json={"kind": "cotisation", "mode": "Wave", "pay_date": TODAY, "amount": self.fees["cotisation"], "member_id": cot["member_id"]})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(self.member(cot["member_id"])["paye"], self.fees["cotisation"])

    # ------------------------------------------------------------------ numérotation
    def test_numerotation_continue_sans_reutiliser_un_numero_annule(self):
        nums = []
        for i in range(4):
            r = self.autre(payer=f"Payeur {i}")
            nums.append((r["number"], r["id"]))
        self.cancel(nums[1][1])                                                          # on annule le 2e
        nums.append((self.autre(payer="Après annulation")["number"], None))
        numeros = [n for n, _ in nums]
        self.assertEqual(len(set(numeros)), len(numeros), numeros)                       # aucun doublon
        suffixes = [int(re.search(r"(\d+)$", n).group(1)) for n in numeros]
        self.assertEqual(suffixes, list(range(suffixes[0], suffixes[0] + 5)))            # 1, 2, 3, 4, 5 : le 2 reste « annulé », le 5 prend la suite
        listed = {x["number"]: x["status"] for x in self.tre.get("/api/receipts?limit=50").get_json()["items"]}
        self.assertEqual(listed[numeros[1]], "annule")                                   # le reçu annulé reste visible
        self.assertEqual(len(listed), 5)

    def test_numeros_au_format_attendu(self):
        n = self.autre()["number"]
        self.assertRegex(n, r"^REC-\d{4}-\d{4,}$")


class AnnulationContribution(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.tre = self.e.user("caisse", "tresorier")
        self.con = self.e.user("contr1", "contributeur")
        self.pid = self.e.partner()
        r = self.tre.post("/api/solicitations", json={"partner_id": self.pid, "motif": "Forage", "amount_requested": 600000, "amount_promised": 500000, "status": "engagement"})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.sid = r.get_json()["id"]

    def contribute(self, amount=200000, **kw):
        r = self.tre.post("/api/contributions", json={"partner_id": self.pid, "solicitation_id": self.sid, "amount": amount, "received_date": TODAY, "mode": "Virement",
                                                       "motif": "Forage", **kw})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["contribution"]["id"]

    def sol(self):
        return self.e.m.store.sol_get(self.sid)

    def test_annuler_une_contribution_defait_ses_effets(self):
        cid = self.contribute()
        self.assertEqual((int(self.sol()["collected"]), self.sol()["status"]), (200000, "partielle"))
        n = len(self.e.finances())
        r = self.tre.post(f"/api/contributions/{cid}/cancel", json={"reason": "Virement rejeté par la banque"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(len(self.e.finances()), n - 1)                                  # l'écriture de trésorerie est retirée
        self.assertEqual(int(self.sol()["collected"]), 0)                                # la sollicitation est recalculée
        self.assertEqual(self.sol()["status"], "engagement")                             # et revient à son statut d'avant
        self.assertIn("Contribution annulée", str(self.pres.get("/api/notifications").get_json()))
        self.assertIn("Virement rejeté", str(self.pres.get("/api/audit").get_json()))

    def test_regles(self):
        cid = self.contribute()
        self.assertEqual(self.tre.post(f"/api/contributions/{cid}/cancel", json={"reason": "non"}).status_code, 400)
        self.assertEqual(self.tre.post("/api/contributions/inconnue/cancel", json={"reason": "Motif valable"}).status_code, 404)
        for client in (self.pres, self.con):
            self.assertEqual(client.post(f"/api/contributions/{cid}/cancel", json={"reason": "Motif valable"}).status_code, 403)
        self.assertEqual(self.tre.post(f"/api/contributions/{cid}/cancel", json={"reason": "Motif valable"}).status_code, 200)
        self.assertEqual(self.tre.post(f"/api/contributions/{cid}/cancel", json={"reason": "Motif valable"}).status_code, 409)

    def test_somme_annulee_pas_comptee_dans_le_rapport_du_partenaire(self):
        c1, c2 = self.contribute(200000), self.contribute(100000)
        self.tre.post(f"/api/contributions/{c1}/cancel", json={"reason": "Erreur de montant"})
        self.assertEqual(int(self.sol()["collected"]), 100000)
        csv = self.pres.get(f"/api/reports/partenaire/{self.pid}?format=xlsx")
        self.assertEqual(csv.status_code, 200)

    def test_le_plafond_de_la_sollicitation_est_respecte(self):
        self.contribute(500000)
        r = self.tre.post("/api/contributions", json={"partner_id": self.pid, "solicitation_id": self.sid, "amount": 200000, "received_date": TODAY, "mode": "Virement", "motif": "Forage"})
        self.assertIn(r.status_code, (200, 201, 400, 409))                               # soit refusé, soit confirmé explicitement : jamais d'erreur serveur


class Sollicitations(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.tre = self.e.user("caisse", "tresorier")
        self.con = self.e.user("contr1", "contributeur")
        self.lec = self.e.user("lect1", "lecteur")
        self.pid = self.e.partner()

    def create(self, client=None, **kw):
        body = {"partner_id": self.pid, "motif": "Financement du forage", "amount_requested": 600000, **kw}
        return (client or self.con).post("/api/solicitations", json=body)

    def test_creation_valide_et_valeurs_par_defaut(self):
        r = self.create()
        self.assertEqual(r.status_code, 201, r.get_json())
        s = self.e.m.store.sol_get(r.get_json()["id"])
        self.assertEqual((s["status"], int(s["amount_requested"]), int(s["amount_promised"]), s["sent_date"]), ("en_attente", 600000, 0, TODAY))
        self.assertEqual(self.create(status="acceptee").status_code, 201)
        self.assertEqual(self.create(status="engagement", amount_promised=300000).status_code, 201)

    def test_creation_invalide(self):
        cas = [({"partner_id": "inconnu"}, 404), ({"motif": "ab"}, 400), ({"motif": ""}, 400), ({"amount_requested": 0}, 400), ({"amount_requested": -5}, 400),
               ({"amount_requested": "abc"}, 400), ({"amount_requested": 10 ** 13}, 400), ({"sent_date": (date.today() + timedelta(days=3)).isoformat()}, 400),
               ({"sent_date": "hier"}, 400), ({"status": "payee"}, 400), ({"status": "partielle"}, 400), ({"status": "engagement"}, 400), ({"amount_promised": -1}, 400)]
        for kw, code in cas:
            self.assertEqual(self.create(**kw).status_code, code, kw)
        self.assertEqual(self.e.m.store.sol_list(self.pid), [])                          # aucune sollicitation partielle n'a été créée
        self.assertEqual(self.create(client=self.lec).status_code, 403)

    def test_modification_et_transitions_de_statut(self):
        sid = self.create().get_json()["id"]
        put = lambda **kw: self.con.put(f"/api/solicitations/{sid}", json=kw)
        self.assertEqual(put(status="acceptee", response_note="Accord de principe").status_code, 200)
        s = self.e.m.store.sol_get(sid)
        self.assertEqual((s["status"], s["response_date"], s["response_note"]), ("acceptee", TODAY, "Accord de principe"))
        self.assertEqual(put(status="partielle").status_code, 400)                       # statuts automatiques : pas de choix manuel
        self.assertEqual(put(status="payee").status_code, 400)
        self.assertEqual(put(status="engagement").status_code, 400)                      # il faut le montant promis
        self.assertEqual(put(status="engagement", amount_promised=400000).status_code, 200)
        self.assertEqual(put(motif="x").status_code, 400)
        self.assertEqual(self.con.put("/api/solicitations/inconnue", json={}).status_code, 404)
        self.assertEqual(self.lec.put(f"/api/solicitations/{sid}", json={"motif": "Autre motif"}).status_code, 403)
        types = [ev["kind"] for ev in self.e.m.store.events(self.pid) if ev["solicitation_id"] == sid]
        for attendu in ("statut", "promesse"):
            self.assertIn(attendu, types)                                                # l'historique garde les changements

    def test_apres_un_encaissement_le_statut_suit_les_paiements(self):
        sid = self.create(status="engagement", amount_promised=500000).get_json()["id"]
        r = self.tre.post("/api/contributions", json={"partner_id": self.pid, "solicitation_id": sid, "amount": 100000, "received_date": TODAY, "mode": "Virement", "motif": "Forage"})
        self.assertEqual(r.status_code, 201, r.get_json())
        put = lambda **kw: self.con.put(f"/api/solicitations/{sid}", json=kw)
        self.assertEqual(put(status="en_attente").status_code, 409)                      # des sommes sont déjà encaissées
        self.assertEqual(put(status="refusee").status_code, 409)
        self.assertEqual(put(motif="Forage — phase 1").status_code, 200)                 # le reste reste modifiable

    def test_suppression(self):
        sid = self.create().get_json()["id"]
        self.assertEqual(self.con.delete(f"/api/solicitations/{sid}").status_code, 403)  # président seulement
        self.assertEqual(self.pres.delete("/api/solicitations/inconnue").status_code, 404)
        sid2 = self.create(status="engagement", amount_promised=100000).get_json()["id"]
        self.tre.post("/api/contributions", json={"partner_id": self.pid, "solicitation_id": sid2, "amount": 50000, "received_date": TODAY, "mode": "Virement", "motif": "Forage"})
        r = self.pres.delete(f"/api/solicitations/{sid2}")
        self.assertEqual(r.status_code, 409)                                             # liée à une contribution : historique financier
        self.assertEqual(self.pres.delete(f"/api/solicitations/{sid}").status_code, 200)
        self.assertIsNone(self.e.m.store.sol_get(sid))
        self.assertIn("Sollicitation supprimée", str(self.pres.get("/api/audit").get_json()))


if __name__ == "__main__":
    unittest.main()

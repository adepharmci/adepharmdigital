"""Gouvernance : garde des écritures de trésorerie, circuit de validation, délégations, réglages, mandats."""
import unittest
from datetime import date, timedelta

from common import PDF, TODAY, Env, fin, upload


class GardeTresorerie(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.tre = self.e.user("caisse", "tresorier")
        self.con = self.e.user("contr1", "contributeur")
        self.lec = self.e.user("lect1", "lecteur")
        self.e.gov(proof_required=False)

    def post(self, data, client=None):
        return (client or self.tre).post("/api/c/finances", json=data)

    # ------------------------------------------------------------------ seuil de validation
    def test_seuil_exact_et_au_dessus(self):
        self.assertEqual(self.post(fin(100000)).status_code, 201)                 # égal au seuil : libre
        r = self.post(fin(100001))
        self.assertEqual((r.status_code, r.get_json()["needs_validation"]), (409, "depense"))
        self.assertEqual(self.post(fin(5000000, "Recette")).status_code, 201)     # une recette n'exige jamais de validation

    def test_regle_desactivee_ou_seuil_modifie(self):
        self.e.gov(rule_depense=False)
        self.assertEqual(self.post(fin(900000)).status_code, 201)
        self.e.gov(rule_depense=True, seuil=50000)
        self.assertEqual(self.post(fin(50000)).status_code, 201)
        self.assertEqual(self.post(fin(50001)).status_code, 409)
        self.e.gov(seuil=0)
        self.assertEqual(self.post(fin(1)).status_code, 409)                       # seuil 0 : toute dépense passe par le président

    def test_seul_le_tresorier_ecrit(self):
        for client in (self.pres, self.con, self.lec):
            self.assertEqual(self.post(fin(10), client).status_code, 403)
        ecr = self.post(fin(10)).get_json()["id"]
        for client in (self.pres, self.con, self.lec):
            self.assertEqual(client.put(f"/api/c/finances/{ecr}", json=fin(20)).status_code, 403)
            self.assertEqual(client.delete(f"/api/c/finances/{ecr}").status_code, 403)

    def test_le_president_saisit_tant_qu_il_n_y_a_pas_de_tresorier(self):
        e = Env()                                                                  # un seul compte : le président
        self.assertEqual(e.pres.post("/api/c/finances", json=fin(10)).status_code, 201)

    def test_modification_au_dessus_du_seuil(self):
        rid = self.post(fin(80000)).get_json()["id"]
        r = self.tre.put(f"/api/c/finances/{rid}", json=fin(150000))
        self.assertEqual((r.status_code, r.get_json()["needs_validation"], r.get_json()["target"]), (409, "modification", rid))
        self.assertEqual(self.tre.put(f"/api/c/finances/{rid}", json=fin(90000)).status_code, 200)
        self.assertEqual(self.tre.delete(f"/api/c/finances/{rid}").status_code, 200)   # non validée : le trésorier la supprime librement

    # ------------------------------------------------------------------ écritures verrouillées
    def test_ecriture_d_un_recu_verrouillee(self):
        r = self.tre.post("/api/receipts", json={"kind": "autre", "mode": "Wave", "pay_date": TODAY, "amount": 2000, "payer": "Awa", "label": "Don"})
        self.assertEqual(r.status_code, 201, r.get_json())
        rid = next(k for k, v in self.e.finances().items() if v.get("_recu"))
        for resp in (self.tre.put(f"/api/c/finances/{rid}", json=fin(1)), self.tre.delete(f"/api/c/finances/{rid}")):
            self.assertEqual(resp.status_code, 409)
            self.assertIn("locked_receipt", resp.get_json())

    def test_ecriture_d_une_contribution_verrouillee(self):
        pid = self.e.partner()
        r = self.tre.post("/api/contributions", json={"partner_id": pid, "amount": 5000, "received_date": TODAY, "mode": "Virement", "motif": "Don pour le forage"})
        self.assertEqual(r.status_code, 201, r.get_json())
        rid = next(k for k, v in self.e.finances().items() if v.get("_contrib"))
        for resp in (self.tre.put(f"/api/c/finances/{rid}", json=fin(1)), self.tre.delete(f"/api/c/finances/{rid}")):
            self.assertEqual(resp.status_code, 409)
            self.assertIn("locked_contribution", resp.get_json())

    # ------------------------------------------------------------------ opération validée par le président
    def valider(self, montant=250000):
        v = self.tre.post("/api/validations", json={"kind": "depense", "motif": "Achat de la pompe", "data": fin(montant)})
        self.assertEqual(v.status_code, 201, v.get_json())
        vid = v.get_json()["id"]
        self.assertEqual(self.tre.post(f"/api/validations/{vid}/submit").status_code, 200)
        self.assertEqual(self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "approuver"}).status_code, 200)
        return next(k for k, x in self.e.finances().items() if x.get("_val"))

    def test_operation_validee_ne_se_modifie_ni_ne_s_annule_sans_le_president(self):
        rid = self.valider()
        r = self.tre.put(f"/api/c/finances/{rid}", json=fin(250000, libelle="autre"))
        self.assertEqual((r.status_code, r.get_json()["needs_validation"]), (409, "modification"))
        r = self.tre.delete(f"/api/c/finances/{rid}")
        self.assertEqual((r.status_code, r.get_json()["needs_validation"]), (409, "annulation"))
        self.assertIn(rid, self.e.finances())                                       # rien n'a été touché

    def test_regles_de_modification_et_d_annulation_desactivables(self):
        rid = self.valider()
        self.e.gov(rule_modif=False)
        self.assertEqual(self.tre.put(f"/api/c/finances/{rid}", json=fin(100000, libelle="corrigé")).status_code, 200)
        self.e.gov(rule_annul=False)
        self.assertEqual(self.tre.delete(f"/api/c/finances/{rid}").status_code, 200)


class Validations(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.tre = self.e.user("caisse", "tresorier")
        self.con = self.e.user("contr1", "contributeur")
        self.lec = self.e.user("lect1", "lecteur")

    def draft(self, montant=250000, kind="depense", **extra):
        r = self.tre.post("/api/validations", json={"kind": kind, "motif": "Achat", "data": fin(montant), **extra})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def test_depense_sous_le_seuil_refusee_et_type_inconnu(self):
        r = self.tre.post("/api/validations", json={"kind": "depense", "motif": "Petit achat", "data": fin(5000)})
        self.assertEqual(r.status_code, 400)
        self.assertIn("ne dépasse pas le seuil", r.get_json()["error"])
        self.assertEqual(self.tre.post("/api/validations", json={"kind": "inconnu", "motif": "x", "data": fin(5)}).status_code, 400)

    def test_justificatif_obligatoire_avant_soumission(self):
        vid = self.draft()
        r = self.tre.post(f"/api/validations/{vid}/submit")
        self.assertEqual(r.status_code, 400)
        self.assertIn("justificatif", r.get_json()["error"])
        self.assertEqual(upload(self.tre, "devis.pdf", PDF, "validations", ref_id=vid).status_code, 201)
        self.assertEqual(self.tre.post(f"/api/validations/{vid}/submit").status_code, 200)
        self.assertEqual(self.tre.post(f"/api/validations/{vid}/submit").status_code, 409)       # une seule soumission

    def test_listes_selon_le_role(self):
        self.e.gov(proof_required=False)
        vid = self.draft()
        self.assertEqual([x["id"] for x in self.tre.get("/api/validations").get_json()], [vid])   # le trésorier voit ses brouillons
        self.assertEqual(self.pres.get("/api/validations").get_json(), [])                       # le président pas encore
        self.tre.post(f"/api/validations/{vid}/submit")
        self.assertEqual([x["id"] for x in self.pres.get("/api/validations").get_json()], [vid])
        self.assertEqual(self.lec.get("/api/validations").status_code, 403)
        self.assertEqual(self.con.get("/api/validations").status_code, 403)

    def test_decision_regles(self):
        self.e.gov(proof_required=False)
        vid = self.draft()
        self.assertEqual(self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "approuver"}).status_code, 404)  # brouillon : invisible
        self.tre.post(f"/api/validations/{vid}/submit")
        self.assertEqual(self.tre.post(f"/api/validations/{vid}/decision", json={"decision": "approuver"}).status_code, 403)   # pas sa propre demande
        self.assertEqual(self.con.post(f"/api/validations/{vid}/decision", json={"decision": "approuver"}).status_code, 403)
        self.assertEqual(self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "peut-etre"}).status_code, 400)
        r = self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "refuser", "reason": "non"})
        self.assertEqual(r.status_code, 400)                                                                                   # motif obligatoire
        r = self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "refuser", "reason": "Budget insuffisant ce mois"})
        self.assertEqual((r.status_code, r.get_json()["status"]), (200, "refusee"))
        self.assertEqual(self.e.finances(), {})                                                                                # un refus ne crée rien
        self.assertEqual(self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "approuver"}).status_code, 409)  # déjà traitée
        notifs = str(self.tre.get("/api/notifications").get_json())
        self.assertIn("Demande refusée", notifs)
        self.assertIn("Budget insuffisant", notifs)

    def test_approbation_cree_l_ecriture_et_previent_le_tresorier(self):
        self.e.gov(proof_required=False)
        vid = self.draft(300000)
        self.tre.post(f"/api/validations/{vid}/submit")
        self.assertEqual(self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "approuver", "reason": "OK"}).status_code, 200)
        ecr = list(self.e.finances().values())
        self.assertEqual((len(ecr), ecr[0]["montant"], ecr[0]["type"]), (1, 300000, "Dépense"))
        self.assertIn("Demande approuvée", str(self.tre.get("/api/notifications").get_json()))
        self.assertIn("Demande approuvée", str(self.pres.get("/api/audit").get_json()))

    def test_suppression_d_un_brouillon(self):
        vid = self.draft()
        self.assertEqual(self.con.delete(f"/api/validations/{vid}").status_code, 409)     # pas le brouillon d'un autre
        self.assertEqual(self.tre.delete(f"/api/validations/{vid}").status_code, 200)
        self.assertEqual(self.tre.delete(f"/api/validations/{vid}").status_code, 409)     # déjà supprimé
        self.e.gov(proof_required=False)
        vid = self.draft()
        self.tre.post(f"/api/validations/{vid}/submit")
        self.assertEqual(self.tre.delete(f"/api/validations/{vid}").status_code, 409)     # soumise : intouchable

    def test_la_modification_sans_changement_est_refusee(self):
        self.e.gov(proof_required=False)
        rid = self.tre.post("/api/c/finances", json=fin(50000)).get_json()["id"]
        r = self.tre.post("/api/validations", json={"kind": "annulation", "target": "nexistepas", "motif": "x", "data": fin(1)})
        self.assertIn(r.status_code, (400, 404, 409))                                      # cible inexistante : refusée proprement
        self.assertIn(rid, self.e.finances())


class Delegations(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.tre = self.e.user("caisse", "tresorier")
        self.dele = self.e.user("deleg1", "contributeur")
        self.e.gov(proof_required=False)
        r = self.tre.post("/api/validations", json={"kind": "depense", "motif": "Achat", "data": fin(250000)})
        self.vid = r.get_json()["id"]
        self.tre.post(f"/api/validations/{self.vid}/submit")

    def delegate(self, who="deleg1", days=3, client=None):
        return (client or self.pres).post("/api/delegations", json={"delegate": who, "days": days, "reason": "Absence du président en déplacement"})

    def test_le_delegue_decide_pendant_la_delegation_puis_plus_apres_revocation(self):
        self.assertEqual(self.dele.get("/api/validations").status_code, 403)               # sans délégation : pas d'accès
        r = self.delegate()
        self.assertEqual(r.status_code, 201, r.get_json())
        did = r.get_json().get("id") or r.get_json()["delegation"]["id"]
        self.assertEqual(self.dele.get("/api/validations").status_code, 200)
        self.assertEqual(self.dele.post(f"/api/validations/{self.vid}/decision", json={"decision": "approuver"}).status_code, 200)
        self.assertIn("Décision prise par délégation", str(self.pres.get("/api/notifications").get_json()))   # le président est informé
        self.assertEqual(self.pres.delete(f"/api/delegations/{did}").status_code, 200)
        self.assertEqual(self.dele.get("/api/validations").status_code, 403)               # la révocation est immédiate
        self.assertEqual(self.pres.delete(f"/api/delegations/{did}").status_code, 404)     # déjà terminée
        self.assertEqual(self.pres.delete("/api/delegations/inconnue").status_code, 404)

    def test_limites_et_destinataires(self):
        for days in (0, -1, 31, "abc", None):
            self.assertEqual(self.delegate(days=days).status_code, 400, days)              # 30 jours au maximum par défaut
        self.assertEqual(self.delegate(days=30).status_code, 201)
        self.assertEqual(self.delegate("caisse").status_code, 400)                         # le trésorier ne peut pas valider ses propres demandes
        self.assertEqual(self.delegate("pres").status_code, 400)                           # ni le président à lui-même
        self.assertIn(self.delegate("inconnu").status_code, (400, 404))
        self.assertEqual(self.delegate(client=self.dele).status_code, 403)                 # seul le président délègue

    def test_la_duree_maximale_suit_les_reglages(self):
        self.e.gov(delegation_max_days=7)
        self.assertEqual(self.delegate(days=8).status_code, 400)
        self.assertEqual(self.delegate(days=7).status_code, 201)


class Reglages(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.tre = self.e.user("caisse", "tresorier")

    def put(self, **kw):
        return self.pres.put("/api/gov/settings", json=kw)

    def test_valeurs_hors_limites_refusees_sans_rien_modifier(self):
        avant = self.pres.get("/api/gov").get_json()
        for kw in ({"seuil": -1}, {"alert_pct": 101}, {"alert_pct": -1}, {"delegation_max_days": 0}, {"delegation_max_days": 91}, {"adhesion_fee": 10 ** 7 + 1},
                   {"cotisation_fee": -5}, {"seuil": "abc"}, {"seuil": None}, {"seuil": [1]}, {"seuil": 10 ** 12 + 1}, {"alert_pct": "12.5"}):
            self.assertEqual(self.put(**kw).status_code, 400, kw)
        self.assertEqual(self.pres.get("/api/gov").get_json(), avant)

    def test_modification_conservee_et_journalisee(self):
        r = self.put(seuil=75000, cotisation_fee=6000, rule_modif=False, org_contact="x" * 300)
        self.assertEqual(r.status_code, 200)
        g = r.get_json()
        self.assertEqual((g["seuil"], g["cotisation_fee"], g["rule_modif"], len(g["org_contact"])), (75000, 6000, False, 200))
        self.assertEqual(self.tre.get("/api/receipts").get_json()["fees"]["cotisation"], 6000)           # les montants des reçus suivent
        audit = str(self.pres.get("/api/audit").get_json())
        self.assertIn("seuil=75000", audit)
        self.assertIn("rule_modif=False", audit)
        self.put(seuil=75000)
        self.assertIn("aucun changement", str(self.pres.get("/api/audit").get_json()))

    def test_reserve_au_president(self):
        self.assertEqual(self.tre.put("/api/gov/settings", json={"seuil": 1}).status_code, 403)
        self.assertEqual(self.pres.get("/api/gov").status_code, 200)


class Mandats(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.pres = self.e.pres
        self.e.user("caisse", "tresorier")
        self.e.user("tres2", "contributeur")
        self.e.user("pres2", "contributeur")
        self.start, self.end = date.today().isoformat(), (date.today() + timedelta(days=730)).isoformat()

    def renew(self, **kw):
        body = {"reference": "Bureau 2027-2029", "start_date": self.start, "end_date": self.end, "president": "pres", "treasurer": "tres2", **kw}
        return self.pres.post("/api/mandates", json=body)

    def roles(self, client=None):
        return {u["username"]: u["role"] for u in (client or self.pres).get("/api/users").get_json()["users"]}

    def test_installation_du_nouveau_bureau(self):
        r = self.renew()
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(self.roles(), {"pres": "president", "caisse": "lecteur", "tres2": "tresorier", "pres2": "contributeur"})   # l'ancien trésorier devient lecteur
        m = self.e.m.store.mandate_active()
        self.assertEqual((m["president"], m["treasurer"], m["reference"]), ("pres", "tres2", "Bureau 2027-2029"))
        self.assertEqual(self.e.m.current_mandat(), "Bureau 2027-2029")
        self.assertIn("Prise de fonction", str(self.e.users["tres2"].get("/api/notifications").get_json()))
        self.assertIn("Fin de mandat", str(self.e.users["caisse"].get("/api/notifications").get_json()))
        self.assertIn("Bureau installé", str(self.pres.get("/api/audit").get_json()))

    def test_donnees_invalides(self):
        cas = [({"reference": ""}, "référence"), ({"end_date": self.start}, "fin"), ({"start_date": "demain"}, "Date de début"), ({"end_date": ""}, "Date de fin"),
               ({"treasurer": "pres"}, "différentes"), ({"treasurer": "inconnu"}, "comptes existants"), ({"president": "inconnu"}, "comptes existants")]
        for kw, fragment in cas:
            r = self.renew(**kw)
            self.assertEqual(r.status_code, 400, kw)
            self.assertIn(fragment, r.get_json()["error"], kw)
        self.assertIsNone(self.e.m.store.mandate_active())                        # aucun mandat n'a été installé

    def test_se_retrograder_demande_une_confirmation(self):
        r = self.renew(president="pres2")
        self.assertEqual((r.status_code, r.get_json().get("needs_confirm")), (409, True))
        self.assertEqual(self.roles()["pres"], "president")                      # rien n'a changé
        self.assertEqual(self.renew(president="pres2", confirm_demotion=True).status_code, 201)
        self.assertEqual(self.roles(self.e.users["pres2"])["pres"], "lecteur")   # le nouveau président constate la rétrogradation
        self.assertEqual(self.pres.get("/api/users").status_code, 403)           # l'ancien président a perdu ses droits immédiatement

    def test_demandes_en_attente_bloquent_le_renouvellement(self):
        self.e.gov(proof_required=False)
        vid = self.e.users["caisse"].post("/api/validations", json={"kind": "depense", "motif": "Achat", "data": fin(250000)}).get_json()["id"]
        self.e.users["caisse"].post(f"/api/validations/{vid}/submit")
        r = self.renew()
        self.assertEqual(r.status_code, 409)
        self.assertIn("en attente", r.get_json()["error"])
        self.assertEqual(self.roles()["caisse"], "tresorier")                    # tout ou rien
        self.pres.post(f"/api/validations/{vid}/decision", json={"decision": "refuser", "reason": "Pas maintenant"})
        self.assertEqual(self.renew().status_code, 201)

    def test_les_titulaires_en_fonction_ne_se_suppriment_pas(self):
        self.renew()
        r = self.pres.delete("/api/users/tres2")
        self.assertEqual(r.status_code, 409)
        self.assertIn("renouvellement", r.get_json()["error"])
        self.assertEqual(self.pres.delete("/api/users/pres2").status_code, 200)   # un simple compte se supprime

    def test_reserve_au_president(self):
        self.assertEqual(self.e.users["caisse"].post("/api/mandates", json={"reference": "x"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()

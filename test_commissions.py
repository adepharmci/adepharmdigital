"""Mot de passe oublié (code remis par le président) et commissions (bilans d'activité, requêtes à la trésorerie)."""
import time
import unittest

from common import PDF, PRES, PW, USER_PW, Env, upload
from test_2fa import load_app


def titres(client):
    return [n["title"] for n in client.get("/api/notifications").get_json()["items"]]


class MotDePasseOublie(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.e.user("marie", "lecteur")
        self.pub = self.e.m.app.test_client()

    def demande(self, nom="marie", client=None):
        return (client or self.pub).post("/api/password/forgot", json={"username": nom})

    def code(self, nom="marie", pw=PW):
        r = self.e.pres.post(f"/api/users/{nom}/reset-code", json={"password": pw})
        return r

    def reset(self, code, pw="NouveauMdp2026", nom="marie"):
        return self.pub.post("/api/password/reset", json={"username": nom, "code": code, "password": pw})

    def test_la_demande_repond_pareil_compte_connu_ou_inconnu(self):
        a, b = self.demande("marie"), self.demande("personne-ici")
        self.assertEqual((a.status_code, a.get_json()), (b.status_code, b.get_json()))

    def test_la_demande_previent_le_president_et_marque_le_compte(self):
        self.demande()
        self.assertIn("Mot de passe oublié", titres(self.e.pres))
        u = {x["username"]: x for x in self.e.pres.get("/api/users").get_json()["users"]}["marie"]
        self.assertTrue(u["reset_requested"])
        self.assertFalse(u["reset_code_active"])

    def test_inconnu_ne_notifie_personne(self):
        self.demande("personne-ici")
        self.assertNotIn("Mot de passe oublié", titres(self.e.pres))

    def test_une_seule_notification_toutes_les_dix_minutes(self):
        self.demande(); self.demande(); self.demande()
        self.assertEqual(titres(self.e.pres).count("Mot de passe oublié"), 1)

    def test_parcours_complet(self):
        ancien = self.e.users["marie"]
        self.demande()
        r = self.code()
        self.assertEqual(r.status_code, 200)
        code = r.get_json()["code"]
        self.assertRegex(code, r"^[A-Z0-9]{4}-[A-Z0-9]{4}$")
        self.assertEqual(self.reset(code.lower().replace("-", " ")).status_code, 200)  # saisie tolérante : minuscules, espaces
        self.assertEqual(self.pub.post("/api/login", json={"username": "marie", "password": USER_PW}).status_code, 401)
        self.assertEqual(self.pub.post("/api/login", json={"username": "marie", "password": "NouveauMdp2026"}).status_code, 200)
        self.assertEqual(ancien.get("/api/me").status_code, 401)  # les anciennes sessions sont fermées
        self.assertEqual(self.reset(code).status_code, 400)  # usage unique
        self.assertIn("Mot de passe réinitialisé", titres(self.e.pres))
        u = {x["username"]: x for x in self.e.pres.get("/api/users").get_json()["users"]}["marie"]
        self.assertFalse(u["reset_requested"] or u["reset_code_active"])

    def test_le_code_n_est_jamais_stocke_en_clair(self):
        code = self.code().get_json()["code"]
        rec = self.e.m.store.get("config", "pwreset:marie")
        self.assertNotIn(code.replace("-", ""), str(rec))

    def test_emission_exige_le_mot_de_passe_du_president(self):
        self.assertEqual(self.code(pw="MauvaisMdp123").status_code, 403)
        self.assertFalse(self.e.m.store.get("config", "pwreset:marie"))

    def test_seul_le_president_emet_un_code(self):
        self.e.user("treso", "tresorier")
        self.assertEqual(self.e.users["treso"].post("/api/users/marie/reset-code", json={"password": USER_PW}).status_code, 403)

    def test_pas_de_code_pour_son_propre_compte_ni_pour_un_inconnu(self):
        self.assertEqual(self.code(PRES).status_code, 400)
        self.assertEqual(self.code("personne-ici").status_code, 404)

    def test_cinq_codes_faux_annulent_le_code(self):
        code = self.code().get_json()["code"]
        for _ in range(5):
            self.assertEqual(self.reset("AAAA-AAAA").status_code, 400)
        self.assertEqual(self.reset(code).status_code, 400)

    def test_code_expire(self):
        code = self.code().get_json()["code"]
        rec = self.e.m.store.get("config", "pwreset:marie")
        rec["expires"] = int(time.time()) - 1
        self.e.m.store.update("config", "pwreset:marie", rec, "t")
        self.assertEqual(self.reset(code).status_code, 400)

    def test_mot_de_passe_faible_ne_consomme_pas_le_code(self):
        code = self.code().get_json()["code"]
        self.assertEqual(self.reset(code, pw="court1").status_code, 400)
        self.assertEqual(self.reset(code, pw="marie12345").status_code, 400)  # contient l'identifiant
        self.assertEqual(self.reset(code).status_code, 200)

    def test_le_code_d_un_compte_ne_marche_pas_pour_un_autre(self):
        self.e.user("paul", "lecteur")
        code = self.code("marie").get_json()["code"]
        self.assertEqual(self.reset(code, nom="paul").status_code, 400)

    def test_sans_code_emis_aucune_reinitialisation(self):
        self.demande()
        self.assertEqual(self.reset("AAAA-AAAA").status_code, 400)

    def test_limite_par_adresse(self):
        codes = [self.demande("personne-ici").status_code for _ in range(12)]
        self.assertEqual(codes[:10], [200] * 10)
        self.assertEqual(codes[10:], [429, 429])
        self.assertEqual(self.pub.post("/api/login", json={"username": PRES, "password": PW}).status_code, 200)  # la connexion n'est pas gênée

    def test_classer_la_demande(self):
        self.demande()
        self.assertEqual(self.e.pres.delete("/api/users/marie/reset-code").status_code, 200)
        u = {x["username"]: x for x in self.e.pres.get("/api/users").get_json()["users"]}["marie"]
        self.assertFalse(u["reset_requested"])

    def test_nouveau_mot_de_passe_par_le_president_regle_la_demande(self):
        self.demande()
        self.e.pres.put("/api/users/marie", json={"password": "Autre2026Motdepasse"})
        self.assertIsNone(self.e.m.store.get("config", "pwreset:marie"))

    def test_audit_sans_secret(self):
        code = self.code().get_json()["code"]
        self.reset(code)
        texte = str(self.e.pres.get("/api/audit").get_json())
        self.assertIn("Code de réinitialisation émis", texte)
        self.assertNotIn(code, texte)
        self.assertNotIn("NouveauMdp2026", texte)

    def test_urgence_du_president_par_variables(self):
        m = load_app(RESET_PASSWORD_USER=PRES, RESET_PASSWORD_NEW="Urgence2026Solide")
        c = m.app.test_client()
        self.assertEqual(c.post("/api/login", json={"username": PRES, "password": PW}).status_code, 401)  # l'ancien mot de passe ne marche plus
        self.assertEqual(c.post("/api/login", json={"username": PRES, "password": "Urgence2026Solide"}).status_code, 200)
        self.assertIn("procédure d'urgence", str(c.get("/api/audit").get_json()))

    def test_urgence_refuse_un_mot_de_passe_faible_ou_un_compte_inconnu(self):
        for env in ({"RESET_PASSWORD_USER": PRES, "RESET_PASSWORD_NEW": "faible"}, {"RESET_PASSWORD_USER": "fantome", "RESET_PASSWORD_NEW": "Urgence2026Solide"}):
            m = load_app(**env)
            self.assertEqual(m.app.test_client().post("/api/login", json={"username": PRES, "password": PW}).status_code, 200)


class Commissions(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        e = self.e
        self.resp = e.user("resp", "lecteur")      # un simple lecteur peut être responsable d'une commission
        self.memb = e.user("memb", "lecteur")
        self.autre = e.user("autre", "contributeur")
        self.treso = e.user("treso", "tresorier")
        self.cid = self.creer("Commission Communication", [("resp", "responsable"), ("memb", "membre")])

    def creer(self, nom, membres):
        r = self.e.pres.post("/api/commissions", json={"name": nom, "mission": "Faire connaître l'association",
                                                       "members": [{"username": u, "role": f} for u, f in membres]})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def rapport(self, client=None, **kw):
        d = {"title": "Campagne de décembre", "summary": "Résumé de la campagne menée.", "results": "Résultats obtenus sur le terrain.", "participants": 40, "spent": 15000, **kw}
        r = (client or self.memb).post(f"/api/commissions/{self.cid}/reports", json=d)
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def requete(self, montant=20000, envoyer=True):
        r = self.resp.post(f"/api/commissions/{self.cid}/requests", json={"title": "Affiches et impression", "motif": "Impression de 200 affiches pour la campagne.", "amount": montant})
        self.assertEqual(r.status_code, 201, r.get_json())
        qid = r.get_json()["id"]
        if envoyer:
            self.assertEqual(self.resp.post(f"/api/commission-requests/{qid}/submit").status_code, 200)
        return qid

    def decider(self, qid, **kw):
        return self.treso.post(f"/api/commission-requests/{qid}/decision", json=kw)

    def detail(self, client):
        return client.get(f"/api/commissions/{self.cid}")

    # ---- création et visibilité
    def test_seul_le_president_cree_et_modifie(self):
        for c in (self.resp, self.treso, self.autre):
            self.assertEqual(c.post("/api/commissions", json={"name": "Pirate", "members": []}).status_code, 403)
            self.assertEqual(c.put(f"/api/commissions/{self.cid}", json={"name": "Autre nom"}).status_code, 403)

    def test_validation_de_la_creation(self):
        p = self.e.pres
        self.assertEqual(p.post("/api/commissions", json={"name": "ab"}).status_code, 400)
        self.assertEqual(p.post("/api/commissions", json={"name": "Commission Communication"}).status_code, 409)
        self.assertEqual(p.post("/api/commissions", json={"name": "Nouvelle", "members": [{"username": "fantome", "role": "membre"}]}).status_code, 404)
        self.assertEqual(p.post("/api/commissions", json={"name": "Nouvelle", "members": [{"username": "resp", "role": "chef"}]}).status_code, 400)

    def test_chacun_ne_voit_que_ses_commissions(self):
        self.creer("Commission Santé", [("autre", "responsable")])
        noms = lambda c: sorted(x["name"] for x in c.get("/api/commissions").get_json()["commissions"])
        self.assertEqual(noms(self.resp), ["Commission Communication"])
        self.assertEqual(noms(self.autre), ["Commission Santé"])
        self.assertEqual(len(noms(self.e.pres)), 2)
        self.assertEqual(len(noms(self.treso)), 2)
        self.assertEqual(self.detail(self.autre).status_code, 404)

    def test_les_membres_sont_notifies_et_le_profil_les_liste(self):
        self.assertIn("Nouvelle commission", titres(self.resp))
        me = self.resp.get("/api/me").get_json()
        self.assertEqual([(c["id"], c["role"]) for c in me["commissions"]], [(self.cid, "responsable")])
        self.assertEqual(self.autre.get("/api/me").get_json()["commissions"], [])

    def test_modification_des_membres_notifie_les_changements(self):
        r = self.e.pres.put(f"/api/commissions/{self.cid}", json={"members": [{"username": "resp", "role": "responsable"}, {"username": "autre", "role": "membre"}]})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Commission", titres(self.autre))
        self.assertEqual(self.detail(self.memb).status_code, 404)  # retiré : plus d'accès

    def test_suppression_d_un_compte_retire_ses_adhesions(self):
        self.e.pres.delete("/api/users/memb")
        self.assertNotIn("memb", [m["username"] for m in self.detail(self.e.pres).get_json()["commission"]["members"]])

    # ---- bilans
    def test_bilan_parcours_complet(self):
        rid = self.rapport()
        self.assertEqual(self.autre.get(f"/api/commissions/{self.cid}").status_code, 404)
        self.assertEqual([r["id"] for r in self.detail(self.e.pres).get_json()["reports"]], [])  # brouillon invisible du président
        self.assertEqual(self.memb.put(f"/api/commission-reports/{rid}", json={"title": "Campagne de décembre 2026", "summary": "Résumé complété ici.", "results": "Résultats complétés."}).status_code, 200)
        self.assertEqual(self.memb.post(f"/api/commission-reports/{rid}/submit").status_code, 200)
        self.assertIn("Nouveau bilan d'activité", titres(self.e.pres))
        self.assertEqual(self.memb.put(f"/api/commission-reports/{rid}", json={"title": "Trop tard"}).status_code, 409)
        self.assertEqual(self.memb.post(f"/api/commission-reports/{rid}/submit").status_code, 409)
        self.assertEqual([r["status"] for r in self.detail(self.e.pres).get_json()["reports"]], ["soumis"])
        self.assertEqual(self.e.pres.post(f"/api/commission-reports/{rid}/review", json={"note": "Merci, bon travail."}).status_code, 200)
        self.assertEqual(self.e.pres.post(f"/api/commission-reports/{rid}/review", json={}).status_code, 409)
        self.assertIn("Bilan pris en compte", titres(self.memb))
        self.assertEqual(self.detail(self.memb).get_json()["reports"][0]["status"], "pris_en_compte")

    def test_bilan_incomplet_refuse_a_l_envoi(self):
        rid = self.rapport(summary="court", results="")
        self.assertEqual(self.memb.post(f"/api/commission-reports/{rid}/submit").status_code, 400)

    def test_bilan_seul_l_auteur_ou_le_responsable_envoie(self):
        rid = self.rapport(client=self.resp)
        self.assertEqual(self.memb.post(f"/api/commission-reports/{rid}/submit").status_code, 403)
        self.assertEqual(self.memb.delete(f"/api/commission-reports/{rid}").status_code, 403)
        self.assertEqual(self.autre.post(f"/api/commission-reports/{rid}/submit").status_code, 404)
        rid2 = self.rapport(client=self.memb)
        self.assertEqual(self.resp.post(f"/api/commission-reports/{rid2}/submit").status_code, 200)  # le responsable peut

    def test_bilan_champs_invalides(self):
        for kw in ({"participants": "abc"}, {"spent": -5}, {"period_start": "2026-12-31", "period_end": "2026-01-01"}, {"activity_id": "inexistante"}, {"title": ""}):
            r = self.memb.post(f"/api/commissions/{self.cid}/reports", json={"title": "Titre valable", **kw})
            self.assertIn(r.status_code, (400, 404), kw)

    def test_bilan_supprimer_un_brouillon_seulement(self):
        rid = self.rapport()
        self.assertEqual(self.memb.delete(f"/api/commission-reports/{rid}").status_code, 200)
        rid = self.rapport()
        self.memb.post(f"/api/commission-reports/{rid}/submit")
        self.assertEqual(self.memb.delete(f"/api/commission-reports/{rid}").status_code, 409)

    def test_seul_le_president_prend_un_bilan_en_compte(self):
        rid = self.rapport()
        self.memb.post(f"/api/commission-reports/{rid}/submit")
        for c in (self.resp, self.treso):
            self.assertEqual(c.post(f"/api/commission-reports/{rid}/review", json={}).status_code, 403)

    # ---- requêtes de financement
    def test_seul_le_responsable_adresse_une_requete(self):
        r = self.memb.post(f"/api/commissions/{self.cid}/requests", json={"title": "Affiches", "motif": "Justification suffisante.", "amount": 5000})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.treso.post(f"/api/commissions/{self.cid}/requests", json={"title": "Affiches", "motif": "Justification suffisante.", "amount": 5000}).status_code, 403)

    def test_validation_d_une_requete(self):
        for kw in ({"amount": 0}, {"amount": -3}, {"amount": "abc"}, {"motif": "court"}, {"title": ""}, {"needed_date": "31/12/2026"}):
            d = {"title": "Affiches", "motif": "Justification suffisante.", "amount": 5000, **kw}
            self.assertEqual(self.resp.post(f"/api/commissions/{self.cid}/requests", json=d).status_code, 400, kw)

    def test_le_tresorier_ne_voit_pas_les_brouillons(self):
        self.requete(envoyer=False)
        self.assertEqual(self.detail(self.treso).get_json()["requests"], [])
        self.assertEqual(len(self.detail(self.resp).get_json()["requests"]), 1)

    def test_accord_sous_le_seuil_cree_la_depense(self):
        qid = self.requete(20000)
        self.assertIn("Nouvelle requête de financement", titres(self.treso))
        self.assertEqual([x["id"] for x in self.treso.get("/api/commissions").get_json()["inbox"]["requests"]], [qid])
        r = self.decider(qid, decision="accorder", amount=15000, note="Accordé en partie", mode="Wave")
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertEqual(j["status"], "accordee")
        fin = self.e.finances(self.treso)[j["finance_id"]]
        self.assertEqual((fin["type"], fin["montant"], fin["categorie"], fin["mode"]), ("Dépense", 15000, "Financement commission", "Wave"))
        self.assertTrue(fin["reference"].startswith("COM-"))
        self.assertIn("Financement accordé", titres(self.resp))
        q = self.detail(self.resp).get_json()["requests"][0]
        self.assertEqual((q["status"], q["granted"], q["finance_id"]), ("accordee", 15000, j["finance_id"]))
        self.assertEqual(self.decider(qid, decision="refuser", note="Trop tard pour refuser").status_code, 409)  # décision unique
        self.assertEqual(self.treso.get("/api/commissions").get_json()["inbox"]["requests"], [])

    def test_accord_au_dessus_du_demande_refuse(self):
        qid = self.requete(20000)
        self.assertEqual(self.decider(qid, decision="accorder", amount=30000).status_code, 400)
        self.assertEqual(self.decider(qid, decision="accorder", amount=0).status_code, 400)
        self.assertEqual(self.decider(qid, decision="accorder", amount="abc").status_code, 400)
        self.assertEqual(self.decider(qid, decision="n'importe quoi").status_code, 400)

    def test_precisions_puis_nouvel_envoi(self):
        qid = self.requete()
        self.assertEqual(self.decider(qid, decision="preciser", note="x").status_code, 400)  # message obligatoire
        self.assertEqual(self.decider(qid, decision="preciser", note="Merci de joindre un devis.").status_code, 200)
        self.assertIn("Précisions demandées par la trésorerie", titres(self.resp))
        self.assertEqual(self.decider(qid, decision="accorder").status_code, 409)  # plus en attente
        self.assertEqual(self.resp.put(f"/api/commission-requests/{qid}", json={"title": "Affiches et impression", "motif": "Devis joint : 18 000 FCFA tout compris.", "amount": 18000}).status_code, 200)
        self.assertEqual(self.resp.post(f"/api/commission-requests/{qid}/submit").status_code, 200)
        self.assertEqual(self.decider(qid, decision="accorder").get_json()["status"], "accordee")

    def test_refus_motive_informe_le_president(self):
        qid = self.requete()
        self.assertEqual(self.decider(qid, decision="refuser", note="").status_code, 400)
        self.assertEqual(self.decider(qid, decision="refuser", note="Budget épuisé ce trimestre.").status_code, 200)
        self.assertIn("Requête de commission refusée", titres(self.e.pres))
        q = self.detail(self.resp).get_json()["requests"][0]
        self.assertEqual((q["status"], q["decision_note"]), ("refusee", "Budget épuisé ce trimestre."))
        self.assertEqual(self.resp.post(f"/api/commission-requests/{qid}/withdraw").status_code, 409)

    def test_seule_la_tresorerie_decide(self):
        qid = self.requete()
        for c in (self.resp, self.memb, self.autre):
            self.assertEqual(c.post(f"/api/commission-requests/{qid}/decision", json={"decision": "accorder"}).status_code in (403, 404), True)
        self.assertEqual(self.e.pres.post(f"/api/commission-requests/{qid}/decision", json={"decision": "accorder"}).status_code, 403)  # un trésorier existe : le président supervise

    def test_sans_tresorier_le_president_tient_le_role(self):
        e = Env()
        e.user("resp", "lecteur")
        cid = e.pres.post("/api/commissions", json={"name": "Commission Santé", "members": [{"username": "resp", "role": "responsable"}]}).get_json()["id"]
        qid = e.users["resp"].post(f"/api/commissions/{cid}/requests", json={"title": "Dépistage", "motif": "Achat de matériel de dépistage.", "amount": 9000}).get_json()["id"]
        e.users["resp"].post(f"/api/commission-requests/{qid}/submit")
        self.assertEqual(e.pres.post(f"/api/commission-requests/{qid}/decision", json={"decision": "accorder"}).get_json()["status"], "accordee")

    def test_retrait_d_une_requete(self):
        qid = self.requete()
        self.assertEqual(self.resp.post(f"/api/commission-requests/{qid}/withdraw").status_code, 200)
        self.assertEqual(self.decider(qid, decision="accorder").status_code, 409)

    def test_supprimer_un_brouillon_seulement(self):
        qid = self.requete(envoyer=False)
        self.assertEqual(self.resp.delete(f"/api/commission-requests/{qid}").status_code, 200)
        qid = self.requete()
        self.assertEqual(self.resp.delete(f"/api/commission-requests/{qid}").status_code, 409)

    def test_au_dessus_du_seuil_passe_par_la_validation_du_president(self):
        self.e.gov(seuil=10000)
        qid = self.requete(50000)
        r = self.decider(qid, decision="accorder", amount=40000, note="Sous réserve de validation")
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertEqual(j["status"], "en_validation")
        self.assertEqual(self.e.finances(self.treso), {})  # rien n'est dépensé avant la validation
        self.assertEqual(self.resp.post(f"/api/commission-requests/{qid}/withdraw").status_code, 409)
        self.assertEqual(upload(self.treso, "devis.pdf", PDF, "validations", ref_id=j["validation_id"]).status_code, 201)
        self.assertEqual(self.treso.post(f"/api/validations/{j['validation_id']}/submit").status_code, 200)
        self.assertEqual(self.e.pres.post(f"/api/validations/{j['validation_id']}/decision", json={"decision": "approuver"}).status_code, 200)
        q = self.detail(self.resp).get_json()["requests"][0]
        self.assertEqual(q["status"], "accordee")
        fin = self.e.finances(self.treso)[q["finance_id"]]
        self.assertEqual((fin["montant"], fin["type"]), (40000, "Dépense"))
        self.assertIn("Financement validé par le président", titres(self.resp))

    def test_validation_refusee_par_le_president(self):
        self.e.gov(seuil=10000)
        qid = self.requete(50000)
        vid = self.decider(qid, decision="accorder").get_json()["validation_id"]
        upload(self.treso, "devis.pdf", PDF, "validations", ref_id=vid)
        self.treso.post(f"/api/validations/{vid}/submit")
        self.e.pres.post(f"/api/validations/{vid}/decision", json={"decision": "refuser", "reason": "Montant trop élevé."})
        q = self.detail(self.resp).get_json()["requests"][0]
        self.assertEqual((q["status"], q["decision_note"]), ("refusee", "Montant trop élevé."))
        self.assertEqual(self.e.finances(self.treso), {})
        self.assertIn("Financement refusé par le président", titres(self.resp))

    def test_brouillon_de_validation_supprime_remet_la_requete_en_attente(self):
        self.e.gov(seuil=10000)
        qid = self.requete(50000)
        vid = self.decider(qid, decision="accorder").get_json()["validation_id"]
        self.assertEqual(self.treso.delete(f"/api/validations/{vid}").status_code, 200)
        self.assertEqual(self.detail(self.resp).get_json()["requests"][0]["status"], "en_attente")
        self.assertEqual(self.decider(qid, decision="accorder", amount=5000).get_json()["status"], "accordee")

    # ---- dissolution
    def test_dissolution(self):
        qid = self.requete()
        self.assertEqual(self.e.pres.post(f"/api/commissions/{self.cid}/status", json={"status": "dissoute"}).status_code, 409)  # requête en cours
        self.decider(qid, decision="refuser", note="Pas de budget.")
        self.assertEqual(self.e.pres.post(f"/api/commissions/{self.cid}/status", json={"status": "dissoute"}).status_code, 200)
        self.assertEqual(self.memb.post(f"/api/commissions/{self.cid}/reports", json={"title": "Encore un bilan"}).status_code, 409)
        self.assertEqual(self.resp.get("/api/me").get_json()["commissions"], [])
        self.assertEqual(self.detail(self.resp).status_code, 200)  # l'historique reste consultable
        self.assertEqual(self.e.pres.post(f"/api/commissions/{self.cid}/status", json={"status": "active"}).status_code, 200)

    # ---- pièces jointes
    def test_pieces_jointes_d_une_requete(self):
        qid = self.requete(envoyer=False)
        r = upload(self.resp, "devis.pdf", PDF, "commissions", ref_id=qid)
        self.assertEqual(r.status_code, 201, r.get_json())  # un simple lecteur peut joindre une pièce à sa requête
        fid = r.get_json()["id"]
        self.assertEqual(upload(self.memb, "x.pdf", PDF, "commissions", ref_id=qid).status_code, 403)   # pas le responsable
        self.assertEqual(upload(self.autre, "x.pdf", PDF, "commissions", ref_id=qid).status_code, 403)  # pas membre
        self.assertEqual(self.autre.get(f"/api/files/{fid}").status_code, 404)
        self.assertEqual(self.treso.get(f"/api/files/{fid}").status_code, 404)  # brouillon : invisible de la trésorerie
        self.resp.post(f"/api/commission-requests/{qid}/submit")
        self.assertEqual(self.treso.get(f"/api/files/{fid}").status_code, 200)
        self.assertEqual(self.e.pres.get(f"/api/files/{fid}").status_code, 200)
        self.assertEqual(upload(self.resp, "autre.pdf", PDF, "commissions", ref_id=qid).status_code, 403)  # envoyée : plus de pièces
        self.assertEqual(self.resp.delete(f"/api/files/{fid}").status_code, 403)
        listes = lambda c, q="": c.get("/api/files" + q).get_json()
        self.assertEqual([f["id"] for f in listes(self.treso, f"?module=commissions&ref={qid}")], [fid])
        self.assertEqual(listes(self.autre), [])  # n'apparaît pas dans les archives d'un tiers
        self.assertEqual(self.autre.get(f"/api/files?module=commissions&ref={qid}").status_code, 404)

    def test_un_lecteur_ne_peut_toujours_pas_televerser_ailleurs(self):
        self.assertEqual(upload(self.resp, "x.pdf", PDF, "membres").status_code, 403)
        self.assertEqual(upload(self.resp, "x.pdf", PDF, "general").status_code, 403)

    def test_retirer_sa_propre_piece_tant_que_la_requete_est_un_brouillon(self):
        qid = self.requete(envoyer=False)
        fid = upload(self.resp, "devis.pdf", PDF, "commissions", ref_id=qid).get_json()["id"]
        self.assertEqual(self.resp.delete(f"/api/files/{fid}").status_code, 200)

    def test_pieces_d_un_bilan_pour_tous_les_membres(self):
        rid = self.rapport(client=self.memb)
        self.assertEqual(upload(self.memb, "photo.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20, "commissions", ref_id=rid).status_code, 201)
        self.assertEqual(upload(self.resp, "liste.pdf", PDF, "commissions", ref_id=rid).status_code, 201)

    # ---- bilan en PDF
    def test_bilan_en_pdf(self):
        rid = self.rapport(client=self.memb, summary="Première ligne <b>gras</b> & plus\nDeuxième ligne du résumé.", results="Résultats détaillés ici.")
        r = self.memb.get(f"/api/commission-reports/{rid}/pdf")
        self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"))
        self.assertTrue(r.data.startswith(b"%PDF"))
        self.assertIn("attachment", r.headers["Content-Disposition"])
        self.assertIn("bilan-commission-communication", r.headers["Content-Disposition"])
        self.assertEqual(self.resp.get(f"/api/commission-reports/{rid}/pdf").status_code, 200)  # tout membre de la commission
        self.assertEqual(self.autre.get(f"/api/commission-reports/{rid}/pdf").status_code, 404)  # un tiers n'y a pas accès
        self.assertEqual(self.e.pres.get(f"/api/commission-reports/{rid}/pdf").status_code, 404)  # brouillon : invisible du président
        self.memb.post(f"/api/commission-reports/{rid}/submit")
        for c in (self.e.pres, self.treso):
            self.assertEqual(c.get(f"/api/commission-reports/{rid}/pdf").status_code, 200)
        self.assertEqual(self.memb.get("/api/commission-reports/inconnu/pdf").status_code, 404)
        self.assertIn("Rapport exporté", str(self.e.pres.get("/api/audit").get_json()))

    def test_constructeur_de_bilan_et_moteurs(self):
        import reports
        rep = {"title": "Campagne", "summary": "Ligne 1\nLigne 2", "results": "OK", "difficulties": "", "next_steps": "Suite", "participants": 40, "spent": 15000,
               "period_start": "2026-12-01", "period_end": "2026-12-05", "author": "Marie", "status": "pris_en_compte", "reviewed_by": "Le Président", "review_note": "Bravo", "submitted_txt": "06/12/2026"}
        doc = reports.bilan("Communication", rep, "Journée santé", ["Marie"], {"generated_txt": "x", "president": "Le Président"})
        self.assertEqual([b.get("title") for b in doc["blocks"] if b["type"] == "text"], ["Résumé de l'activité", "Résultats obtenus", "Suite à donner", "Pris en compte par Le Président"])
        facts = dict(next(b for b in doc["blocks"] if b["type"] == "facts")["items"])
        self.assertEqual((facts["Période"], facts["Participants"]), ("du 01/12/2026 au 05/12/2026", "40"))
        self.assertTrue(reports.to_pdf(doc).startswith(b"%PDF"))
        self.assertTrue(reports.to_xlsx(doc).startswith(b"PK"))

    # ---- enveloppe budgétaire
    def commission_budgetee(self, budget):
        r = self.e.pres.post("/api/commissions", json={"name": "Commission Santé", "budget": budget, "members": [{"username": "resp", "role": "responsable"}]})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def requete_de(self, cid, montant):
        qid = self.resp.post(f"/api/commissions/{cid}/requests", json={"title": "Matériel de dépistage", "motif": "Achat de matériel pour la campagne.", "amount": montant}).get_json()["id"]
        self.resp.post(f"/api/commission-requests/{qid}/submit")
        return qid

    def test_enveloppe_budgetaire_plafonne_les_financements(self):
        cid = self.commission_budgetee(30000)
        info = lambda: self.treso.get(f"/api/commissions/{cid}").get_json()["commission"]
        self.assertEqual((info()["budget"], info()["committed"], info()["remaining"]), (30000, 0, 30000))
        q1 = self.requete_de(cid, 20000)
        self.assertEqual(self.decider(q1, decision="accorder").get_json()["status"], "accordee")
        self.assertEqual((info()["committed"], info()["remaining"]), (20000, 10000))
        q2 = self.requete_de(cid, 15000)
        r = self.decider(q2, decision="accorder")
        self.assertEqual(r.status_code, 409)
        self.assertIn("enveloppe", r.get_json()["error"])
        self.assertEqual(self.decider(q2, decision="accorder", amount=10000).status_code, 200)
        self.assertEqual(info()["remaining"], 0)
        self.assertEqual(self.resp.get("/api/commissions").get_json()["commissions"][-1]["remaining"] in (0, None), True)

    def test_un_refus_ne_consomme_pas_l_enveloppe_et_le_president_peut_la_revaloriser(self):
        cid = self.commission_budgetee(10000)
        q = self.requete_de(cid, 10000)
        self.decider(q, decision="refuser", note="Pas ce mois-ci.")
        self.assertEqual(self.treso.get(f"/api/commissions/{cid}").get_json()["commission"]["remaining"], 10000)
        self.assertEqual(self.e.pres.put(f"/api/commissions/{cid}", json={"budget": 50000}).status_code, 200)
        self.assertEqual(self.treso.get(f"/api/commissions/{cid}").get_json()["commission"]["remaining"], 50000)
        self.assertEqual(self.e.pres.put(f"/api/commissions/{cid}", json={"budget": 0}).status_code, 200)  # 0 = pas de plafond
        self.assertIsNone(self.treso.get(f"/api/commissions/{cid}").get_json()["commission"]["remaining"])
        self.assertEqual(self.e.pres.put(f"/api/commissions/{cid}", json={"budget": "abc"}).status_code, 400)
        self.assertEqual(self.resp.put(f"/api/commissions/{cid}", json={"budget": 1}).status_code, 403)

    def test_financement_en_validation_compte_dans_l_enveloppe(self):
        self.e.gov(seuil=1000)
        cid = self.commission_budgetee(30000)
        q = self.requete_de(cid, 25000)
        self.assertEqual(self.decider(q, decision="accorder").get_json()["status"], "en_validation")
        self.assertEqual(self.treso.get(f"/api/commissions/{cid}").get_json()["commission"]["remaining"], 5000)

    # ---- correction d'un bilan
    def test_correction_demandee_puis_bilan_renvoye(self):
        rid = self.rapport()
        self.memb.post(f"/api/commission-reports/{rid}/submit")
        pres = self.e.pres
        self.assertEqual(pres.post(f"/api/commission-reports/{rid}/correction", json={"note": ""}).status_code, 400)
        self.assertEqual(self.resp.post(f"/api/commission-reports/{rid}/correction", json={"note": "Précisez le budget."}).status_code, 403)
        self.assertEqual(pres.post(f"/api/commission-reports/{rid}/correction", json={"note": "Précisez les dépenses engagées."}).status_code, 200)
        self.assertEqual(pres.post(f"/api/commission-reports/{rid}/correction", json={"note": "Encore une fois"}).status_code, 409)
        self.assertIn("Correction demandée sur un bilan", titres(self.memb))
        r = self.detail(self.memb).get_json()["reports"][0]
        self.assertEqual((r["status"], r["review_note"]), ("a_corriger", "Précisez les dépenses engagées."))
        self.assertEqual(pres.post(f"/api/commission-reports/{rid}/review", json={}).status_code, 409)  # on ne valide pas un bilan à corriger
        self.assertEqual(upload(self.memb, "facture.pdf", PDF, "commissions", ref_id=rid).status_code, 201)
        self.assertEqual(self.memb.put(f"/api/commission-reports/{rid}", json={"title": "Campagne corrigée", "summary": "Résumé complété avec les dépenses.", "results": "Résultats confirmés.", "spent": 18000}).status_code, 200)
        self.assertEqual(self.memb.post(f"/api/commission-reports/{rid}/submit").status_code, 200)
        self.assertEqual(pres.post(f"/api/commission-reports/{rid}/review", json={"note": "Parfait."}).status_code, 200)
        self.assertEqual(self.memb.get(f"/api/commission-reports/{rid}/pdf").status_code, 200)

    def test_correction_impossible_sur_un_brouillon(self):
        rid = self.rapport()
        self.assertEqual(self.e.pres.post(f"/api/commission-reports/{rid}/correction", json={"note": "Trop tôt pour corriger."}).status_code, 409)

    # ---- fiche PDF d'une requête
    def test_requete_en_pdf(self):
        qid = self.requete(envoyer=False)
        r = self.resp.get(f"/api/commission-requests/{qid}/pdf")
        self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"))
        self.assertTrue(r.data.startswith(b"%PDF"))
        self.assertIn("requete-commission-communication", r.headers["Content-Disposition"])
        self.assertEqual(self.treso.get(f"/api/commission-requests/{qid}/pdf").status_code, 404)  # brouillon
        self.assertEqual(self.autre.get(f"/api/commission-requests/{qid}/pdf").status_code, 404)
        self.resp.post(f"/api/commission-requests/{qid}/submit")
        self.decider(qid, decision="accorder", amount=15000, note="Accordé")
        for c in (self.treso, self.e.pres, self.resp, self.memb):
            self.assertEqual(c.get(f"/api/commission-requests/{qid}/pdf").status_code, 200)
        import reports
        doc = reports.requete("Communication", {"title": "Affiches", "motif": "Pour la campagne.", "amount": 20000, "granted": 15000, "status": "accordee", "author": "Marie",
                                                 "decided_by": "Trésorier", "decided_txt": "18/12/2026", "decision_note": "Accordé en partie", "needed_date": "2026-12-20"},
                              "", ["Marie"], {"generated_txt": "x", "president": "P", "treasurer": "T"})
        self.assertTrue(reports.to_pdf(doc).startswith(b"%PDF") and reports.to_xlsx(doc).startswith(b"PK"))


class ImportMembres(unittest.TestCase):
    CSV = ("Nom;Prénoms;Promotion;Téléphone;Fonction;Statut;Date d'adhésion\n"
           "KOUASSI;Marie;2022;0700000000;;Actif;15/09/2022\n"
           "TRAORE;Issa;2021;+225 05 00 00 00 00;Trésorier adjoint;suspendu;2021-10-01\n"
           "KOUASSI;marie;2022;;;;\n"          # doublon dans le fichier
           "BAMBA;Awa;;;;Retraité;\n"          # statut inconnu
           ";Sans nom;;;;;\n"                  # nom manquant
           "DIALLO;Fanta;;;;;31/02/2022\n"     # date impossible
           "YAO;Koffi;;abc;;;\n").encode("utf-8")  # téléphone invalide

    def setUp(self):
        self.e = Env()
        self.treso = self.e.user("treso", "tresorier")

    def imp(self, client, data, name="membres.csv", confirm=False):
        import io
        return client.post("/api/members/import", data={"file": (io.BytesIO(data), name), **({"confirm": "1"} if confirm else {})}, content_type="multipart/form-data")

    def membres(self):
        return [x for c, _, x in self.e.m.store.records() if c == "membres"]

    def test_apercu_sans_rien_ecrire(self):
        r = self.imp(self.treso, self.CSV)
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertEqual((j["total"], j["ok"], j["doublons"], j["erreurs"], j["imported"]), (7, 2, 1, 4, 0))
        msgs = {x["line"]: x["message"] for x in j["rows"] if x["state"] != "ok"}
        self.assertIn("statut inconnu", msgs[5])
        self.assertIn("nom manquant", msgs[6])
        self.assertIn("date non reconnue", msgs[7])
        self.assertIn("téléphone invalide", msgs[8])
        self.assertEqual(self.membres(), [])

    def test_confirmation_cree_les_lignes_valides(self):
        j = self.imp(self.treso, self.CSV, confirm=True).get_json()
        self.assertEqual(j["imported"], 2)
        par_nom = {m["nom"]: m for m in self.membres()}
        self.assertEqual(sorted(par_nom), ["KOUASSI", "TRAORE"])
        t = par_nom["TRAORE"]
        self.assertEqual((t["statut"], t["date_adhesion"], t["fonction"], t["attendu"], t["paye"], t["exercice"]), ("Suspendu", "2021-10-01", "Trésorier adjoint", 0, 0, ""))
        self.assertEqual(par_nom["KOUASSI"]["date_adhesion"], "2022-09-15")
        self.assertIn("Import de membres", str(self.e.pres.get("/api/audit").get_json()))

    def test_second_import_du_meme_fichier_ne_cree_que_des_doublons(self):
        self.imp(self.treso, self.CSV, confirm=True)
        j = self.imp(self.treso, self.CSV).get_json()
        self.assertEqual((j["ok"], j["doublons"]), (0, 3))
        self.assertEqual(self.imp(self.treso, self.CSV, confirm=True).status_code, 400)  # rien de valide : refusé
        self.assertEqual(len(self.membres()), 2)

    def test_csv_excel_francais_cp1252_et_virgules(self):
        data = "nom,prénom,tel\nÉLOI,Zoé,0100000000\n".encode("cp1252")
        j = self.imp(self.treso, data, confirm=True).get_json()
        self.assertEqual(j["imported"], 1)
        self.assertEqual((self.membres()[0]["nom"], self.membres()[0]["prenoms"], self.membres()[0]["telephone"], self.membres()[0]["statut"]), ("ÉLOI", "Zoé", "0100000000", "Actif"))

    def test_classeur_xlsx(self):
        import io
        from datetime import datetime
        from openpyxl import Workbook
        wb = Workbook(); ws = wb.active
        ws.append(["Nom de famille", "Prénom", "Contact", "Date d'adhésion"])
        ws.append(["Koné", "Adama", 700000000, datetime(2023, 1, 5)])  # téléphone saisi comme nombre, date au format Excel
        ws.append([None, None, None, None])
        buf = io.BytesIO(); wb.save(buf)
        j = self.imp(self.treso, buf.getvalue(), "liste.xlsx", confirm=True).get_json()
        self.assertEqual(j["imported"], 1)
        m = self.membres()[0]
        self.assertEqual((m["nom"], m["telephone"], m["date_adhesion"]), ("Koné", "700000000", "2023-01-05"))

    def test_fichiers_refuses(self):
        for data, name, code in ((b"", "vide.csv", 400), (b"Prenom;Tel\nMarie;0700000000\n", "sansnom.csv", 400), (b"%PDF-1.4", "faux.xlsx", 400),
                                 (b"Nom\nX\n", "ancien.xls", 400), (b"Nom\n" + b"X" * (2 * 1024 * 1024 + 1), "gros.csv", 413), (b"Nom\n", "entete.csv", 400)):
            self.assertEqual(self.imp(self.treso, data, name).status_code, code, name)
        self.assertEqual(self.treso.post("/api/members/import", data={}, content_type="multipart/form-data").status_code, 400)

    def test_droits(self):
        c = self.e.user("simple", "contributeur")
        self.assertEqual(self.imp(c, self.CSV).status_code, 403)
        self.assertEqual(self.imp(self.e.user("lect", "lecteur"), self.CSV).status_code, 403)
        self.assertEqual(self.imp(self.e.pres, self.CSV).status_code, 403)  # un trésorier existe : lui seul importe
        e2 = Env()  # sans trésorier, le président tient la trésorerie
        self.assertEqual(self.imp(e2.pres, self.CSV, confirm=True).get_json()["imported"], 2)

    def test_modele_excel(self):
        r = self.treso.get("/api/members/import/template")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data.startswith(b"PK"))
        self.assertIn("modele-import-membres.xlsx", r.headers["Content-Disposition"])
        self.assertEqual(self.imp(self.treso, r.data, "modele.xlsx").get_json()["ok"], 1)  # le modèle lui-même est accepté (ligne d'exemple)


if __name__ == "__main__":
    unittest.main()

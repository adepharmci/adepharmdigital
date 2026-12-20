"""Sécurité transversale : droits de CHAQUE route, robustesse, sessions, mots de passe, en-têtes."""
import re
import time
import unittest

from test_2fa import load_app

PRES, PW = "pres", "MotDePasse2026ok"
ROLES = ["lecteur", "contributeur", "tresorier", "secretaire", "president"]
# Routes volontairement publiques (sans connexion). Toute autre route doit être protégée par @need(...).
PUBLIQUES = {("/", "GET"), ("/api/login", "POST"), ("/api/logo", "GET"), ("/api/logout", "POST"), ("/api/public/projets", "GET"),
             ("/health", "GET"), ("/manifest.webmanifest", "GET"), ("/projets", "GET"), ("/sw.js", "GET"),
             ("/api/password/forgot", "POST"), ("/api/password/reset", "POST"),
             ("/api/public/activites", "GET"), ("/api/public/partenaires", "GET"), ("/api/public/partenaires/<pid>/logo", "GET")}  # mot de passe oublié : publics, réponses sans fuite, limités par adresse


def concrete(rule):
    """/api/files/<fid> -> /api/files/x ; /x/<int:n> -> /x/1"""
    return re.sub(r"<(?:int:)?[^>]+>", lambda m: "1" if m.group(0).startswith("<int:") else "x", rule)


class Matrice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load_app()
        cls.pres = cls.m.app.test_client()
        assert cls.pres.post("/api/login", json={"username": PRES, "password": PW}).status_code == 200
        cls.clients = {"president": cls.pres}
        for role, name in (("lecteur", "lect1"), ("contributeur", "contr1"), ("tresorier", "treso1"), ("secretaire", "secr1")):
            assert cls.pres.post("/api/users", json={"username": name, "password": "Valeur2026Test", "role": role}).status_code == 201, role
            c = cls.m.app.test_client()
            assert c.post("/api/login", json={"username": name, "password": "Valeur2026Test"}).status_code == 200
            cls.clients[role] = c
        cls.routes = []
        for r in cls.m.app.url_map.iter_rules():
            if r.endpoint == "static":
                continue
            f = cls.m.app.view_functions[r.endpoint]
            for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
                cls.routes.append((concrete(r.rule), method, getattr(f, "_min_role", None), r.rule))

    ACCES = {"lecteur": ("lect1", "Valeur2026Test"), "contributeur": ("contr1", "Valeur2026Test"), "tresorier": ("treso1", "Valeur2026Test"),
             "secretaire": ("secr1", "Valeur2026Test"), "president": (PRES, PW)}

    def client(self, role):
        """Client connecté pour ce rôle ; rouvre la session si un autre test l'a fermée (les tests ne dépendent pas de leur ordre)."""
        c = self.clients[role]
        if c.get("/api/me").status_code != 200:
            user, pw = self.ACCES[role]
            assert c.post("/api/login", json={"username": user, "password": pw}).status_code == 200
        return c

    def call(self, client, method, url, **kw):
        return getattr(client, method.lower())(url, **kw)

    def test_il_y_a_bien_beaucoup_de_routes(self):
        self.assertGreater(len(self.routes), 70)  # garde-fou : le test ne doit pas devenir vide sans qu'on le voie

    def test_seules_les_routes_publiques_connues_sont_ouvertes(self):
        ouvertes = {(rule, method) for _, method, role, rule in self.routes if role is None}
        self.assertEqual(ouvertes, PUBLIQUES, "une route n'a pas @need(...) : la protéger, ou l'ajouter à PUBLIQUES si elle est volontairement publique")

    def test_anonyme_refuse_partout(self):
        anon = self.m.app.test_client()
        for url, method, role, rule in self.routes:
            if role is None:
                continue
            r = self.call(anon, method, url, json={})
            self.assertEqual(r.status_code, 401, f"{method} {rule} accessible sans connexion")

    def test_role_insuffisant_refuse_partout(self):
        for url, method, minrole, rule in self.routes:
            if minrole is None:
                continue
            for role in ROLES:
                if self.m.RANK[role] >= self.m.RANK[minrole]:
                    continue
                r = self.call(self.client(role), method, url, json={})
                self.assertEqual(r.status_code, 403, f"{method} {rule} : le rôle « {role} » (< {minrole}) devrait être refusé")

    def test_aucune_route_ne_plante_quoi_qu_on_lui_envoie(self):
        """Corps vide, JSON invalide, mauvais types : toujours une réponse propre (< 500), jamais une erreur serveur."""
        charges = [{"json": {}}, {"json": []}, {"data": "pas du json", "content_type": "application/json"},
                   {"json": {"id": None, "amount": "abc", "montant": [], "motif": 5, "reason": {}, "password": 1, "code": [], "data": "x"}}]
        plantes = []
        for url, method, minrole, rule in self.routes:
            if minrole is None and rule in ("/api/login", "/api/logout", "/"):
                continue  # connexion/déconnexion (elle ferme la session !) et page d'accueil (503 voulu sans interface compilée) : testées à part
            for role in ROLES:
                if minrole is not None and self.m.RANK[role] < self.m.RANK[minrole]:
                    continue
                for kw in charges:
                    r = self.call(self.client(role), method, url, **kw)
                    if r.status_code >= 500:
                        plantes.append((method, rule, role, r.status_code))
                if self.clients[role].get("/api/me").status_code != 200:  # une route n'a pas le droit de fermer la session par erreur
                    plantes.append((method, rule, role, "session fermée"))
        self.assertEqual(plantes, [])

    def test_la_matrice_couvre_les_routes_sensibles(self):
        par = {(rule, method): role for _, method, role, rule in self.routes}
        for cle, attendu in {("/api/vault", "GET"): "president", ("/api/restore", "POST"): "president", ("/api/mandates", "POST"): "president",
                             ("/api/users", "POST"): "president", ("/api/gov/settings", "PUT"): "president", ("/api/audit", "GET"): "president"}.items():
            self.assertEqual(par[cle], attendu, cle)
        self.assertFalse(any(m == "DELETE" and r == "/api/audit" for r, m in par), "le journal d'audit ne doit plus pouvoir être effacé")


class Sessions(unittest.TestCase):
    def setUp(self):
        self.m = load_app()
        self.c = self.m.app.test_client()
        self.login()

    def login(self, client=None, pw=PW, user=PRES):
        return (client or self.c).post("/api/login", json={"username": user, "password": pw})

    def age(self, **cols):
        with self.m.store._tx() as c:
            for k, delta in cols.items():
                c.execute(self.m.store.Q(f"UPDATE sessions SET {k}={k}-?"), (delta,))

    def test_session_expire_apres_2h_d_inactivite(self):
        self.assertEqual(self.c.get("/api/me").status_code, 200)
        self.age(seen=self.m.SESSION_IDLE + 5)
        self.assertEqual(self.c.get("/api/me").status_code, 401)

    def test_session_expire_apres_12h_meme_si_active(self):
        self.age(created=self.m.SESSION_ABS + 5)
        self.assertEqual(self.c.get("/api/me").status_code, 401)

    def test_session_encore_valable_juste_avant_la_limite(self):
        self.age(seen=self.m.SESSION_IDLE - 60)
        self.assertEqual(self.c.get("/api/me").status_code, 200)

    def test_deconnexion(self):
        self.assertEqual(self.c.post("/api/logout").status_code, 200)
        self.assertEqual(self.c.get("/api/me").status_code, 401)
        self.assertEqual(self.c.post("/api/logout").status_code, 200)         # se déconnecter deux fois ne plante pas
        self.assertEqual(self.m.app.test_client().post("/api/logout").status_code, 200)  # ni sans être connecté

    def test_cookie_de_session_protege(self):
        r = self.login(self.m.app.test_client())
        cookie = r.headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_mauvais_mot_de_passe_et_inconnu_meme_message(self):
        a = self.login(self.m.app.test_client(), "faux-mot-de-passe-1")
        b = self.login(self.m.app.test_client(), "faux-mot-de-passe-1", user="inconnu")
        self.assertEqual((a.status_code, b.status_code), (401, 401))
        self.assertEqual(a.get_json()["error"], b.get_json()["error"])        # on ne révèle pas quels identifiants existent

    def test_cinq_erreurs_bloquent_meme_le_bon_mot_de_passe(self):
        for _ in range(5):
            self.assertEqual(self.login(self.m.app.test_client(), "faux-mot-de-passe-1").status_code, 401)
        r = self.login(self.m.app.test_client())
        self.assertEqual(r.status_code, 429)
        self.assertIn("minute", r.get_json()["error"])
        self.assertEqual(self.c.get("/api/me").status_code, 200)               # la session déjà ouverte n'est pas touchée

    def test_le_blocage_se_leve_apres_15_minutes(self):
        for _ in range(5):
            self.login(self.m.app.test_client(), "faux-mot-de-passe-1")
        with self.m.store._tx() as c:
            c.execute(self.m.store.Q("UPDATE login_fail SET at=at-?"), (self.m.LOGIN_WINDOW + 5,))
        self.assertEqual(self.login(self.m.app.test_client()).status_code, 200)

    def test_en_tetes_de_securite(self):
        r = self.c.get("/api/me")
        h = r.headers
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertEqual(h["X-Frame-Options"], "DENY")
        self.assertEqual(h["Referrer-Policy"], "no-referrer")
        self.assertIn("default-src", h["Content-Security-Policy"])
        self.assertEqual(h["Cache-Control"], "no-store")                        # aucune donnée de l'API n'est mise en cache
        self.assertIn("camera=()", h["Permissions-Policy"])

    def test_requete_sans_json_refusee_proprement(self):
        for data in ("", "pas du json", "[1,2]", "null", '"texte"'):
            r = self.c.post("/api/password", data=data, content_type="application/json")
            self.assertEqual(r.status_code, 400, data)


class MotsDePasse(unittest.TestCase):
    def setUp(self):
        self.m = load_app()
        self.c = self.m.app.test_client()
        self.c.post("/api/login", json={"username": PRES, "password": PW})
        self.other = self.m.app.test_client()                                   # le même compte, connecté sur un autre appareil
        self.other.post("/api/login", json={"username": PRES, "password": PW})

    def change(self, old=PW, new="NouveauMdp2027x"):
        return self.c.post("/api/password", json={"old": old, "new": new})

    def test_changement_reussi_ferme_les_autres_appareils_garde_celui_ci(self):
        self.assertEqual(self.change().status_code, 200)
        self.assertEqual(self.c.get("/api/me").status_code, 200)
        self.assertEqual(self.other.get("/api/me").status_code, 401)
        self.assertEqual(self.m.app.test_client().post("/api/login", json={"username": PRES, "password": PW}).status_code, 401)
        self.assertEqual(self.m.app.test_client().post("/api/login", json={"username": PRES, "password": "NouveauMdp2027x"}).status_code, 200)

    def test_ancien_mot_de_passe_faux(self):
        r = self.change(old="pas-le-bon-1")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.m.app.test_client().post("/api/login", json={"username": PRES, "password": PW}).status_code, 200)  # rien n'a changé

    def test_politique_de_mot_de_passe(self):
        cas = {"court1": "8 caractères", "x" * 129 + "1": "128", "uniquementlettres": "lettres et des chiffres", "1234567890": "lettres et des chiffres",
               "pres2026xx": "trop facile", "password1": "trop facile", PW.upper(): None}
        for pw, fragment in cas.items():
            r = self.change(new=pw)
            if fragment is None:
                continue
            self.assertEqual(r.status_code, 400, pw)
            self.assertIn(fragment, r.get_json()["error"], pw)
        self.assertEqual(self.change(new=123456789).status_code, 400)           # un nombre n'est pas un mot de passe
        self.assertEqual(self.change(new=None).status_code, 400)

    def test_changement_journalise_sans_le_mot_de_passe(self):
        self.change()
        audit = str(self.c.get("/api/audit").get_json())
        self.assertIn("Mot de passe modifié", audit)
        self.assertNotIn("NouveauMdp2027x", audit)
        self.assertNotIn(PW, audit)

    def test_reinitialisation_par_le_president_deconnecte_le_compte(self):
        self.c.post("/api/users", json={"username": "agent1", "password": "Valeur2026Test", "role": "lecteur"})
        a = self.m.app.test_client()
        a.post("/api/login", json={"username": "agent1", "password": "Valeur2026Test"})
        self.assertEqual(a.get("/api/me").status_code, 200)
        self.assertEqual(self.c.put("/api/users/agent1", json={"password": "Remplace2027xx"}).status_code, 200)
        self.assertEqual(a.get("/api/me").status_code, 401)
        self.assertEqual(self.m.app.test_client().post("/api/login", json={"username": "agent1", "password": "Remplace2027xx"}).status_code, 200)
        self.assertEqual(self.c.put("/api/users/agent1", json={"password": "court"}).status_code, 400)
        self.assertEqual(self.c.put("/api/users/inconnu", json={"password": "Remplace2027xx"}).status_code, 404)
        self.assertEqual(self.c.put("/api/users/agent1", json={}).status_code, 400)

    def test_suppression_d_un_compte_ferme_sa_session(self):
        self.c.post("/api/users", json={"username": "agent2", "password": "Valeur2026Test", "role": "lecteur"})
        a = self.m.app.test_client()
        a.post("/api/login", json={"username": "agent2", "password": "Valeur2026Test"})
        self.assertEqual(self.c.delete("/api/users/agent2").status_code, 200)
        self.assertEqual(a.get("/api/me").status_code, 401)
        self.assertEqual(self.c.delete(f"/api/users/{PRES}").status_code, 400)  # on ne supprime pas son propre compte


if __name__ == "__main__":
    unittest.main()

"""Tests de la double authentification (lancer : python -m unittest discover -s tests -v).
Utilise le mode local (SQLite temporaire) : aucune base en ligne n'est touchée."""
import importlib
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


_PREC = None  # dernier module chargé : sa réserve de connexions PostgreSQL est fermée avant d'en ouvrir une autre


def _vider_postgres(url):
    """Repart d'une base VIDE. Sécurité : le nom de la base doit contenir « test » (ces tests effacent tout)."""
    import urllib.parse

    import psycopg
    nom = urllib.parse.urlparse(url).path.lstrip("/")
    if "test" not in nom.lower():
        raise RuntimeError(f"TEST_DATABASE_URL vise la base « {nom} » : son nom doit contenir « test », car les tests la VIDENT.")
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")


def load_app(**env):
    """Charge une application neuve. Par défaut : base SQLite temporaire. Avec TEST_DATABASE_URL : base PostgreSQL de test (vidée à chaque fois)."""
    global _PREC
    tmp = tempfile.mkdtemp()
    base = {"SECRET_KEY": "cle-de-test-" + "x" * 30, "ADMIN_USERNAME": "pres", "ADMIN_PASSWORD": "MotDePasse2026ok", "REQUIRE_2FA": "0", "PUSH_ENABLED": "1"}
    pg = os.environ.get("TEST_DATABASE_URL")
    if pg:
        for k in ("ADEPHARM_LOCAL", "LOCAL_DB"):
            os.environ.pop(k, None)
        base["DATABASE_URL"] = pg
        if _PREC is not None:
            try:
                _PREC.store.pool.close()
            except Exception:
                pass
        _vider_postgres(pg)
    else:
        os.environ.pop("DATABASE_URL", None)  # jamais de vraie base par accident : sans TEST_DATABASE_URL, on est toujours en SQLite temporaire
        base.update({"ADEPHARM_LOCAL": "1", "LOCAL_DB": os.path.join(tmp, "t.db")})
    base.update(env)
    for k in ("RESET_2FA_USER", "RESET_PASSWORD_USER", "RESET_PASSWORD_NEW"):
        os.environ.pop(k, None)
    os.environ.update(base)
    sys.modules.pop("app", None)
    _PREC = importlib.import_module("app")
    return _PREC


def code_now(mod, secret_spaced, offset=0):
    return mod.totp_at(secret_spaced.replace(" ", ""), int(time.time() // 30) + offset)


class TwoFA(unittest.TestCase):
    def setUp(self):
        self.m = load_app()
        self.c = self.m.app.test_client()

    def login(self, client, user="pres", pw="MotDePasse2026ok", **extra):
        return client.post("/api/login", json={"username": user, "password": pw, **extra})

    def enroll(self, client):
        r = client.post("/api/2fa/setup", json={"password": "MotDePasse2026ok"})
        self.assertEqual(r.status_code, 200, r.get_json())
        secret = r.get_json()["secret"]
        r = client.post("/api/2fa/enable", json={"code": code_now(self.m, secret)})
        self.assertEqual(r.status_code, 200, r.get_json())
        return secret, r.get_json()["codes"]

    def test_totp_vecteur_rfc6238(self):
        # Vecteur officiel RFC 6238 (secret « 12345678901234567890 », t=59 s -> 94287082 ; on garde les 6 derniers chiffres)
        import base64
        secret = base64.b32encode(b"12345678901234567890").decode()
        self.assertEqual(self.m.totp_at(secret, 59 // 30), "287082")

    def test_sans_2fa_connexion_normale(self):
        r = self.login(self.c)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("need_2fa", r.get_json())

    def test_cycle_complet(self):
        self.assertEqual(self.login(self.c).status_code, 200)
        secret, codes = self.enroll(self.c)
        self.assertEqual(len(codes), 8)
        # nouvelle connexion : le mot de passe seul ne suffit plus, et aucune session n'est créée
        c2 = self.m.app.test_client()
        r = self.login(c2)
        self.assertEqual(r.get_json(), {"need_2fa": True})
        self.assertEqual(c2.get("/api/me").status_code, 401)
        # mauvais code refusé
        self.assertEqual(self.login(c2, code="000000").status_code, 401)
        # bon code accepté (le code utilisé à l'activation est déjà « consommé » : on prend le suivant)
        r = self.login(c2, code=code_now(self.m, secret, +1))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json()["twofa"])
        self.assertEqual(c2.get("/api/me").status_code, 200)

    def test_pas_de_rejeu(self):
        self.login(self.c)
        secret, _ = self.enroll(self.c)
        good = code_now(self.m, secret, +1)
        self.assertEqual(self.login(self.m.app.test_client(), code=good).status_code, 200)
        self.assertEqual(self.login(self.m.app.test_client(), code=good).status_code, 401)  # même code : refusé

    def test_code_de_secours_usage_unique(self):
        self.login(self.c)
        _, codes = self.enroll(self.c)
        self.assertEqual(self.login(self.m.app.test_client(), code=codes[0]).status_code, 200)
        self.assertEqual(self.login(self.m.app.test_client(), code=codes[0]).status_code, 401)
        self.assertEqual(self.login(self.m.app.test_client(), code=codes[1].lower()).status_code, 200)  # minuscules acceptées
        self.assertEqual(self.c.get("/api/2fa").get_json()["codes_left"], 6)

    def test_blocage_apres_5_mauvais_codes(self):
        self.login(self.c)
        secret, _ = self.enroll(self.c)
        for _ in range(5):
            self.assertEqual(self.login(self.m.app.test_client(), code="111111").status_code, 401)
        r = self.login(self.m.app.test_client(), code=code_now(self.m, secret, +1))
        self.assertEqual(r.status_code, 429)  # même le bon code est refusé pendant le blocage

    def test_secret_chiffre_en_base(self):
        self.login(self.c)
        secret, _ = self.enroll(self.c)
        rec = self.m.twofa_get("pres")
        self.assertTrue(rec["secret"].startswith("v1."))
        self.assertNotIn(secret.replace(" ", ""), str(rec))

    def test_setup_exige_le_mot_de_passe(self):
        self.login(self.c)
        self.assertEqual(self.c.post("/api/2fa/setup", json={"password": "faux"}).status_code, 403)

    def test_desactivation_et_regeneration(self):
        self.login(self.c)
        secret, old = self.enroll(self.c)
        r = self.c.post("/api/2fa/codes", json={"password": "MotDePasse2026ok", "code": code_now(self.m, secret, +1)})
        self.assertEqual(r.status_code, 200, r.get_json())
        new = r.get_json()["codes"]
        self.assertEqual(self.login(self.m.app.test_client(), code=old[0]).status_code, 401)  # anciens codes invalidés
        self.assertEqual(self.login(self.m.app.test_client(), code=new[0]).status_code, 200)
        r = self.c.post("/api/2fa/disable", json={"password": "MotDePasse2026ok", "code": new[1]})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.login(self.m.app.test_client()).status_code, 200)  # plus de code demandé

    def test_reset_par_le_president(self):
        self.login(self.c)
        r = self.c.post("/api/users", json={"username": "tresor", "password": "Caisse2026Secure", "role": "tresorier"})
        self.assertEqual(r.status_code, 201, r.get_json())
        t = self.m.app.test_client()
        self.login(t, "tresor", "Caisse2026Secure")
        t.post("/api/2fa/setup", json={"password": "Caisse2026Secure"})
        sec = self.m.twofa_get("tresor")
        self.assertIsNotNone(sec)
        users = {u["username"]: u for u in self.c.get("/api/users").get_json()["users"]}
        self.assertFalse(users["tresor"]["twofa"])  # configuration commencée mais pas activée
        # activer réellement
        secret = self.m.vault_open(sec["secret"], "2fa:tresor", "totp")
        t.post("/api/2fa/enable", json={"code": self.m.totp_at(secret, int(time.time() // 30))})
        users = {u["username"]: u for u in self.c.get("/api/users").get_json()["users"]}
        self.assertTrue(users["tresor"]["twofa"])
        self.assertEqual(self.c.post("/api/users/pres/2fa/reset", json={"password": "MotDePasse2026ok"}).status_code, 400)  # pas sur soi-même
        self.assertEqual(self.c.post("/api/users/tresor/2fa/reset", json={"password": "faux"}).status_code, 403)
        self.assertEqual(self.c.post("/api/users/tresor/2fa/reset", json={"password": "MotDePasse2026ok"}).status_code, 200)
        self.assertEqual(self.login(self.m.app.test_client(), "tresor", "Caisse2026Secure").status_code, 200)


class Obligatoire(unittest.TestCase):
    def setUp(self):
        self.m = load_app(REQUIRE_2FA="1")
        self.c = self.m.app.test_client()

    def test_acces_bloque_tant_que_non_active(self):
        r = self.c.post("/api/login", json={"username": "pres", "password": "MotDePasse2026ok"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["twofa_missing"])
        self.assertEqual(self.c.get("/api/me").status_code, 200)  # permis : nécessaire à l'écran d'activation
        r = self.c.get("/api/data")
        self.assertEqual(r.status_code, 403)
        self.assertTrue(r.get_json()["need_2fa_setup"])
        self.assertEqual(self.c.get("/api/audit").status_code, 403)

    def test_acces_rendu_apres_activation_et_pas_de_desactivation(self):
        self.c.post("/api/login", json={"username": "pres", "password": "MotDePasse2026ok"})
        s = self.c.post("/api/2fa/setup", json={"password": "MotDePasse2026ok"}).get_json()["secret"]
        r = self.c.post("/api/2fa/enable", json={"code": self.m.totp_at(s.replace(" ", ""), int(time.time() // 30))})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.c.get("/api/data").status_code, 200)
        self.assertEqual(self.c.post("/api/2fa/disable", json={"password": "MotDePasse2026ok", "code": r.get_json()["codes"][0]}).status_code, 403)

    def test_lecteur_non_concerne(self):
        self.c.post("/api/login", json={"username": "pres", "password": "MotDePasse2026ok"})
        # le président crée un compte lecteur, qui n'est pas soumis à l'obligation
        s = self.c.post("/api/2fa/setup", json={"password": "MotDePasse2026ok"}).get_json()["secret"]
        self.c.post("/api/2fa/enable", json={"code": self.m.totp_at(s.replace(" ", ""), int(time.time() // 30))})
        r = self.c.post("/api/users", json={"username": "lect", "password": "Consulte2026Secure", "role": "lecteur"})
        self.assertEqual(r.status_code, 201, r.get_json())
        l = self.m.app.test_client()
        self.assertEqual(l.post("/api/login", json={"username": "lect", "password": "Consulte2026Secure"}).get_json()["twofa_missing"], False)
        self.assertEqual(l.get("/api/data").status_code, 200)


class Urgence(unittest.TestCase):
    def test_variable_reset_2fa_user(self):
        m = load_app()
        c = m.app.test_client()
        c.post("/api/login", json={"username": "pres", "password": "MotDePasse2026ok"})
        s = c.post("/api/2fa/setup", json={"password": "MotDePasse2026ok"}).get_json()["secret"]
        c.post("/api/2fa/enable", json={"code": m.totp_at(s.replace(" ", ""), int(time.time() // 30))})
        self.assertTrue(m.twofa_enabled("pres"))
        os.environ["RESET_2FA_USER"] = "pres"  # redémarrage du serveur avec la variable d'urgence, MÊME base (SQLite : LOCAL_DB inchangé ; PostgreSQL : DATABASE_URL)
        sys.modules.pop("app", None)
        m2 = importlib.import_module("app")
        os.environ.pop("RESET_2FA_USER", None)
        self.assertFalse(m2.twofa_enabled("pres"))
        r = m2.app.test_client().post("/api/login", json={"username": "pres", "password": "MotDePasse2026ok"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("need_2fa", r.get_json())


if __name__ == "__main__":
    unittest.main()

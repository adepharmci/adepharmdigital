"""Tests de sécurité et d'intégrité.  Lancer :  python -m unittest discover -s tests -v"""
import io, os, sqlite3, sys, tempfile, unittest

os.environ.pop("DATABASE_URL", None)
os.environ["LOCAL_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A, db  # noqa: E402

PUBLIC = {"/api/login", "/api/logout", "/api/public/projets"}


class Client:
    def __init__(self, user=None, pw="TestPassword-2026"):
        self.c = A.app.test_client()
        self.h = {}
        if user:
            r = self.c.post("/api/login", json={"username": user, "password": pw})
            self.h = {"X-CSRF-Token": r.get_json()["csrf"]}

    def req(self, m, url, **kw):
        kw.setdefault("headers", self.h)
        return getattr(self.c, m)(url, **kw)

    def __getattr__(self, m):
        return lambda url, **kw: self.req(m, url, **kw)


def setup_users():
    adm = Client("admin", "LocalDevOnly-ChangeMe-2026")
    for u, r in (("lect", "lecteur"), ("contrib", "contributeur"), ("sgen", "secretaire")):
        adm.post("/api/users", json={"username": u, "password": "TestPassword-2026", "role": r})
    return adm


class Security(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adm = setup_users()

    def test_every_api_route_requires_login(self):
        anon = Client()
        for rule in A.app.url_map.iter_rules():
            if not rule.rule.startswith("/api/") or rule.rule in PUBLIC:
                continue
            url = rule.rule.replace("<col>", "membres").replace("<rid>", "x").replace("<fid>", "x").replace("<name>", "x")
            for m in rule.methods - {"HEAD", "OPTIONS"}:
                r = anon.req(m.lower(), url, json={} if m != "GET" else None)
                self.assertIn(r.status_code, (401, 403), f"{m} {rule.rule} accessible sans connexion")

    def test_roles(self):
        lect, co, sg = Client("lect"), Client("contrib"), Client("sgen")
        self.assertEqual(lect.post("/api/c/membres", json={"nom": "x"}).status_code, 403)
        self.assertEqual(co.post("/api/c/membres", json={"nom": "x"}).status_code, 201)
        rid = co.post("/api/c/membres", json={"nom": "y"}).get_json()["id"]
        self.assertEqual(co.delete(f"/api/c/membres/{rid}").status_code, 403)
        self.assertEqual(co.post("/api/c/finances", json={"type": "Recette", "montant": 5}).status_code, 403)
        self.assertEqual(co.post("/api/c/courriers", json={"objet": "x"}).status_code, 403)
        self.assertEqual(sg.post("/api/c/courriers", json={"objet": "x"}).status_code, 201)
        self.assertEqual(sg.post("/api/c/finances", json={"type": "Recette", "montant": 5}).status_code, 403)
        for who in (lect, co, sg):
            for url in ("/api/users", "/api/audit", "/api/audit/verify", "/api/backup/files"):
                self.assertEqual(who.get(url).status_code, 403, url)
        self.assertEqual(len(lect.get("/api/data").get_json()["finances"]), 0)
        self.assertEqual(lect.get("/api/data").get_json()["courriers"], [])

    def test_publish_only_by_president(self):
        co = Client("contrib")
        r = co.post("/api/c/projets", json={"nom": "P", "publie": "Oui"}).get_json()
        self.assertEqual(r["publie"], "Non")
        self.assertEqual(self.adm.post("/api/c/projets", json={"nom": "Q", "publie": "Oui", "statut": "En cours"}).status_code, 201)
        self.assertIn("Q", [p["nom"] for p in Client().get("/api/public/projets").get_json()])

    def test_csrf(self):
        c = Client("lect")
        self.assertEqual(c.post("/api/password", json={"old": "TestPassword-2026", "new": "AnotherPassword-2026"}, headers={}).status_code, 403)
        self.assertEqual(c.post("/api/password", json={"old": "TestPassword-2026", "new": "AnotherPassword-2026"}, headers={"X-CSRF-Token": "faux"}).status_code, 403)

    def test_login_rate_limit_and_injection(self):
        for _ in range(5):
            self.assertEqual(Client().post("/api/login", json={"username": "victime", "password": "WrongPassword-2026"}).status_code, 401)
        self.assertEqual(Client().post("/api/login", json={"username": "victime", "password": "WrongPassword-2026"}).status_code, 429)
        self.assertEqual(Client().post("/api/login", json={"username": "' OR 1=1 --", "password": "WrongPassword-2026"}).status_code, 401)
        self.assertTrue(db.run("SELECT 1 FROM users WHERE username='admin'"))

    def test_validation(self):
        co = Client("contrib")
        bad = [("/api/c/activites", {"nom": "a", "date": "31/12/2026"}), ("/api/c/membres", {"nom": "a", "paye": -5}),
               ("/api/c/membres", {"nom": "a", "paye": "abc"}), ("/api/c/partenaires", {"nom": "a", "email": "pas-un-email"}),
               ("/api/c/transactions", {"partenaire": "inexistant", "type": "Apport reçu", "montant": 5}),
               ("/api/c/inconnu", {})]
        for url, d in bad:
            self.assertIn(co.post(url, json=d).status_code, (400, 403, 404), (url, d))
        self.assertEqual(self.adm.post("/api/c/finances", json={"type": "Cadeau", "montant": 1}).status_code, 400)
        r = co.post("/api/c/membres", json={"nom": "'; DROP TABLE users;--"})
        self.assertEqual(r.status_code, 201)
        self.assertTrue(db.run("SELECT 1 FROM users LIMIT 1"))

    def test_files(self):
        co, lect = Client("contrib"), Client("lect")
        up = lambda cl, m, name, data, ref="": cl.post("/api/files", data={"file": (io.BytesIO(data), name), "module": m, "ref_id": ref}, content_type="multipart/form-data")
        self.assertEqual(up(co, "general", "ok.pdf", b"%PDF-1.4 x").status_code, 201)
        self.assertEqual(up(co, "general", "faux.pdf", b"MZ\x90\x00 programme").status_code, 400)
        self.assertEqual(up(co, "general", "virus.exe", b"MZ").status_code, 400)
        self.assertEqual(up(co, "general", "gros.pdf", b"%PDF" + b"0" * (9 * 1024 * 1024)).status_code, 413)
        self.assertEqual(up(lect, "general", "a.pdf", b"%PDF-1.4").status_code, 403)
        self.assertEqual(up(co, "courriers", "a.pdf", b"%PDF-1.4").status_code, 403)
        cid = Client("sgen").post("/api/c/courriers", json={"objet": "L"}).get_json()["id"]
        fid = up(Client("sgen"), "courriers", "l.pdf", b"%PDF-1.4", cid).get_json()["id"]
        self.assertEqual(lect.get(f"/api/files/{fid}").status_code, 404)  # introuvable : on ne révèle pas son existence
        self.assertEqual(Client("sgen").get(f"/api/files/{fid}").status_code, 200)

    def test_audit_chain_and_tamper_protection(self):
        co = Client("contrib")
        rid = co.post("/api/c/membres", json={"nom": "Traoré", "telephone": "0102030405"}).get_json()["id"]
        co.put(f"/api/c/membres/{rid}", json={"nom": "Traoré", "telephone": "0999999999", "fonction": "Trésorier"})
        self.assertTrue(self.adm.get("/api/audit/verify").get_json()["ok"])
        rows = db.run("SELECT * FROM audit WHERE module='membres' AND record_id=?", rid)
        self.assertEqual([r["action"] for r in rows], ["create", "update"])
        blob = " ".join(str(v) for r in db.run("SELECT * FROM audit") for v in r.values())
        self.assertNotIn("0102030405", blob); self.assertNotIn("scrypt", blob); self.assertNotIn("pbkdf2", blob)
        con = sqlite3.connect(os.environ["LOCAL_DB"])
        with self.assertRaises(sqlite3.DatabaseError):
            con.execute("UPDATE audit SET actor='pirate' WHERE id=1")
        con.execute("DROP TRIGGER audit_no_update"); con.execute("UPDATE audit SET actor='pirate' WHERE id=1"); con.commit()
        r = self.adm.get("/api/audit/verify").get_json()
        self.assertFalse(r["ok"]); self.assertEqual(r["broken_id"], 1)
        con.execute("UPDATE audit SET actor='admin' WHERE id=1"); con.commit(); con.close()  # remise en état pour la suite

    def test_partner_delete_is_atomic_and_cascades(self):
        co = Client("contrib")
        pid = co.post("/api/c/partenaires", json={"nom": "Pharma"}).get_json()["id"]
        for _ in range(2):
            self.assertEqual(co.post("/api/c/transactions", json={"partenaire": pid, "type": "Apport reçu", "montant": 10, "date": "2026-01-02"}).status_code, 201)
        self.assertEqual(self.adm.delete(f"/api/c/partenaires/{pid}").status_code, 200)
        left = [t for t in self.adm.get("/api/data").get_json()["transactions"] if t["partenaire"] == pid]
        self.assertEqual(left, [])

    def test_password_policy_and_restore_integrity(self):
        self.assertEqual(self.adm.post("/api/users", json={"username": "shortpw", "password": "short", "role": "lecteur"}).status_code, 400)
        # A transaction without a restored partner must never replace live records.
        before = len(self.adm.get("/api/data").get_json()["membres"])
        bad = {"partenaires": [], "transactions": [{"id": "tx-1", "partenaire": "missing", "type": "Apport reçu", "montant": 10}]}
        response = self.adm.post("/api/restore", json=bad)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(self.adm.get("/api/data").get_json()["membres"]), before)


if __name__ == "__main__":
    unittest.main()

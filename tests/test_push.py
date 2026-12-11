"""Tests des alertes sur téléphone (Web Push). Un faux « service de notification » local reçoit les envois ;
le test joue le rôle du téléphone : il déchiffre avec sa clé privée et vérifie la signature VAPID."""
import http.server
import json
import os
import struct
import threading
import time
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from test_2fa import load_app

PRES, PW = "pres", "MotDePasse2026ok"


class FakePushService:
    def __init__(self):
        self.received, self.code = [], 201
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                outer.received.append({"path": self.path, "headers": dict(self.headers), "body": self.rfile.read(n)})
                self.send_response(outer.code)
                if outer.code == 302:  # redirection vers une « adresse interne » : ne doit pas être suivie
                    self.send_header("Location", f"http://127.0.0.1:{outer.port}/interne")
                self.end_headers()

            def do_GET(self):
                outer.received.append({"path": self.path, "headers": dict(self.headers), "body": b""})
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, name="abc"):
        return f"http://127.0.0.1:{self.port}/push/{name}"

    def wait(self, n=1, timeout=6):
        end = time.time() + timeout
        while time.time() < end and len(self.received) < n:
            time.sleep(0.05)
        return self.received

    def stop(self):
        self.httpd.shutdown()


class Phone:
    """Un téléphone fictif : paire de clés + secret d'authentification, comme un vrai abonnement navigateur."""
    def __init__(self, endpoint):
        self.priv = ec.generate_private_key(ec.SECP256R1())
        self.pub = self.priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.auth = os.urandom(16)
        self.endpoint = endpoint

    def subscription(self, m):
        return {"endpoint": self.endpoint, "keys": {"p256dh": m.b64u(self.pub), "auth": m.b64u(self.auth)}}

    def decrypt(self, body):
        salt, (rs, idlen) = body[:16], struct.unpack(">IB", body[16:21])
        as_pub, cipher = body[21:21 + idlen], body[21 + idlen:]
        shared = self.priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
        ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=self.auth, info=b"WebPush: info\x00" + self.pub + as_pub).derive(shared)
        cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
        nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt, info=b"Content-Encoding: nonce\x00").derive(ikm)
        plain = AESGCM(cek).decrypt(nonce, cipher, None)
        assert plain.endswith(b"\x02")
        return json.loads(plain[:-1])


class Push(unittest.TestCase):
    def setUp(self):
        self.m = load_app()
        self.svc = FakePushService()
        self.addCleanup(self.svc.stop)
        self.pres = self.m.app.test_client()
        self.assertEqual(self.pres.post("/api/login", json={"username": PRES, "password": PW}).status_code, 200)

    def make_user(self, name="deleg", pw="Relais2026Secure"):
        r = self.pres.post("/api/users", json={"username": name, "password": pw, "role": "contributeur"})
        self.assertEqual(r.status_code, 201, r.get_json())
        c = self.m.app.test_client()
        self.assertEqual(c.post("/api/login", json={"username": name, "password": pw}).status_code, 200)
        return c

    def subscribe(self, client, phone):
        r = client.post("/api/push/subscribe", json=phone.subscription(self.m))
        self.assertEqual(r.status_code, 200, r.get_json())

    def delegate(self, who="deleg"):
        r = self.pres.post("/api/delegations", json={"delegate": who, "days": 3, "reason": "Absence du président en déplacement"})
        self.assertEqual(r.status_code, 201, r.get_json())

    # ------------------------------------------------------------------ protocole
    def test_chiffrement_vecteur_officiel_rfc8291(self):
        u = self.m.unb64u
        priv = ec.derive_private_key(int.from_bytes(u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
        got = self.m.webpush_encrypt(
            b"When I grow up, I want to be a watermelon",
            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg",
            as_priv=priv, salt=u("DGv6ra1nlYgDCS1FRnbzlw"))
        self.assertEqual(self.m.b64u(got), "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")

    # ------------------------------------------------------------------ flux réel : le président délègue, le délégué est alerté
    def test_alerte_recue_dechiffree_et_signee(self):
        c = self.make_user()
        phone = Phone(self.svc.url())
        self.subscribe(c, phone)
        self.delegate()
        got = self.svc.wait(1)
        self.assertEqual(len(got), 1, "aucune alerte reçue par le service de notification")
        req = got[0]
        self.assertEqual(req["path"], "/push/abc")
        self.assertEqual(req["headers"]["Content-Encoding"], "aes128gcm")
        # contenu : titre seulement, jamais le détail (motif, montants…)
        msg = phone.decrypt(req["body"])
        self.assertEqual(msg["title"], "Délégation de validation")
        self.assertNotIn("Absence", json.dumps(msg, ensure_ascii=False))
        self.assertNotIn("FCFA", json.dumps(msg, ensure_ascii=False))
        # signature VAPID : vérifiable avec la clé publique annoncée par le serveur
        auth = req["headers"]["Authorization"]
        self.assertTrue(auth.startswith("vapid t="))
        jwt, k = auth[len("vapid t="):].split(", k=")
        h, p, sig = jwt.split(".")
        claims = json.loads(self.m.unb64u(p))
        self.assertEqual(claims["aud"], f"http://127.0.0.1:{self.svc.port}")
        self.assertGreater(claims["exp"], time.time())
        self.assertLess(claims["exp"], time.time() + 24 * 3600)
        pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), self.m.unb64u(k))
        raw = self.m.unb64u(sig)
        pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{h}.{p}".encode(), ec.ECDSA(hashes.SHA256()))
        with self.assertRaises(InvalidSignature):  # et une signature falsifiée est bien refusée
            pub.verify(encode_dss_signature(1, 2), f"{h}.{p}".encode(), ec.ECDSA(hashes.SHA256()))
        self.assertEqual(self.pres.get("/api/push").get_json()["public_key"], k)

    def test_pas_d_alerte_si_la_requete_echoue(self):
        c = self.make_user()
        self.subscribe(c, Phone(self.svc.url()))
        with self.m.app.test_request_context("/api/x"):
            self.m.store.notify(["deleg"], "test", "Ne doit pas partir", "")
            self.m.app.process_response(self.m.app.response_class(status=400))
        time.sleep(1)
        self.assertEqual(self.svc.received, [])
        with self.m.app.test_request_context("/api/x"):
            self.m.store.notify(["deleg"], "test", "Doit partir", "")
            self.m.app.process_response(self.m.app.response_class(status=200))
        self.assertEqual(len(self.svc.wait(1)), 1)

    def test_aucun_effet_sans_abonnement_et_notification_interne_conservee(self):
        self.make_user()
        self.delegate()  # le délégué n'a aucun appareil abonné
        time.sleep(0.5)
        self.assertEqual(self.svc.received, [])
        c = self.m.app.test_client()
        c.post("/api/login", json={"username": "deleg", "password": "Relais2026Secure"})
        notifs = c.get("/api/notifications").get_json()
        self.assertTrue(any("Délégation" in str(n) for n in (notifs.get("items") or notifs.get("notifications") or notifs)))

    def test_push_desactive(self):
        m = load_app(PUSH_ENABLED="0")
        c = m.app.test_client()
        c.post("/api/login", json={"username": PRES, "password": PW})
        self.assertFalse(c.get("/api/push").get_json()["available"])

    # ------------------------------------------------------------------ appareils
    def test_appareil_desinscrit_410_est_oublie(self):
        c = self.make_user()
        self.subscribe(c, Phone(self.svc.url()))
        self.assertEqual(c.get("/api/push").get_json()["devices"], 1)
        self.svc.code = 410
        self.delegate()
        self.svc.wait(1)
        end = time.time() + 5
        while time.time() < end and c.get("/api/push").get_json()["devices"] != 0:
            time.sleep(0.1)
        self.assertEqual(c.get("/api/push").get_json()["devices"], 0)

    def test_maximum_5_appareils_et_desinscription(self):
        c = self.make_user()
        phones = [Phone(self.svc.url(f"d{i}")) for i in range(7)]
        for p in phones:
            self.subscribe(c, p)
        self.assertEqual(c.get("/api/push").get_json()["devices"], 5)
        self.subscribe(c, phones[6])  # même appareil : remplacé, pas dupliqué
        self.assertEqual(c.get("/api/push").get_json()["devices"], 5)
        c.post("/api/push/unsubscribe", json={"endpoint": phones[6].endpoint})
        self.assertEqual(c.get("/api/push").get_json()["devices"], 4)

    def test_envoi_de_test_et_limite(self):
        c = self.make_user()
        phone = Phone(self.svc.url())
        self.subscribe(c, phone)
        r = c.post("/api/push/test")
        self.assertEqual((r.status_code, r.get_json()["sent"]), (200, 1), r.get_json())
        self.assertIn("Essai", phone.decrypt(self.svc.wait(1)[0]["body"])["title"])
        self.assertEqual(c.post("/api/push/test").status_code, 429)

    # ------------------------------------------------------------------ sécurité
    def test_adresses_refusees(self):
        c = self.make_user()
        ok = Phone("x").subscription(self.m)["keys"]
        for ep in ["https://evil.example/x", "https://169.254.169.254/latest/meta-data", "https://fcm.googleapis.com.evil.example/x",
                   "https://evilfcm.googleapis.com.attaquant.net/x", "http://fcm.googleapis.com/x", "https://user@fcm.googleapis.com/x",
                   "https://fcm.googleapis.com:8443/x", "file:///etc/passwd", "", "https://fcm.googleapis.com/" + "a" * 700]:
            r = c.post("/api/push/subscribe", json={"endpoint": ep, "keys": ok})
            self.assertEqual(r.status_code, 400, ep)
        for ep in ["https://fcm.googleapis.com/fcm/send/abc", "https://updates.push.services.mozilla.com/wpush/v2/abc", "https://web.push.apple.com/abc",
                   "https://wns2-par02p.notify.windows.com/w/?token=abc"]:
            self.assertTrue(self.m.push_endpoint_ok(ep), ep)

    def test_http_local_refuse_en_production(self):
        self.m.LOCAL = False  # simule la production : plus aucune exception pour 127.0.0.1
        try:
            self.assertFalse(self.m.push_endpoint_ok("http://127.0.0.1:9/x"))
            self.assertFalse(self.m.push_endpoint_ok("https://127.0.0.1/x"))
        finally:
            self.m.LOCAL = True

    def test_cles_invalides_refusees(self):
        c = self.make_user()
        r = c.post("/api/push/subscribe", json={"endpoint": self.svc.url(), "keys": {"p256dh": "abc", "auth": "def"}})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(c.post("/api/push/subscribe", json={"endpoint": self.svc.url()}).status_code, 400)

    def test_redirection_non_suivie(self):
        self.svc.code = 302
        sub = {"endpoint": self.svc.url(), "p256dh": self.m.b64u(Phone("x").pub), "auth": self.m.b64u(os.urandom(16))}
        self.assertEqual(self.m.push_send_one(sub, b"{}"), 302)
        time.sleep(0.3)
        self.assertEqual([r["path"] for r in self.svc.received], ["/push/abc"])  # jamais « /interne »

    def test_cle_vapid_stable_et_chiffree_en_base(self):
        k1 = self.pres.get("/api/push").get_json()["public_key"]
        rec = self.m.store.get("config", "vapid")
        self.assertTrue(rec["priv"].startswith("v1."))
        self.m._vapid = None  # redémarrage simulé : la clé est relue en base, pas régénérée
        self.assertEqual(self.pres.get("/api/push").get_json()["public_key"], k1)

    def test_suppression_du_compte_retire_ses_appareils(self):
        c = self.make_user()
        self.subscribe(c, Phone(self.svc.url()))
        self.assertIsNotNone(self.m.store.get("config", "push:deleg"))
        self.assertEqual(self.pres.delete("/api/users/deleg").status_code, 200)
        self.assertIsNone(self.m.store.get("config", "push:deleg"))


if __name__ == "__main__":
    unittest.main()

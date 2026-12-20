"""Documents (téléversement, téléchargement, suppression), logo, pages statiques."""
import io
import os
import tempfile
import unittest

from PIL import Image

from test_2fa import load_app

PRES, PW = "pres", "MotDePasse2026ok"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
ZIP = b"PK\x03\x04" + b"\x00" * 30


def img(fmt, size=(8, 8)):
    b = io.BytesIO()
    Image.new("RGB", size, (31, 111, 235)).save(b, fmt)
    return b.getvalue()


def make(m, name, pw="Valeur2026Test", role="lecteur"):
    pres = m.app.test_client()
    assert pres.post("/api/login", json={"username": PRES, "password": PW}).status_code == 200
    return pres


class ContenuAttendu(unittest.TestCase):
    """content_ok : le contenu doit correspondre à l'extension (fonction pure)."""

    @classmethod
    def setUpClass(cls):
        cls.m = load_app()

    def test_formats_valides(self):
        ok = {"pdf": PDF, "png": img("PNG"), "jpg": img("JPEG"), "jpeg": img("JPEG"), "webp": img("WEBP"), "docx": ZIP, "xlsx": ZIP, "pptx": ZIP, "odt": ZIP, "zip": ZIP,
              "doc": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 20, "xls": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "txt": "Bonjour é à".encode(), "csv": b"a;b\n1;2\n"}
        for ext, data in ok.items():
            self.assertTrue(self.m.content_ok(ext, data), ext)

    def test_contenus_deguises_refuses(self):
        html, exe = b"<html><script>alert(1)</script></html>", b"MZ\x90\x00\x03" + b"\x00" * 20
        for ext in ("pdf", "png", "jpg", "jpeg", "webp", "docx", "xlsx", "pptx", "odt", "ods", "odp", "zip", "doc", "xls", "ppt"):
            for faux in (html, exe, b""):
                self.assertFalse(self.m.content_ok(ext, faux), f"{ext} : {faux[:6]!r}")
        self.assertFalse(self.m.content_ok("png", img("JPEG")))     # un JPEG renommé en .png
        self.assertFalse(self.m.content_ok("txt", b"abc\x00def"))   # binaire renommé en .txt
        self.assertFalse(self.m.content_ok("csv", b"\x00" * 10))


class Fichiers(unittest.TestCase):
    def setUp(self):
        self.m = load_app()
        self.pres = self.m.app.test_client()
        self.pres.post("/api/login", json={"username": PRES, "password": PW})
        self.users = {}
        for role, name in (("lecteur", "lect1"), ("contributeur", "contr1"), ("tresorier", "treso1"), ("secretaire", "secr1")):
            self.pres.post("/api/users", json={"username": name, "password": "Valeur2026Test", "role": role})
            c = self.m.app.test_client()
            c.post("/api/login", json={"username": name, "password": "Valeur2026Test"})
            self.users[role] = c

    def up(self, client, name="doc.pdf", data=PDF, module="general", **extra):
        return client.post("/api/files", data={"module": module, "file": (io.BytesIO(data), name), **extra}, content_type="multipart/form-data")

    def test_cycle_televersement_liste_telechargement_suppression(self):
        r = self.up(self.users["contributeur"], "Statuts 2026.pdf", note="version signée")
        self.assertEqual(r.status_code, 201, r.get_json())
        fid = r.get_json()["id"]
        lst = self.users["contributeur"].get("/api/files?module=general").get_json()
        self.assertEqual([(x["name"], x["size"]) for x in lst], [("Statuts 2026.pdf", len(PDF))])
        d = self.users["lecteur"].get(f"/api/files/{fid}")                       # un lecteur peut consulter
        self.assertEqual((d.status_code, d.data), (200, PDF))
        self.assertTrue(d.headers["Content-Disposition"].startswith("attachment; filename*=UTF-8''Statuts%202026"))
        self.assertEqual(d.headers["Content-Security-Policy"], "sandbox")        # un document téléchargé ne peut exécuter aucun script
        self.assertEqual(d.headers["Cache-Control"], "private, no-store")
        self.assertEqual(self.users["contributeur"].delete(f"/api/files/{fid}").status_code, 403)   # seul le président supprime
        self.assertEqual(self.pres.delete(f"/api/files/{fid}").status_code, 200)
        self.assertEqual(self.users["lecteur"].get(f"/api/files/{fid}").status_code, 404)           # supprimé : plus téléchargeable
        self.assertEqual(self.pres.get("/api/files?module=general").get_json(), [])
        self.assertIn("Document ajouté", str(self.pres.get("/api/audit").get_json()))

    def test_affichage_dans_le_navigateur_seulement_pour_pdf_et_images(self):
        pdf = self.up(self.pres, "a.pdf").get_json()["id"]
        zipf = self.up(self.pres, "a.zip", ZIP).get_json()["id"]
        self.assertTrue(self.pres.get(f"/api/files/{pdf}?inline=1").headers["Content-Disposition"].startswith("inline"))
        self.assertTrue(self.pres.get(f"/api/files/{zipf}?inline=1").headers["Content-Disposition"].startswith("attachment"))
        self.assertTrue(self.pres.get(f"/api/files/{pdf}").headers["Content-Disposition"].startswith("attachment"))

    def test_types_et_contenus_refuses(self):
        for name, data in (("virus.exe", b"MZ" + b"\x00" * 10), ("page.html", b"<html>x</html>"), ("image.svg", b"<svg onload=alert(1)></svg>"), ("script.js", b"alert(1)"),
                           ("shell.php", b"<?php ?>"), ("sans_extension", PDF), ("archive.pdf.exe", PDF), ("note.", b"abc")):
            r = self.up(self.pres, name, data)
            self.assertEqual(r.status_code, 400, name)
            self.assertIn("Type non autorisé", r.get_json()["error"], name)
        r = self.up(self.pres, "faux.pdf", b"<html><script>alert(1)</script></html>")
        self.assertEqual(r.status_code, 400)
        self.assertIn("ne correspond pas", r.get_json()["error"])
        self.assertEqual(self.up(self.pres, "vide.pdf", b"").status_code, 400)
        self.assertEqual(self.pres.post("/api/files", data={"module": "general"}, content_type="multipart/form-data").status_code, 400)  # aucun fichier
        self.assertEqual(self.pres.get("/api/files?module=general").get_json(), [])   # rien n'a été enregistré

    def test_nom_de_fichier_assaini(self):
        for envoye, attendu in (("../../etc/passwd.pdf", "passwd.pdf"), ("dossier/sous-dossier/facture.pdf", "facture.pdf"), ("MAJUSCULES.PDF", "MAJUSCULES.PDF"), ("reçu été.pdf", "reçu été.pdf")):
            fid = self.up(self.pres, envoye).get_json()
            self.assertEqual(fid["name"], attendu, envoye)
        win = self.up(self.pres, "C:\\Users\\moi\\facture.pdf").get_json()["name"]             # chemin Windows : aucun séparateur ne subsiste
        self.assertTrue(win.endswith("facture.pdf") and "\\" not in win and "/" not in win, win)
        long = self.up(self.pres, "a" * 400 + ".pdf")                                  # avant : l'extension était coupée -> « type non autorisé »
        self.assertEqual(long.status_code, 201, long.get_json())
        self.assertTrue(long.get_json()["name"].endswith(".pdf") and len(long.get_json()["name"]) <= 150)

    def test_en_tete_de_telechargement_non_injectable(self):
        # un nom contenant des sauts de ligne (déjà en base) ne doit pas pouvoir fabriquer un en-tête HTTP
        meta = {"id": "f1", "module": "general", "ref_id": "", "name": "a\r\nSet-Cookie: pirate=1; x.pdf", "size": len(PDF), "mime": "application/pdf", "mandat": "M", "note": "", "by": "pres"}
        self.m.store.file_add(meta, PDF)
        r = self.pres.get("/api/files/f1")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("pirate", r.headers.get("Set-Cookie", ""))
        self.assertNotIn("\n", r.headers["Content-Disposition"])
        self.assertIn("%0D%0A", r.headers["Content-Disposition"])

    def test_taille_et_quota(self):
        self.m.MAX_UP = 100
        r = self.up(self.pres, "gros.pdf", PDF + b"x" * 200)
        self.assertEqual(r.status_code, 413, r.get_json())
        self.m.MAX_UP = 8 * 1024 * 1024
        self.m.FILES_QUOTA = len(PDF) + 5
        self.assertEqual(self.up(self.pres, "un.pdf").status_code, 201)
        r = self.up(self.pres, "deux.pdf")
        self.assertEqual(r.status_code, 507, r.get_json())

    def test_droits_selon_le_module(self):
        self.assertEqual(self.up(self.users["lecteur"]).status_code, 403)                          # un lecteur ne téléverse pas
        self.assertEqual(self.up(self.users["contributeur"], module="courriers").status_code, 403)  # courriers : secrétariat
        self.assertEqual(self.up(self.users["secretaire"], module="courriers").status_code, 201)
        self.assertEqual(self.up(self.users["contributeur"], module="finances").status_code, 403)  # finances : trésorerie seulement
        self.assertEqual(self.up(self.users["tresorier"], module="finances").status_code, 201)
        self.assertEqual(self.up(self.pres, module="finances").status_code, 403)                    # le président supervise sans écrire
        self.assertEqual(self.up(self.pres, module="inconnu").status_code, 404)
        self.assertEqual(self.up(self.pres, module="membres", ref_id="nexistepas").status_code, 404)
        # un fichier de la trésorerie n'est visible que du président et du trésorier
        fid = next(x["id"] for x in self.users["tresorier"].get("/api/files?module=finances").get_json())
        self.assertEqual(self.users["contributeur"].get(f"/api/files/{fid}").status_code, 404)
        self.assertEqual(self.users["tresorier"].get(f"/api/files/{fid}").status_code, 200)
        self.assertEqual(self.users["contributeur"].get("/api/files?module=finances").get_json(), [])

    def test_suppression_d_un_document_inexistant(self):
        r = self.pres.delete("/api/files/nexistepas")
        self.assertEqual(r.status_code, 404)                                                        # avant : « ok » + audit trompeur
        self.assertNotIn("nexistepas", str(self.pres.get("/api/audit").get_json()))

    def test_justificatif_d_une_demande_de_validation(self):
        self.m.store.add("config", "gouvernance", {"proof_required": False}, "t")
        tre = self.users["tresorier"]
        v = tre.post("/api/validations", json={"kind": "depense", "motif": "Pompe", "data": {"date": "2026-01-10", "type": "Dépense", "categorie": "Matériel", "montant": 250000, "libelle": "x", "mode": "Wave"}})
        self.assertEqual(v.status_code, 201, v.get_json())
        vid = v.get_json()["id"]
        self.assertEqual(self.up(self.pres, module="validations", ref_id=vid).status_code, 403)       # le président ne dépose pas de justificatif
        self.assertEqual(self.up(self.users["contributeur"], module="validations", ref_id=vid).status_code, 403)
        r = self.up(tre, "devis.pdf", module="validations", ref_id=vid)
        self.assertEqual(r.status_code, 201, r.get_json())
        fid = r.get_json()["id"]
        self.assertEqual(self.users["contributeur"].get(f"/api/files/{fid}").status_code, 404)        # invisible hors demande
        self.assertEqual(tre.post(f"/api/validations/{vid}/submit").status_code, 200)
        self.assertEqual(self.pres.get(f"/api/files/{fid}").status_code, 200)                         # le président le consulte
        self.assertEqual(self.up(tre, "autre.pdf", module="validations", ref_id=vid).status_code, 409)  # demande soumise : plus de modification
        self.assertEqual(tre.delete(f"/api/files/{fid}").status_code, 403)
        self.assertEqual(self.pres.delete(f"/api/files/{fid}").status_code, 403)                      # justificatif d'une demande : intouchable


class Logo(unittest.TestCase):
    def setUp(self):
        self.m = load_app()
        self.pres = self.m.app.test_client()
        self.pres.post("/api/login", json={"username": PRES, "password": PW})
        self.pres.post("/api/users", json={"username": "lect1", "password": "Valeur2026Test", "role": "lecteur"})
        self.lec = self.m.app.test_client()
        self.lec.post("/api/login", json={"username": "lect1", "password": "Valeur2026Test"})

    def put(self, data, name="logo.png", client=None):
        return (client or self.pres).put("/api/logo", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")

    def test_formats_acceptes_et_restitues_tels_quels(self):
        for fmt, mime in (("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")):
            data = img(fmt)
            self.assertEqual(self.put(data, "peu-importe.xyz").status_code, 200, fmt)              # le type vient du contenu, pas du nom
            r = self.m.app.test_client().get("/api/logo")                                          # public : visible sur la page de connexion
            self.assertEqual((r.status_code, r.mimetype, r.data), (200, mime, data), fmt)
            self.assertEqual(r.headers["Cache-Control"], "no-cache")

    def test_cache_conditionnel(self):
        self.put(img("PNG"))
        c = self.m.app.test_client()
        r = c.get("/api/logo")
        etag = r.headers["ETag"]
        self.assertEqual(c.get("/api/logo", headers={"If-None-Match": etag}).status_code, 304)
        self.put(img("PNG", (9, 9)))                                                               # nouveau logo : nouvelle version
        self.assertNotEqual(c.get("/api/logo").headers["ETag"], etag)

    def test_formats_dangereux_refuses(self):
        for name, data in (("logo.png", b"<html><script>x</script></html>"), ("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>'),
                           ("logo.gif", b"GIF89a" + b"\x00" * 20), ("logo.png", b"")):
            r = self.put(data, name)
            self.assertEqual(r.status_code, 400, name)
        self.assertEqual(self.put(b"\x89PNG\r\n\x1a\n" + b"x" * (1024 * 1024 + 10)).status_code, 400)  # plus de 1 Mo
        self.assertEqual(self.pres.put("/api/logo", data={}, content_type="multipart/form-data").status_code, 400)

    def test_seul_le_president_change_le_logo(self):
        self.assertEqual(self.put(img("PNG"), client=self.lec).status_code, 403)
        self.assertEqual(self.lec.delete("/api/logo").status_code, 403)
        self.assertEqual(self.m.app.test_client().put("/api/logo").status_code, 401)

    def test_retour_au_logo_par_defaut_et_audit(self):
        self.put(img("PNG"))
        self.assertEqual(self.pres.delete("/api/logo").status_code, 200)
        self.assertIsNone(self.m.store.get("config", "logo"))
        audit = str(self.pres.get("/api/audit").get_json())
        self.assertIn("Logo modifié", audit)
        self.assertIn("Logo rétabli par défaut", audit)

    def test_libelle_du_mandat(self):
        self.assertEqual(self.pres.put("/api/mandat", json={"mandat": "  Bureau 2026-2028  "}).get_json(), {"mandat": "Bureau 2026-2028"})
        self.assertEqual(self.pres.put("/api/mandat", json={"mandat": "   "}).status_code, 400)
        self.assertEqual(len(self.pres.put("/api/mandat", json={"mandat": "x" * 200}).get_json()["mandat"]), 60)
        self.assertEqual(self.lec.put("/api/mandat", json={"mandat": "Pirate"}).status_code, 403)


class PagesStatiques(unittest.TestCase):
    """Dossier d'interface simulé : on vérifie ce que le serveur sert, et surtout ce qu'il ne doit JAMAIS servir."""

    def setUp(self):
        self.m = load_app()
        self.tmp = tempfile.mkdtemp()
        static = os.path.join(self.tmp, "static")
        os.makedirs(static)
        for name, data in (("index.html", b"<!doctype html><title>ADEPHARM</title>"), ("public.html", b"<title>Projets</title>"), ("sw.js", b"self.addEventListener('fetch',()=>{});"),
                           ("manifest.webmanifest", b'{"name":"ADEPHARM"}'), ("logo.jpg", img("JPEG"))):
            open(os.path.join(static, name), "wb").write(data)
        open(os.path.join(self.tmp, "secret.txt"), "w").write("SECRET")
        self.m.BASE, self.m.app.root_path = self.tmp, self.tmp
        self.c = self.m.app.test_client()

    def test_pages_servies(self):
        for url, mime, cc in (("/", "text/html", None), ("/projets", "text/html", None), ("/sw.js", "text/javascript", "no-cache"), ("/manifest.webmanifest", "application/manifest+json", None)):
            r = self.c.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertIn(mime.split("/")[-1], r.mimetype + r.headers.get("Content-Type", ""), url)
            if cc:
                self.assertEqual(r.headers["Cache-Control"], cc, url)
            self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff", url)         # les en-têtes de sécurité couvrent aussi les pages
            self.assertEqual(r.headers["X-Frame-Options"], "DENY", url)
        self.assertEqual(self.c.get("/api/logo").data, img("JPEG"))                          # logo par défaut

    def test_interface_non_construite(self):
        os.remove(os.path.join(self.tmp, "static", "index.html"))
        r = self.c.get("/")
        self.assertEqual(r.status_code, 503)
        self.assertIn("npm run build", r.get_data(as_text=True))

    def test_fichiers_sources_jamais_servis(self):
        for url in ("/app.py", "/reports.py", "/Dockerfile", "/.env", "/requirements.txt", "/README.md", "/secret.txt", "/static/../secret.txt", "/static/%2e%2e/secret.txt",
                    "/..%2fsecret.txt", "/static/..%2fsecret.txt", "/%2e%2e/%2e%2e/etc/passwd", "/static/", "/static/app.py", "/tests/test_securite.py", "/.git/config"):
            r = self.c.get(url)
            self.assertIn(r.status_code, (404, 400), url)
            self.assertNotIn(b"SECRET", r.data, url)
            self.assertNotIn(b"def ", r.data, url)

    def test_sante_du_serveur_verifie_la_base(self):
        r = self.c.get("/health")
        self.assertEqual((r.status_code, r.get_data(as_text=True)), (200, "ok"))
        original = self.m.store.ping
        self.m.app.logger.disabled = True                                                     # l'erreur est voulue : pas de trace dans la sortie

        def casse():
            raise RuntimeError("base injoignable")
        self.m.store.ping = casse
        try:
            self.m.app.testing = False
            self.assertGreaterEqual(self.c.get("/health").status_code, 500)                # la plateforme doit voir que le service est malade
        finally:
            self.m.store.ping = original


if __name__ == "__main__":
    unittest.main()

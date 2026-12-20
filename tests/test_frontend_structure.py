"""Cohérence de l'interface React, vérifiable sans Node : une faute ici casserait la construction sur Render.

- chaque import relatif pointe vers un fichier qui existe ;
- chaque page déclarée dans icons.js est branchée dans App.jsx ;
- chaque page du menu est connue ;
- aucun import de bibliothèque absente de package.json ;
- les pages de commissions et de « mot de passe oublié » sont bien reliées au serveur (routes qui existent dans app.py).
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "frontend", "src")


def sources():
    for d, _, files in os.walk(SRC):
        for f in files:
            if f.endswith((".js", ".jsx")):
                yield os.path.join(d, f)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class InterfaceCoherente(unittest.TestCase):
    def test_imports_relatifs_existent(self):
        manquants = []
        for path in sources():
            for imp in re.findall(r"""(?:from|import)\s+['"](\.{1,2}/[^'"]+)['"]""", read(path)):
                base = os.path.normpath(os.path.join(os.path.dirname(path), imp))
                ok = any(os.path.isfile(base + ext) for ext in ("", ".js", ".jsx", ".json", ".css")) or os.path.isfile(os.path.join(base, "index.jsx")) or os.path.isfile(os.path.join(base, "index.js"))
                if not ok:
                    manquants.append(f"{os.path.relpath(path, SRC)} -> {imp}")
        self.assertEqual(manquants, [])

    def test_bibliotheques_importees_sont_declarees(self):
        pkg = json.loads(read(os.path.join(ROOT, "frontend", "package.json")))
        declarees = set(pkg.get("dependencies", {})) | set(pkg.get("devDependencies", {}))
        inconnues = set()
        for path in sources():
            for imp in re.findall(r"""from\s+['"]([^./'"][^'"]*)['"]""", read(path)):
                nom = "/".join(imp.split("/")[:2]) if imp.startswith("@") else imp.split("/")[0]
                if nom not in declarees:
                    inconnues.add(nom)
        self.assertEqual(inconnues, set())

    def test_chaque_page_du_menu_est_branchee(self):
        icons, app = read(os.path.join(SRC, "components", "icons.js")), read(os.path.join(SRC, "App.jsx"))
        pages = {p for p in re.findall(r"^  (\w+): \{ icon:", icons, re.M) if not p.startswith("_")}
        self.assertGreater(len(pages), 15)
        sans_route = {p for p in pages if f"tab === '{p}'" not in app and f"'{p}'" not in app}
        self.assertEqual(sans_route, set(), "page déclarée dans icons.js mais absente de App.jsx")
        layout = read(os.path.join(SRC, "components", "Layout.jsx"))
        for ligne in re.findall(r"const (?:MAIN|ADMIN|GOV|TOOLS)\w* = \[([^\]]*)\]", layout):
            for k in re.findall(r"'(\w+)'", ligne):
                self.assertIn(k, pages, f"entrée de menu inconnue : {k}")

    def test_appels_api_des_nouvelles_pages_existent_cote_serveur(self):
        app = read(os.path.join(ROOT, "app.py"))
        routes = {re.sub(r"<[^>]+>", "{}", u) for u in re.findall(r'@app\.(?:get|post|put|delete)\("([^"]+)"', app)}
        manque = []
        for page in ("pages/Commissions.jsx", "pages/CommissionDetail.jsx", "components/CommissionForm.jsx", "pages/Login.jsx", "pages/Users.jsx"):
            code = read(os.path.join(SRC, page))
            for m in re.findall(r"""api\(\s*'[A-Z]+'\s*,\s*[`'](/api/[^`'?]+)[`']""", code) + re.findall(r"""download\(\s*[`'](/api/[^`'?]+)[`']""", code):
                url = re.sub(r"\$\{[^}]+\}", "{}", m)
                if url not in routes and not (url.endswith("/") and any(r.startswith(url) for r in routes)):  # « /api/users/ » + nom : début d'adresse
                    manque.append(f"{page}: {m}")
        code = read(os.path.join(SRC, "lib", "api.js"))
        for m in re.findall(r"""fetch\(\s*[`'](/api/[^`'?$]+)""", code):  # envois de fichiers (import des membres, pièces jointes…)
            if m not in routes and not (m.endswith("/") and any(r.startswith(m) for r in routes)):
                manque.append(f"lib/api.js: {m}")
        self.assertEqual(manque, [])

    def test_commissions_visibles_dans_le_menu_et_les_notifications(self):
        layout = read(os.path.join(SRC, "components", "Layout.jsx"))
        self.assertIn("'com'", layout)
        self.assertIn("ref_type === 'commission'", layout)


if __name__ == "__main__":
    unittest.main()

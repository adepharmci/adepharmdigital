"""Hygiène du dépôt : ce qui ne casse pas les tests mais casserait le déploiement ou la sécurité."""
import glob
import os
import py_compile
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "frontend", "src")


def lire(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


class Deploiement(unittest.TestCase):
    def test_tout_module_python_de_la_racine_est_copie_dans_l_image(self):
        copie = " ".join(l for l in lire("Dockerfile").splitlines() if l.startswith("COPY") and "--from" not in l)
        for f in glob.glob(os.path.join(ROOT, "*.py")):
            self.assertIn(os.path.basename(f), copie, f"{os.path.basename(f)} n'est pas copié par le Dockerfile : le serveur planterait au démarrage en production")

    def test_toute_variable_d_environnement_est_documentee(self):
        doc = lire("README.md") + lire(".env.example")
        lues = set(re.findall(r'os\.environ(?:\.get\(|\[)"([A-Z][A-Z0-9_]+)"', lire("app.py") + lire("reports.py")))
        self.assertGreater(len(lues), 10)
        self.assertEqual([v for v in sorted(lues) if v not in doc], [], "variables lues par le code mais décrites ni dans le README ni dans .env.example")

    def test_dependances_python_bornees(self):
        for l in lire("requirements.txt").splitlines():
            if l.strip() and not l.startswith("#"):
                self.assertIn("<", l, f"« {l} » n'a pas de borne haute : une mise à jour majeure surprise casserait le déploiement")

    def test_les_dossiers_et_fichiers_sensibles_sont_ignores(self):
        git = lire(".gitignore") + "\n" + lire("frontend", ".gitignore")  # la racine et le dossier de l'interface ont chacun leur fichier
        for motif in (".env", "*.db", "node_modules", "__pycache__", "dist"):
            self.assertIn(motif, git, f"{motif} absent des .gitignore")
        for motif in (".env", "*.db", "node_modules"):
            self.assertIn(motif, lire(".dockerignore"), f"{motif} absent de .dockerignore")

    def test_le_conteneur_ne_tourne_pas_en_administrateur(self):
        self.assertRegex(lire("Dockerfile"), r"(?m)^USER\s+(?!root)\S+")


class Proprete(unittest.TestCase):
    def test_tout_le_code_python_se_compile(self):
        for f in glob.glob(os.path.join(ROOT, "*.py")) + glob.glob(os.path.join(ROOT, "tests", "*.py")):
            py_compile.compile(f, doraise=True)

    def test_aucun_reste_de_debogage(self):
        for f in ("app.py", "reports.py"):
            self.assertNotRegex(lire(f), r"(?m)^\s*(print\(|breakpoint\(|import pdb|pdb\.set_trace)", f)
        for f in glob.glob(os.path.join(SRC, "**", "*.js*"), recursive=True):
            txt = open(f, encoding="utf-8").read()
            self.assertNotRegex(txt, r"console\.log\(|\bdebugger\b", os.path.relpath(f, ROOT))

    def test_aucun_secret_dans_le_depot(self):
        motifs = {"clé privée": r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "clé AWS": r"AKIA[0-9A-Z]{16}", "jeton GitHub": r"gh[pousr]_[A-Za-z0-9]{36,}",
                  "clé d'API": r"\bsk-[A-Za-z0-9]{20,}", "identifiants dans une URL": r"postgres(?:ql)?://(?!user:password@|postgres:|utilisateur:)[^:\s/@]+:[^@\s]+@(?!localhost|127\.0\.0\.1)"}
        for racine, dossiers, fichiers in os.walk(ROOT):
            dossiers[:] = [d for d in dossiers if d not in ("node_modules", ".git", "__pycache__", "dist", "tests")]
            for nom in fichiers:
                if nom.endswith((".png", ".jpg", ".jpeg", ".webp", ".ico", ".db", ".zip")):
                    continue
                chemin = os.path.join(racine, nom)
                try:
                    txt = open(chemin, encoding="utf-8").read()
                except UnicodeDecodeError:
                    continue
                for label, motif in motifs.items():
                    self.assertIsNone(re.search(motif, txt), f"{label} dans {os.path.relpath(chemin, ROOT)}")

    def test_l_exemple_de_configuration_ne_contient_aucun_vrai_secret(self):
        for l in lire(".env.example").splitlines():
            if l.strip().startswith(("SECRET_KEY=", "VAULT_KEY=", "ADMIN_PASSWORD=")):
                valeur = l.split("=", 1)[1].split("#")[0].strip()
                self.assertIsNone(re.fullmatch(r"[A-Za-z0-9+/=_]{24,}", valeur), f"valeur qui ressemble à un vrai secret : {l}")


class Interface(unittest.TestCase):
    """Sans pouvoir compiler l'interface, on vérifie au moins que ses importations se résolvent (fichier présent, nom bien exporté)."""
    EXT = ("", ".jsx", ".js", ".json", ".css", "/index.jsx", "/index.js")

    def fichiers(self):
        return glob.glob(os.path.join(SRC, "**", "*.js*"), recursive=True)

    def resoudre(self, depuis, cible):
        base = os.path.normpath(os.path.join(os.path.dirname(depuis), cible))
        for e in self.EXT:
            if os.path.isfile(base + e):
                return base + e
        return None

    def test_toutes_les_importations_locales_existent(self):
        manquants = []
        for f in self.fichiers():
            txt = open(f, encoding="utf-8").read()
            for cible in re.findall(r"""(?:from|import)\s+['"](\.{1,2}/[^'"]+)['"]""", txt):
                if not self.resoudre(f, cible):
                    manquants.append(f"{os.path.relpath(f, SRC)} -> {cible}")
        self.assertEqual(manquants, [])

    def test_les_noms_importes_sont_bien_exportes(self):
        faux = []
        for f in self.fichiers():
            txt = open(f, encoding="utf-8").read()
            for noms, cible in re.findall(r"""import\s+([^;'"]+?)\s+from\s+['"](\.{1,2}/[^'"]+)['"]""", txt):
                cible_f = self.resoudre(f, cible)
                if not cible_f or not cible_f.endswith((".js", ".jsx")):
                    continue
                src = open(cible_f, encoding="utf-8").read()
                if re.search(r"export\s+\*\s+from", src):
                    continue
                exportes = set(re.findall(r"export\s+(?:async\s+)?(?:const|let|var|function\*?|class)\s+(\w+)", src))
                for bloc in re.findall(r"export\s*\{([^}]*)\}", src):
                    exportes |= {x.split(" as ")[-1].strip() for x in bloc.split(",") if x.strip()}
                m = re.match(r"\s*(\w+)?\s*,?\s*(?:\{([^}]*)\})?\s*$", noms.strip())
                if not m:
                    continue
                if m.group(1) and "export default" not in src:
                    faux.append(f"{os.path.relpath(f, SRC)} : « {m.group(1)} » importé par défaut depuis {cible}, qui n'a pas d'export par défaut")
                for n in (m.group(2) or "").split(","):
                    n = n.strip().split(" as ")[0].strip()
                    if n and n not in exportes:
                        faux.append(f"{os.path.relpath(f, SRC)} : « {n} » n'est pas exporté par {cible}")
        self.assertEqual(faux, [])

    def test_chaque_onglet_du_menu_a_une_page_et_une_icone(self):
        icons, app = lire("frontend", "src", "components", "icons.js"), lire("frontend", "src", "App.jsx")
        menu = lire("frontend", "src", "components", "Layout.jsx")
        onglets = re.findall(r"'(\w+)'", re.search(r"MAIN\s*=\s*\[([^\]]*)\]", menu).group(1))
        self.assertGreater(len(onglets), 8)
        for o in onglets:
            self.assertRegex(icons, rf"\b{o}\s*:\s*\{{\s*icon:", f"onglet « {o} » sans icône/libellé dans icons.js")
            self.assertTrue(f"'{o}'" in app or o in re.findall(r"\b(?:DEF|PAGES)\b", app) or re.search(rf"tab\s*===\s*'{o}'", app) or o in lire("frontend", "src", "lib", "config.js"),
                            f"onglet « {o} » sans page dans App.jsx")

    def test_les_icones_utilisees_sont_importees(self):
        """Une icône utilisée sans import fait planter la page au chargement (« X is not defined »)."""
        for f in self.fichiers():
            txt = open(f, encoding="utf-8").read()
            importes = set()
            for bloc in re.findall(r"import\s*\{([^}]*)\}\s*from\s*'lucide-react'", txt):
                importes |= {x.split(" as ")[-1].strip() for x in bloc.split(",") if x.strip()}
            code = re.sub(r"(?m)^import[^;]*?from\s+'[^']+';?\s*$", "", txt)  # on ne regarde que l'usage, pas les lignes d'import
            employes = set(re.findall(r"<([A-Z]\w+)[\s/>]", code)) | set(re.findall(r"icon\s*[:=]\s*\{?\s*([A-Z]\w+)", code)) | set(re.findall(r"\{\s*([A-Z]\w+)\s*\}", code))
            definis = set(importes) | set(re.findall(r"import\s+(\w+)\s+from", txt)) | set(re.findall(r"(?:function|const|class)\s+([A-Z]\w+)", txt))
            for bloc in re.findall(r"import\s*\{([^}]*)\}\s*from", txt):
                definis |= {x.split(" as ")[-1].strip() for x in bloc.split(",") if x.strip()}
            inconnus = {n for n in employes if n in KNOWN_ICON_NAMES and n not in definis}  # un composant du même nom (ex. la page Users) n'est pas une icône manquante
            self.assertEqual(inconnus, set(), f"{os.path.relpath(f, SRC)} utilise des icônes sans les importer")


KNOWN_ICON_NAMES = {"Wallet", "Bell", "BellOff", "Clock", "Coins", "Copy", "Download", "History", "MessageCircle", "Search", "ShieldCheck", "ShieldOff", "Users", "FileText", "FileSpreadsheet",
                    "Handshake", "Landmark", "Scale", "Smartphone", "Banknote", "Trash2", "Plus", "Receipt", "Pencil", "KeyRound", "UserCog", "UserPlus", "Printer", "Ban", "Eye", "FolderOpen"}


if __name__ == "__main__":
    unittest.main()

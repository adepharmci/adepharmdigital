"""Rapports Excel et PDF : contenu (soldes, totaux, exclusions), fichiers réellement produits, sécurité, droits, déploiement."""
import io
import os
import subprocess
import sys
import time
import unittest
from datetime import date

from test_2fa import load_app

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import reports as R  # noqa: E402

PRES, PW = "pres", "MotDePasse2026ok"
META = {"generated_txt": "01/01/2027 à 10:00 UTC", "mandate": "Mandat 2025-2027", "contact": "+225 01 02", "president": "Awa Kone", "treasurer": "Ali Traoré"}


def e(d, t, montant, cat="Divers", libelle="x", mode="Espèces", ref="", projet=""):
    return {"date": d, "type": t, "categorie": cat, "montant": montant, "libelle": libelle, "mode": mode, "reference": ref, "projet": projet}


def pdf_text(data):
    try:
        from pypdf import PdfReader
        return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)
    except ImportError:
        try:
            return subprocess.run(["pdftotext", "-layout", "-", "-"], input=data, capture_output=True, check=True).stdout.decode()
        except (FileNotFoundError, subprocess.CalledProcessError):
            raise unittest.SkipTest("ni pypdf ni pdftotext pour relire le PDF")


def pdf_pages(data):
    try:
        from pypdf import PdfReader
        return len(PdfReader(io.BytesIO(data)).pages)
    except ImportError:
        return pdf_text(data).count("\f") + 1


def sheet(data, name):
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(data))[name]


def table(doc, title):
    return next(b for b in doc["blocks"] if b["type"] == "table" and b["title"] == title)


def kpi(doc, label):
    return next(i["value"] for b in doc["blocks"] if b["type"] == "kpis" for i in b["items"] if i["label"] == label)


class Tresorerie(unittest.TestCase):
    ENTRIES = [e("2025-12-31", "Recette", 200000, "Cotisations"), e("2025-06-01", "Dépense", 50000, "Matériel"),   # avant la période : solde d'ouverture 150 000
               e("2026-01-01", "Recette", 100000, "Cotisations", "Début de période", ref="OM-1"),               # borne incluse
               e("2026-01-15", "Dépense", 30000, "Matériel", "Tuyaux", projet="p1"),
               e("2026-01-15", "Dépense", 5000, "", "Sans catégorie"),
               e("2026-12-31", "Recette", 20000, "Dons", "Fin de période"),                                      # borne incluse
               e("2027-01-01", "Recette", 999999, "Dons", "Après la période"),                                   # hors période
               e("", "Dépense", 777, "Matériel", "Sans date"), e("pas-une-date", "Recette", 888, "Dons", "Date invalide"),
               {"date": "2026-02-01", "type": "Autre", "montant": 5, "categorie": "Z"}]                          # type inconnu
    PROJ = [("p1", {"nom": "Forage", "budget": 400000, "statut": "En cours"})]

    def doc(self):
        return R.tresorerie(self.ENTRIES, self.PROJ, date(2026, 1, 1), date(2026, 12, 31), META)

    def test_soldes_et_totaux(self):
        d = self.doc()
        self.assertEqual(kpi(d, "Solde d'ouverture"), 150000)
        self.assertEqual((kpi(d, "Recettes"), kpi(d, "Dépenses")), (120000, 35000))
        self.assertEqual(kpi(d, "Résultat de la période"), 85000)
        self.assertEqual(kpi(d, "Solde de clôture"), 235000)

    def test_journal_ordre_solde_cumule_et_bornes(self):
        rows = table(self.doc(), "Journal des opérations")["rows"]
        self.assertEqual([r["libelle"] for r in rows], ["Solde d'ouverture", "Début de période", "Tuyaux", "Sans catégorie", "Fin de période"])
        self.assertEqual([r["solde"] for r in rows], [150000, 250000, 220000, 215000, 235000])
        self.assertEqual(rows[-1]["solde"], kpi(self.doc(), "Solde de clôture"))   # le dernier solde cumulé = le solde de clôture
        self.assertEqual(rows[2]["projet"], "Forage")

    def test_pied_de_journal_egale_les_indicateurs(self):
        f = table(self.doc(), "Journal des opérations")["footer"]
        self.assertEqual((f["recette"], f["depense"], f["solde"]), (120000, 35000, 235000))

    def test_ecritures_non_placables_signalees_et_exclues(self):
        notes = " ".join(b["text"] for b in self.doc()["blocks"] if b["type"] == "note")
        self.assertIn("2 écriture(s) sans date valide", notes)
        self.assertIn("1 écriture(s) dont le type", notes)
        texte = " ".join(str(r) for r in table(self.doc(), "Journal des opérations")["rows"])
        for absent in ("Sans date", "Date invalide", "Après la période"):
            self.assertNotIn(absent, texte)

    def test_syntheses(self):
        d = self.doc()
        dep = {r["k"]: r for r in table(d, "Dépenses par catégorie")["rows"]}
        self.assertEqual((dep["Matériel"]["montant"], dep["Non classé"]["montant"]), (30000, 5000))
        self.assertEqual(sum(r["montant"] for r in dep.values()), 35000)
        self.assertEqual(table(d, "Dépenses par catégorie")["footer"]["pct"], 100)
        proj = {r["k"]: r["montant"] for r in table(d, "Dépenses par projet")["rows"]}
        self.assertEqual(proj, {"Forage": 30000, "Hors projet": 5000})
        modes = table(d, "Par mode de paiement")["footer"]
        self.assertEqual((modes["r"], modes["d"]), (120000, 35000))

    def test_projet_supprime_et_periode_vide(self):
        d = R.tresorerie([e("2026-02-01", "Dépense", 10, projet="disparu")], [], date(2026, 1, 1), date(2026, 12, 31), META)
        self.assertEqual(table(d, "Dépenses par projet")["rows"][0]["k"], "(projet supprimé)")
        vide = R.tresorerie([], [], date(2026, 1, 1), date(2026, 1, 31), META)
        self.assertEqual((kpi(vide, "Solde d'ouverture"), kpi(vide, "Solde de clôture")), (0, 0))
        self.assertEqual(len(table(vide, "Journal des opérations")["rows"]), 1)  # seulement le solde d'ouverture

    def test_decimaux_et_montants_invalides(self):
        d = R.tresorerie([e("2026-02-01", "Recette", 100.5), e("2026-02-02", "Recette", None), e("2026-02-03", "Recette", "abc")], [], date(2026, 1, 1), date(2026, 12, 31), META)
        self.assertEqual(kpi(d, "Recettes"), 100.5)


class Annuel(unittest.TestCase):
    ENTRIES = [e("2025-11-10", "Recette", 100000, "Dons"), e("2025-12-01", "Dépense", 40000, "Forage", projet="p1"),
               e("2026-01-20", "Recette", 60000, "Cotisations"), e("2026-01-25", "Dépense", 10000, "Forage", projet="p1"),
               e("2026-03-05", "Dépense", 20000, "Forage", projet="p1"), e("2026-03-06", "Dépense", 7000, "Transport"),
               e("2026-12-31", "Recette", 5000, "Dons")]
    PROJ = [("p1", {"nom": "Forage", "budget": 100000, "statut": "En cours"}), ("p2", {"nom": "Salle", "budget": 0, "statut": "À planifier"})]
    COT = {"membres": 10, "a_jour": 6, "partiel": 1, "impaye": 3, "attendu": 50000, "encaisse": 32000, "reste": 18000, "taux": 64}

    def doc(self, cot=COT):
        return R.annuel(self.ENTRIES, self.PROJ, 2026, cot, [{"partner_id": "a", "amount": 500}, {"partner_id": "a", "amount": 250}, {"partner_id": "zz", "amount": 100}],
                        {"a": "Alpha"}, META)

    def test_indicateurs(self):
        d = self.doc()
        self.assertEqual(kpi(d, "Solde au 1er janvier"), 60000)          # 100 000 − 40 000
        self.assertEqual((kpi(d, "Recettes de l'exercice"), kpi(d, "Dépenses de l'exercice")), (65000, 37000))
        self.assertEqual(kpi(d, "Résultat de l'exercice"), 28000)
        self.assertEqual(kpi(d, "Solde au 31 décembre"), 88000)

    def test_evolution_mensuelle(self):
        t = table(self.doc(), "Évolution mensuelle")
        self.assertEqual(len(t["rows"]), 12)
        self.assertEqual(sum(r["r"] for r in t["rows"]), 65000)
        self.assertEqual(sum(r["d"] for r in t["rows"]), 37000)
        self.assertEqual(t["rows"][0]["solde"], 110000)                  # janvier : 60 000 + 60 000 − 10 000
        self.assertEqual(t["rows"][2]["solde"], 83000)                   # mars : − 27 000
        self.assertEqual(t["rows"][-1]["solde"], 88000)                  # décembre = solde au 31 décembre
        self.assertEqual(t["rows"][3]["solde"], 83000)                   # un mois sans opération reporte le solde

    def test_projets_annee_et_cumul(self):
        rows = {r["nom"]: r for r in table(self.doc(), "Suivi budgétaire des projets")["rows"]}
        f = rows["Forage"]
        self.assertEqual((f["annee"], f["cumul"], f["reste"], f["pct"]), (30000, 70000, 30000, 70))   # la dépense de 2025 compte dans le cumul, pas dans l'année
        self.assertIsNone(rows["Salle"]["budget"])                       # budget 0 = non défini : case vide
        self.assertIsNone(rows["Salle"]["pct"])
        self.assertEqual(rows["Dépenses hors projet"]["annee"], 7000)

    def test_cotisations_seulement_si_pertinentes(self):
        self.assertIn("Cotisations 2026", [b.get("title") for b in self.doc()["blocks"]])
        self.assertNotIn("Cotisations 2026", [b.get("title") for b in self.doc(None)["blocks"]])
        self.assertNotIn("Cotisations 2026", [b.get("title") for b in self.doc({"membres": 0})["blocks"]])

    def test_contributions_regroupees(self):
        t = table(self.doc(), "Contributions des partenaires")
        self.assertEqual([(r["nom"], r["nb"], r["montant"]) for r in t["rows"]], [("Alpha", 2, 750), ("(partenaire supprimé)", 1, 100)])
        self.assertEqual(t["footer"]["montant"], 850)


class Partenaire(unittest.TestCase):
    def doc(self):
        sols = [{"sent_date": "2026-01-05", "motif": "Forage", "status": "acceptee", "amount_requested": 600000, "amount_promised": 500000, "collected": 200000},
                {"sent_date": "2026-02-05", "motif": "Livres", "status": "refusee", "amount_requested": 100000, "amount_promised": 0, "collected": 0},
                {"sent_date": "2026-03-05", "motif": "Salle", "status": "en_attente", "amount_requested": 50000, "amount_promised": 0, "collected": 10000}]
        ctbs = [{"status": "valide", "number": "C1", "received_date": "2026-03-09", "motif": "a", "mode": "Wave", "amount": 200000},
                {"status": "valide", "number": "C2", "received_date": "2026-03-10", "motif": "b", "mode": "Wave", "amount": 10000},
                {"status": "annule", "number": "C3", "received_date": "2026-03-11", "motif": "c", "mode": "Wave", "amount": 999}]
        return R.partenaire({"nom": "Alpha", "type": "Entreprise"}, sols, ctbs, {"acceptee": "Acceptée", "refusee": "Refusée", "en_attente": "En attente"}, META)

    def test_totaux(self):
        d = self.doc()
        self.assertEqual(kpi(d, "Total sollicité"), 750000)
        self.assertEqual(kpi(d, "Total promis"), 500000)                 # la demande refusée n'est pas comptée
        self.assertEqual(kpi(d, "Total encaissé"), 210000)               # la contribution annulée n'est pas comptée
        self.assertEqual(kpi(d, "Reste à encaisser"), 340000)            # (500 000 − 200 000) + (50 000 − 10 000), refusée exclue

    def test_listes_et_note(self):
        d = self.doc()
        self.assertEqual([r["num"] for r in table(d, "Contributions encaissées")["rows"]], ["C1", "C2"])
        self.assertEqual({r["motif"]: r["reste"] for r in table(d, "Sollicitations")["rows"]}, {"Forage": 300000, "Livres": 0, "Salle": 40000})
        self.assertIn("1 contribution(s) annulée(s)", " ".join(b["text"] for b in d["blocks"] if b["type"] == "note"))
        self.assertEqual({r["motif"]: r["statut"] for r in table(d, "Sollicitations")["rows"]}["Livres"], "Refusée")


class Fichiers(unittest.TestCase):
    """Les fichiers réellement produits : Excel relu avec openpyxl, PDF relu en texte."""
    PIEGES = ["=SUM(1+1)", "+cmd|calc", "-1+1", "@cmd", "<b>gras</b> & <i>x</i>", '<img src="file:///etc/passwd"/>', "<font color=red>rouge</font>", "Ligne\nsur deux"]

    def doc(self):
        ent = [e("2026-02-0%d" % (i + 1), "Dépense", 1000 + i, "Cat " + t, t, "Espèces", ref=t) for i, t in enumerate(self.PIEGES)]
        return R.tresorerie(ent, [], date(2026, 1, 1), date(2026, 12, 31), META)

    def test_excel_aucune_formule_et_textes_piegeux_intacts(self):
        from openpyxl import load_workbook
        data = R.to_xlsx(self.doc())
        self.assertEqual(data[:2], b"PK")
        wb = load_workbook(io.BytesIO(data))
        self.assertEqual([c.coordinate for sh in wb for row in sh.iter_rows() for c in row if c.data_type == "f"], [])   # aucune formule
        j = wb["Journal des opérations"]
        textes = {c.value for row in j.iter_rows() for c in row if isinstance(c.value, str)}
        for p in self.PIEGES:
            self.assertIn(p, textes, p)

    def test_excel_types_et_noms_de_feuilles(self):
        from datetime import datetime
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(R.to_xlsx(Tresorerie().doc())))
        self.assertEqual(len(set(n.lower() for n in wb.sheetnames)), len(wb.sheetnames))
        self.assertTrue(all(len(n) <= 31 and not set("[]:*?/\\") & set(n) for n in wb.sheetnames))
        j = wb["Journal des opérations"]
        self.assertIsInstance(j["A5"].value, datetime)                   # vraie date, triable
        self.assertEqual(j["G5"].value, 100000)                          # vrai nombre, additionnable
        self.assertEqual(j["I9"].value, 235000)                          # solde de clôture
        self.assertEqual(j.freeze_panes, "A4")
        self.assertEqual(j["B9"].value, "Total de la période")

    def test_pdf_valide_et_contenu(self):
        data = R.to_pdf(Tresorerie().doc())
        self.assertEqual(data[:5], b"%PDF-")
        txt = pdf_text(data).replace("\u00a0", " ")
        for attendu in ("État de trésorerie", "Du 01/01/2026 au 31/12/2026", "235 000", "Solde d'ouverture", "Début de période", "OM-1", "Forage", "Awa Kone", "Ali Traoré", "Page 1 /"):
            self.assertIn(attendu, txt, attendu)

    def test_pdf_ne_cuit_aucune_balise_et_ne_charge_aucun_fichier(self):
        data = R.to_pdf(self.doc())
        txt = pdf_text(data)
        self.assertIn("<b>gras</b>", txt)                                # le texte saisi est affiché tel quel
        self.assertIn("<font color=red>rouge</font>", txt)
        self.assertIn("=SUM(1+1)", txt)
        self.assertNotIn("root:", txt)                                   # <img src="file:///etc/passwd"> n'a rien lu

    def test_pdf_caracteres_hors_police_ne_plantent_pas(self):
        d = R.tresorerie([e("2026-02-01", "Dépense", 1, "Cat", "Flèche → emoji 😀 chinois 你好 œuvre « guillemets » — tiret ’ apostrophe €")], [], date(2026, 1, 1), date(2026, 12, 31), META)
        txt = pdf_text(R.to_pdf(d))
        for ok in ("œuvre", "guillemets", "€", "apostrophe"):
            self.assertIn(ok, txt, ok)
        self.assertNotIn("\u25a0", txt)                                  # pas de carré noir

    def test_texte_tres_long_et_nombreuses_lignes(self):
        ent = [e("2026-02-01", "Dépense", 1, "C", "Mot " * 400, ref="R" * 60)]
        self.assertGreater(len(R.to_pdf(R.tresorerie(ent, [], date(2026, 1, 1), date(2026, 12, 31), META))), 1000)
        gros = [e("2026-%02d-%02d" % (1 + i % 12, 1 + i % 28), "Dépense" if i % 2 else "Recette", 100 + i, "Cat %d" % (i % 15), "Opération numéro %d" % i, ref="REF-%d" % i) for i in range(3000)]
        t0 = time.time()
        d = R.tresorerie(gros, [], date(2026, 1, 1), date(2026, 12, 31), META)
        data = R.to_pdf(d)
        x = R.to_xlsx(d)
        self.assertLess(time.time() - t0, 25)
        self.assertGreater(pdf_pages(data), 50)
        self.assertEqual(sheet(x, "Journal des opérations").max_row, 3 + 1 + 3000 + 1)   # titre, en-tête, ouverture, 3000 lignes, total
        txt = pdf_text(data)
        self.assertEqual(txt.count("Journal des opérations"), 1)
        self.assertIn("Page 1 /", txt)

    def test_partenaire_sans_coordonnees_ne_plante_pas(self):
        d = R.partenaire({"nom": "Seulement un nom"}, [], [], {}, META)       # avant : un tableau sans ligne faisait planter le PDF
        self.assertNotIn("facts", [b["type"] for b in d["blocks"]])
        self.assertIn("Seulement un nom", pdf_text(R.to_pdf(d)))

    def test_texte_demesure_coupe_dans_le_pdf_mais_entier_dans_excel(self):
        long = "Mot " * 400                                                  # 1 600 caractères dans une cellule
        d = R.tresorerie([e("2026-02-01", "Dépense", 1, "C", long)], [], date(2026, 1, 1), date(2026, 12, 31), META)
        self.assertIn("…", pdf_text(R.to_pdf(d)))
        self.assertEqual(sheet(R.to_xlsx(d), "Journal des opérations")["B5"].value, long)

    def test_filet_de_securite_si_une_cellule_depasse_une_page(self):
        d = R.tresorerie([e("2026-02-01", "Dépense", 1, "C", "Mot " * 400)], [], date(2026, 1, 1), date(2026, 12, 31), META)
        self.assertEqual(R.to_pdf(d, clip=100000)[:5], b"%PDF-")                # même sans coupe préalable, le rapport sort quand même

    def test_documents_vides_valides(self):
        for d in (R.tresorerie([], [], date(2026, 1, 1), date(2026, 1, 2), META), R.annuel([], [], 2026, None, [], {}, META), R.partenaire({"nom": "Z"}, [], [], {}, META)):
            self.assertEqual(R.to_pdf(d)[:5], b"%PDF-")
            self.assertEqual(R.to_xlsx(d)[:2], b"PK")

    def test_slug(self):
        self.assertEqual(R.slug("Société Générale d'Électricité!"), "societe-generale-d-electricite")
        self.assertEqual(R.slug('"; rm -rf /'), "rm-rf")
        self.assertEqual(R.slug(""), "rapport")
        self.assertLessEqual(len(R.slug("x" * 500)), 40)


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load_app()
        cls.pres = cls.m.app.test_client()
        assert cls.pres.post("/api/login", json={"username": PRES, "password": PW}).status_code == 200
        for name, pw, role in (("caisse", "Fonds2026Secure", "tresorier"), ("simple", "Passif2026Secure", "lecteur")):
            assert cls.pres.post("/api/users", json={"username": name, "password": pw, "role": role}).status_code == 201
        cls.tre, cls.lec, cls.anon = cls.m.app.test_client(), cls.m.app.test_client(), cls.m.app.test_client()
        cls.tre.post("/api/login", json={"username": "caisse", "password": "Fonds2026Secure"})
        cls.lec.post("/api/login", json={"username": "simple", "password": "Passif2026Secure"})
        cls.pid = cls.pres.post("/api/c/partenaires", json={"nom": 'Alpha "SARL"; rm -rf /', "type": "Entreprise", "statut": "Actif"}).get_json()["id"]
        for d, t, mt, cat, ref in (("2026-01-10", "Recette", 150000, "Cotisations", "OM-1"), ("2026-02-10", "Dépense", 40000, "Matériel", "OM-2"), ("2026-03-10", "Recette", 5000, "Dons", "")):
            r = cls.tre.post("/api/c/finances", json={"date": d, "type": t, "categorie": cat, "montant": mt, "libelle": cat, "mode": "Wave", "reference": ref, "projet": ""})
            assert r.status_code == 201, r.get_json()

    def get(self, path, client=None):
        return (client or self.tre).get(path)

    PERIOD = "from=2026-01-01&to=2026-12-31"

    def test_les_trois_rapports_dans_les_deux_formats(self):
        for path in (f"/api/reports/tresorerie?{self.PERIOD}", "/api/reports/annuel?annee=2026", f"/api/reports/partenaire/{self.pid}"):
            for fmt, mime, sig in (("pdf", "application/pdf", b"%PDF-"), ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", b"PK")):
                for client in (self.tre, self.pres):
                    r = self.get(f"{path}{'&' if '?' in path else '?'}format={fmt}", client)
                    self.assertEqual(r.status_code, 200, (path, fmt, r.data[:200]))
                    self.assertEqual(r.mimetype, mime)
                    self.assertTrue(r.data.startswith(sig))
                    self.assertTrue(r.headers["Content-Disposition"].startswith("attachment; filename=\"adepharm-"))
                    self.assertEqual(r.headers["Cache-Control"], "no-store")

    def test_contenu_coherent_avec_les_donnees(self):
        r = self.get(f"/api/reports/tresorerie?{self.PERIOD}&format=xlsx")
        j = sheet(r.data, "Journal des opérations")
        self.assertEqual([c.value for c in j[8]][6:], [155000, 40000, 115000])     # total : recettes, dépenses, solde (ligne 8 = pied de tableau)
        txt = pdf_text(self.get("/api/reports/annuel?annee=2026").data).replace("\u00a0", " ")
        self.assertIn("115 000", txt)                                              # solde au 31 décembre
        self.assertNotIn("Cotisations 2026", txt)                                  # aucun membre : pas de bloc cotisations vide

    def test_nom_de_fichier_assaini(self):
        r = self.get(f"/api/reports/partenaire/{self.pid}")
        self.assertEqual(r.headers["Content-Disposition"], 'attachment; filename="adepharm-partenaire-alpha-sarl-rm-rf.pdf"')

    def test_droits(self):
        for path in (f"/api/reports/tresorerie?{self.PERIOD}", "/api/reports/annuel?annee=2026", f"/api/reports/partenaire/{self.pid}"):
            self.assertEqual(self.get(path, self.lec).status_code, 403, path)
            self.assertEqual(self.get(path, self.anon).status_code, 401, path)

    def test_parametres_invalides(self):
        for path, code in ((f"/api/reports/tresorerie?{self.PERIOD}&format=docx", 400), ("/api/reports/tresorerie?from=2026-01-01", 400), ("/api/reports/tresorerie?from=hier&to=demain", 400),
                           ("/api/reports/tresorerie?from=2026-06-01&to=2026-01-01", 400), ("/api/reports/tresorerie?from=2000-01-01&to=2026-12-31", 400),
                           ("/api/reports/annuel", 400), ("/api/reports/annuel?annee=abc", 400), ("/api/reports/annuel?annee=1850", 400), ("/api/reports/annuel?annee=2026%27--", 400),
                           ("/api/reports/partenaire/inconnu", 404)):
            self.assertEqual(self.get(path).status_code, code, path)

    def test_export_journalise(self):
        self.get(f"/api/reports/tresorerie?{self.PERIOD}&format=xlsx")
        audit = str(self.pres.get("/api/audit").get_json())
        self.assertIn("Rapport exporté", audit)
        self.assertIn("2026-01-01 au 2026-12-31", audit)

    def test_aucun_effet_sur_les_donnees(self):
        avant = self.pres.get("/api/data").get_json()["finances"]
        self.get(f"/api/reports/tresorerie?{self.PERIOD}")
        self.assertEqual(self.pres.get("/api/data").get_json()["finances"], avant)


class Deploiement(unittest.TestCase):
    """L'oubli d'un fichier ou d'une dépendance ne se verrait qu'en production : on le vérifie ici."""

    def test_dockerfile_copie_reports_py(self):
        self.assertRegex(open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read(), r"COPY app\.py[^\n]*reports\.py")

    def test_dependances_declarees(self):
        req = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read().lower()
        self.assertIn("openpyxl", req)
        self.assertIn("reportlab", req)

    def test_module_importable_seul(self):
        out = subprocess.run([sys.executable, "-c", "import reports"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == "__main__":
    unittest.main()

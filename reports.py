"""Rapports ADEPHARM en Excel (.xlsx) et en PDF.

Les fonctions « build » (tresorerie, annuel, partenaire) sont PURES : les données arrivent déjà lues, rien ici ne touche
à la base de données ni à Flask. Un rapport est un petit document décrit en données (titre, indicateurs, tableaux,
notes, signatures) que deux moteurs savent mettre en forme : to_xlsx() et to_pdf().
"""
import io
import re
from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape

MONTHS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
BLUE = "1B4FA8"
SOFT = "EEF3FB"


# ------------------------------------------------------------------ petits outils
def num(v):
    """Nombre propre : entier si possible, jamais NaN ni infini."""
    try:
        v = float(v or 0)
    except (TypeError, ValueError, OverflowError):
        return 0
    if v != v or v in (float("inf"), float("-inf")):
        return 0
    return int(v) if v == int(v) else round(v, 2)


def to_date(s):
    try:
        return datetime.strptime(str(s or ""), "%Y-%m-%d").date()
    except ValueError:
        return None


def fr(d):
    return d.strftime("%d/%m/%Y") if isinstance(d, (date, datetime)) else ""


def money(n):
    """Montant lisible : espace insécable entre les milliers ; des décimales (virgule) seulement s'il y en a."""
    n = num(n)
    if isinstance(n, int):
        return f"{n:,}".replace(",", "\u00a0")
    return f"{n:,.2f}".replace(",", "\u00a0").replace(".", ",")


def col(key, label, kind="text", w=1.0):
    return {"key": key, "label": label, "kind": kind, "w": w}


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", str(s).lower().translate(str.maketrans("àâäéèêëîïôöùûüç", "aaaeeeeiioouuuc"))).strip("-")
    return (s or "rapport")[:40]


# ------------------------------------------------------------------ calculs communs
def _split(entries, date_from, date_to):
    """Sépare les écritures : solde avant la période, écritures de la période, et celles qu'on ne peut pas placer (sans date / type inconnu)."""
    opening, period, undated, other = 0, [], 0, 0
    for i, e in enumerate(entries):
        t = e.get("type")
        if t not in ("Recette", "Dépense"):
            other += 1
            continue
        d = to_date(e.get("date"))
        if d is None:
            undated += 1
            continue
        amt = num(e.get("montant"))
        signed = amt if t == "Recette" else -amt
        if d < date_from:
            opening += signed
        elif d <= date_to:
            period.append((d, i, e, amt, t))
    period.sort(key=lambda x: (x[0], x[1]))
    return num(opening), period, undated, other


def _totals(period):
    rec = num(sum(a for _, _, _, a, t in period if t == "Recette"))
    dep = num(sum(a for _, _, _, a, t in period if t == "Dépense"))
    return rec, dep


def _group_table(period, kind, keyfn, blank, title, label):
    """Tableau « par catégorie / mode / projet » pour un type d'écriture, avec part du total."""
    g = {}
    for _, _, e, amt, t in period:
        if t != kind:
            continue
        a = g.setdefault(keyfn(e) or blank, {"nb": 0, "montant": 0})
        a["nb"] += 1
        a["montant"] += amt
    total = num(sum(a["montant"] for a in g.values()))
    rows = [{"k": k, "nb": a["nb"], "montant": num(a["montant"]), "pct": round(100 * a["montant"] / total) if total else 0}
            for k, a in sorted(g.items(), key=lambda kv: (-kv[1]["montant"], kv[0]))]
    return {"type": "table", "title": title, "empty": "Aucune opération sur cette période.",
            "columns": [col("k", label, w=3), col("nb", "Opérations", "int", 1), col("montant", "Montant (FCFA)", "money", 2), col("pct", "Part", "pct", 1)],
            "rows": rows, "footer": {"k": "Total", "nb": sum(r["nb"] for r in rows), "montant": total, "pct": 100 if total else None}}


def _mode_table(period):
    g = {}
    for _, _, e, amt, t in period:
        a = g.setdefault(e.get("mode") or "Non précisé", {"r": 0, "d": 0})
        a["r" if t == "Recette" else "d"] += amt
    rows = [{"k": k, "r": num(a["r"]), "d": num(a["d"])} for k, a in sorted(g.items())]
    return {"type": "table", "title": "Par mode de paiement", "empty": "Aucune opération sur cette période.",
            "columns": [col("k", "Mode de paiement", w=3), col("r", "Recettes (FCFA)", "money", 2), col("d", "Dépenses (FCFA)", "money", 2)],
            "rows": rows, "footer": {"k": "Total", "r": num(sum(r["r"] for r in rows)), "d": num(sum(r["d"] for r in rows))}}


def _meta(meta):
    out = [("Établi le", meta.get("generated_txt", ""))]
    if meta.get("mandate"):
        out.append(("Mandat", meta["mandate"]))
    if meta.get("contact"):
        out.append(("Contact", meta["contact"]))
    return out


def _signatures(meta):
    return {"type": "signatures", "items": [("Le Trésorier", meta.get("treasurer", "")), ("Le Président", meta.get("president", ""))]}


# ------------------------------------------------------------------ rapport 1 : état de trésorerie (journal)
def _notes(undated, other):
    notes = []
    if undated:
        notes.append(f"{undated} écriture(s) sans date valide ne sont pas comprises dans ce rapport : renseignez leur date pour les y inclure.")
    if other:
        notes.append(f"{other} écriture(s) dont le type n'est ni « Recette » ni « Dépense » ne sont pas comprises.")
    return notes


def tresorerie(entries, projets, date_from, date_to, meta):
    names = {pid: p.get("nom", "") for pid, p in projets}
    pname = lambda e: ((names.get(e.get("projet")) or "(projet supprimé)") if e.get("projet") else "")
    opening, period, undated, other = _split(entries, date_from, date_to)
    rec, dep = _totals(period)
    closing = num(opening + rec - dep)

    rows, run = [{"date": date_from, "libelle": "Solde d'ouverture", "categorie": "", "mode": "", "reference": "", "projet": "",
                  "recette": None, "depense": None, "solde": opening}], opening
    for d, _, e, amt, t in period:
        run = num(run + (amt if t == "Recette" else -amt))
        rows.append({"date": d, "libelle": e.get("libelle") or e.get("categorie") or "", "categorie": e.get("categorie") or "", "mode": e.get("mode") or "",
                     "reference": e.get("reference") or "", "projet": pname(e), "recette": amt if t == "Recette" else None,
                     "depense": amt if t == "Dépense" else None, "solde": run})
    blocks = [
        {"type": "kpis", "items": [{"label": "Solde d'ouverture", "value": opening, "kind": "money"}, {"label": "Recettes", "value": rec, "kind": "money"},
                                   {"label": "Dépenses", "value": dep, "kind": "money"}, {"label": "Résultat de la période", "value": num(rec - dep), "kind": "money"},
                                   {"label": "Solde de clôture", "value": closing, "kind": "money"}]},
        _group_table(period, "Recette", lambda e: e.get("categorie"), "Non classé", "Recettes par catégorie", "Catégorie"),
        _group_table(period, "Dépense", lambda e: e.get("categorie"), "Non classé", "Dépenses par catégorie", "Catégorie"),
        _mode_table(period),
        _group_table(period, "Dépense", pname, "Hors projet", "Dépenses par projet", "Projet"),
        {"type": "table", "title": "Journal des opérations", "empty": "Aucune opération sur cette période.",
         "columns": [col("date", "Date", "date", 1.1), col("libelle", "Libellé", w=3), col("categorie", "Catégorie", w=1.6), col("mode", "Paiement", w=1.3),
                     col("reference", "Référence", w=1.5), col("projet", "Projet", w=1.6), col("recette", "Recette", "money", 1.3),
                     col("depense", "Dépense", "money", 1.3), col("solde", "Solde", "money", 1.4)],
         "rows": rows, "footer": {"libelle": "Total de la période", "recette": rec, "depense": dep, "solde": closing}},
    ]
    notes = _notes(undated, other)
    blocks += [{"type": "note", "text": n} for n in notes]
    blocks.append(_signatures(meta))
    return {"title": "État de trésorerie", "subtitle": f"Du {fr(date_from)} au {fr(date_to)}", "orientation": "landscape", "meta": _meta(meta),
            "blocks": blocks, "slug": f"tresorerie-{date_from.isoformat()}-{date_to.isoformat()}", "summary_first": True}


# ------------------------------------------------------------------ rapport 2 : rapport financier annuel (assemblée générale)
def annuel(entries, projets, year, cotis, contributions, partner_names, meta):
    """cotis : totaux du suivi des cotisations de l'exercice (ou None) ; contributions : lignes valides reçues dans l'année."""
    d1, d2 = date(year, 1, 1), date(year, 12, 31)
    opening, period, undated, other = _split(entries, d1, d2)
    rec, dep = _totals(period)
    closing = num(opening + rec - dep)

    month, run = {m: {"r": 0, "d": 0} for m in range(1, 13)}, opening
    for d, _, _, amt, t in period:
        month[d.month]["r" if t == "Recette" else "d"] += amt
    mrows = []
    for m in range(1, 13):
        r, dd = num(month[m]["r"]), num(month[m]["d"])
        run = num(run + r - dd)
        mrows.append({"mois": MONTHS[m - 1], "r": r, "d": dd, "res": num(r - dd), "solde": run})

    names = {pid: p for pid, p in projets}
    pname = lambda e: ((names.get(e.get("projet"), {}).get("nom") or "(projet supprimé)") if e.get("projet") else "")
    spent_year, spent_cum = {}, {}
    for e in entries:
        d = to_date(e.get("date"))
        if e.get("type") != "Dépense" or d is None or d > d2:
            continue
        pid = e.get("projet") or ""
        spent_cum[pid] = spent_cum.get(pid, 0) + num(e.get("montant"))
        if d >= d1:
            spent_year[pid] = spent_year.get(pid, 0) + num(e.get("montant"))
    prow = []
    for pid, p in projets:
        b, c = num(p.get("budget")), num(spent_cum.get(pid, 0))
        prow.append({"nom": p.get("nom", ""), "statut": p.get("statut", ""), "budget": b or None, "annee": num(spent_year.get(pid, 0)), "cumul": c,
                     "reste": num(b - c) if b else None, "pct": round(100 * c / b) if b > 0 else None})
    free = num(spent_year.get("", 0))
    if free:
        prow.append({"nom": "Dépenses hors projet", "statut": "", "budget": None, "annee": free, "cumul": num(spent_cum.get("", 0)), "reste": None, "pct": None})

    blocks = [
        {"type": "kpis", "items": [{"label": "Solde au 1er janvier", "value": opening, "kind": "money"}, {"label": "Recettes de l'exercice", "value": rec, "kind": "money"},
                                   {"label": "Dépenses de l'exercice", "value": dep, "kind": "money"}, {"label": "Résultat de l'exercice", "value": num(rec - dep), "kind": "money"},
                                   {"label": "Solde au 31 décembre", "value": closing, "kind": "money"}]},
        _group_table(period, "Recette", lambda e: e.get("categorie"), "Non classé", "Recettes par catégorie", "Catégorie"),
        _group_table(period, "Dépense", lambda e: e.get("categorie"), "Non classé", "Dépenses par catégorie", "Catégorie"),
        {"type": "table", "title": "Évolution mensuelle", "empty": "",
         "columns": [col("mois", "Mois", w=2), col("r", "Recettes", "money", 2), col("d", "Dépenses", "money", 2), col("res", "Résultat", "money", 2), col("solde", "Solde cumulé", "money", 2)],
         "rows": mrows, "footer": {"mois": "Exercice", "r": rec, "d": dep, "res": num(rec - dep), "solde": closing}},
        {"type": "table", "title": "Suivi budgétaire des projets", "empty": "Aucun projet enregistré.",
         "columns": [col("nom", "Projet", w=3), col("statut", "Statut", w=1.5), col("budget", "Budget", "money", 1.7), col("annee", "Dépensé en " + str(year), "money", 1.7),
                     col("cumul", "Dépensé cumulé", "money", 1.7), col("reste", "Reste du budget", "money", 1.7), col("pct", "Consommé", "pct", 1.7)],
         "rows": prow, "footer": None},
    ]
    if cotis and cotis.get("membres"):
        blocks.append({"type": "table", "title": f"Cotisations {year}", "empty": "",
                       "columns": [col("k", "Situation des membres", w=3), col("n", "Membres", "int", 1)],
                       "rows": [{"k": "À jour", "n": cotis["a_jour"]}, {"k": "Paiement partiel", "n": cotis["partiel"]}, {"k": "Impayé", "n": cotis["impaye"]}],
                       "footer": {"k": f"Encaissé {money(cotis['encaisse'])} FCFA sur {money(cotis['attendu'])} FCFA attendus", "n": cotis["membres"]}})
    by_p = {}
    for c in contributions:
        a = by_p.setdefault(c.get("partner_id"), {"nb": 0, "montant": 0})
        a["nb"] += 1
        a["montant"] += num(c.get("amount"))
    crow = sorted(({"nom": partner_names.get(pid) or "(partenaire supprimé)", "nb": a["nb"], "montant": num(a["montant"])} for pid, a in by_p.items()),
                  key=lambda r: (-r["montant"], r["nom"]))
    blocks.append({"type": "table", "title": "Contributions des partenaires", "empty": "Aucune contribution encaissée sur l'exercice.",
                   "columns": [col("nom", "Partenaire", w=3), col("nb", "Contributions", "int", 1.2), col("montant", "Montant (FCFA)", "money", 2)],
                   "rows": crow, "footer": {"nom": "Total", "nb": sum(r["nb"] for r in crow), "montant": num(sum(r["montant"] for r in crow))}})
    blocks += [{"type": "note", "text": n} for n in _notes(undated, other)]
    blocks.append({"type": "note", "text": "Les montants proviennent des opérations enregistrées par la trésorerie. Les dépenses en attente de validation du président n'y figurent pas encore."})
    blocks.append(_signatures(meta))
    return {"title": f"Rapport financier {year}", "subtitle": f"Exercice du {fr(d1)} au {fr(d2)}", "orientation": "portrait", "meta": _meta(meta),
            "blocks": blocks, "slug": f"rapport-financier-{year}", "summary_first": True}


# ------------------------------------------------------------------ rapport 3 : situation d'un partenaire
def partenaire(partner, sols, ctbs, sol_status, meta):
    """sols : sollicitations ; ctbs : toutes les contributions du partenaire (seules les valides sont comptées et listées)."""
    ok = [c for c in ctbs if c.get("status") == "valide"]
    skipped = len(ctbs) - len(ok)
    cash = num(sum(num(c.get("amount")) for c in ok))
    live = [s for s in sols if s.get("status") != "refusee"]
    asked = num(sum(num(s.get("amount_requested")) for s in sols))
    promised = num(sum(num(s.get("amount_promised")) for s in live))
    left = num(sum(max(0, (num(s.get("amount_promised")) or num(s.get("amount_requested"))) - num(s.get("collected"))) for s in live))
    srows = [{"date": to_date(s.get("sent_date")), "motif": s.get("motif", ""), "statut": sol_status.get(s.get("status"), s.get("status", "")),
              "dem": num(s.get("amount_requested")), "pro": num(s.get("amount_promised")) or None, "enc": num(s.get("collected")),
              "reste": 0 if s.get("status") == "refusee" else max(0, (num(s.get("amount_promised")) or num(s.get("amount_requested"))) - num(s.get("collected")))}
             for s in sorted(sols, key=lambda x: x.get("sent_date") or "")]
    crows = [{"num": c.get("number", ""), "date": to_date(c.get("received_date")), "motif": c.get("motif", ""), "mode": c.get("mode", ""), "montant": num(c.get("amount"))}
             for c in sorted(ok, key=lambda x: (x.get("received_date") or "", x.get("number") or ""))]
    facts = [(k, partner.get(f) or "") for k, f in (("Type", "type"), ("Statut", "statut"), ("Personne à contacter", "contact"), ("Téléphone", "telephone"), ("E-mail", "email"))]
    blocks = [
        *([{"type": "facts", "title": "Partenaire", "items": [x for x in facts if x[1]]}] if any(x[1] for x in facts) else []),
        {"type": "kpis", "items": [{"label": "Total sollicité", "value": asked, "kind": "money"}, {"label": "Total promis", "value": promised, "kind": "money"},
                                   {"label": "Total encaissé", "value": cash, "kind": "money"}, {"label": "Reste à encaisser", "value": left, "kind": "money"}]},
        {"type": "table", "title": "Sollicitations", "empty": "Aucune sollicitation enregistrée.",
         "columns": [col("date", "Envoyée le", "date", 1.2), col("motif", "Motif", w=3), col("statut", "Réponse", w=1.5), col("dem", "Demandé", "money", 1.4),
                     col("pro", "Promis", "money", 1.4), col("enc", "Encaissé", "money", 1.4), col("reste", "Reste", "money", 1.4)],
         "rows": srows, "footer": None},
        {"type": "table", "title": "Contributions encaissées", "empty": "Aucune contribution encaissée.",
         "columns": [col("num", "N°", w=1.6), col("date", "Reçue le", "date", 1.2), col("motif", "Motif", w=3), col("mode", "Paiement", w=1.4), col("montant", "Montant (FCFA)", "money", 1.6)],
         "rows": crows, "footer": {"motif": "Total encaissé", "montant": cash}},
    ]
    if skipped:
        blocks.append({"type": "note", "text": f"{skipped} contribution(s) annulée(s) ou corrigée(s) ne sont pas comptées (elles restent dans l'historique de l'application)."})
    blocks.append(_signatures(meta))
    return {"title": f"Situation du partenaire — {partner.get('nom', '')}", "subtitle": "Sollicitations et contributions", "orientation": "portrait", "meta": _meta(meta),
            "blocks": blocks, "slug": f"partenaire-{slug(partner.get('nom', ''))}", "summary_first": True}


# ------------------------------------------------------------------ rapport 4 : bilan d'activité d'une commission
def bilan(commission, rep, activity, responsables, meta):
    """commission : nom ; rep : bilan (dict) ; activity : nom de l'activité liée ; responsables : noms ; meta : en-tête commun."""
    d1, d2 = to_date(rep.get("period_start")), to_date(rep.get("period_end"))
    period = f"du {fr(d1)} au {fr(d2)}" if d1 and d2 else (f"à partir du {fr(d1)}" if d1 else (f"jusqu'au {fr(d2)}" if d2 else ""))
    status = {"brouillon": "Brouillon (non envoyé)", "soumis": "Envoyé au président", "a_corriger": "Correction demandée par le président", "pris_en_compte": "Pris en compte par le président"}.get(rep.get("status"), "")
    facts = [("Commission", commission), ("Activité concernée", activity), ("Période", period), ("Rédigé par", rep.get("author", "")),
             ("Envoyé le", rep.get("submitted_txt", "")), ("Participants", str(num(rep.get("participants"))) if num(rep.get("participants")) else ""),
             ("Dépenses engagées", money(rep.get("spent")) + " FCFA" if num(rep.get("spent")) else ""), ("Statut", status)]
    blocks = [{"type": "facts", "title": "Informations générales", "items": [x for x in facts if x[1]]}]
    for title, key in (("Résumé de l'activité", "summary"), ("Résultats obtenus", "results"), ("Difficultés rencontrées", "difficulties"), ("Suite à donner", "next_steps")):
        if (rep.get(key) or "").strip():
            blocks.append({"type": "text", "title": title, "text": rep[key]})
    if rep.get("status") == "a_corriger":
        blocks.append({"type": "text", "title": f"Correction demandée par {rep.get('reviewed_by', '')}", "text": rep.get("review_note", "")})
    if rep.get("status") == "pris_en_compte":
        blocks.append({"type": "text", "title": f"Pris en compte par {rep.get('reviewed_by', '')}", "text": rep.get("review_note") or f"Le {rep.get('reviewed_txt', '')}"})
    if rep.get("status") == "brouillon":
        blocks.append({"type": "note", "text": "Brouillon : ce document n'est pas définitif et n'a pas été envoyé au président."})
    blocks.append({"type": "signatures", "items": [("Le responsable de la commission", ", ".join(responsables)), ("Le Président", meta.get("president", ""))]})
    return {"title": f"Bilan d'activité — {rep.get('title', '')}", "subtitle": commission if commission.lower().startswith("commission") else f"Commission {commission}", "orientation": "portrait", "meta": _meta(meta),
            "blocks": blocks, "slug": f"bilan-{slug(commission)}-{slug(rep.get('title', ''))}", "summary_first": True}


# ------------------------------------------------------------------ rapport 5 : requête de financement d'une commission
def requete(commission, q, activity, responsables, meta):
    status = {"brouillon": "Brouillon (non envoyé)", "en_attente": "En attente de la trésorerie", "a_preciser": "Précisions demandées par la trésorerie",
              "en_validation": "En validation par le président", "accordee": "Accordée", "refusee": "Refusée", "annulee": "Retirée"}.get(q.get("status"), "")
    d = to_date(q.get("needed_date"))
    facts = [("Commission", commission), ("Objet", q.get("title", "")), ("Activité concernée", activity), ("Demandée par", q.get("author", "")),
             ("Envoyée le", q.get("submitted_txt", "")), ("Montant demandé", money(q.get("amount")) + " FCFA"), ("Date souhaitée", fr(d) if d else ""), ("Statut", status)]
    if q.get("status") in ("accordee", "en_validation"):
        facts.append(("Montant accordé", money(q.get("granted")) + " FCFA"))
    if q.get("decided_txt") and q.get("status") in ("accordee", "refusee", "a_preciser", "en_validation"):
        facts.append(("Décision de", f"{q.get('decided_by', '')} le {q['decided_txt']}"))
    blocks = [{"type": "facts", "title": "Requête de financement", "items": [x for x in facts if x[1]]},
              {"type": "text", "title": "Justification", "text": q.get("motif", "")}]
    if (q.get("decision_note") or "").strip():
        blocks.append({"type": "text", "title": "Message de la trésorerie", "text": q["decision_note"]})
    if q.get("status") == "brouillon":
        blocks.append({"type": "note", "text": "Brouillon : cette requête n'a pas encore été envoyée à la trésorerie."})
    blocks.append({"type": "signatures", "items": [("Le responsable de la commission", ", ".join(responsables)), ("Le Trésorier", meta.get("treasurer", "")), ("Le Président", meta.get("president", ""))]})
    return {"title": f"Requête de financement — {q.get('title', '')}", "subtitle": commission if commission.lower().startswith("commission") else f"Commission {commission}",
            "orientation": "portrait", "meta": _meta(meta), "blocks": blocks, "slug": f"requete-{slug(commission)}-{slug(q.get('title', ''))}", "summary_first": True}


# ------------------------------------------------------------------ moteur Excel
def _sheet_title(title, used):
    t = re.sub(r"[\[\]:*?/\\]", " ", title).strip()[:31] or "Feuille"
    base, n = t, 2
    while t.lower() in used:
        t = f"{base[:28]} {n}"
        n += 1
    used.add(t.lower())
    return t


def to_xlsx(doc):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    head_fill, soft = PatternFill("solid", fgColor=BLUE), PatternFill("solid", fgColor=SOFT)
    thin = Side(style="thin", color="C9D3E3")
    wb, used = Workbook(), set()
    ws = wb.active
    ws.title = _sheet_title("Synthèse", used)

    def put(sheet, r, c, value, kind="text", bold=False, fill=None, color=None, align=None, size=None):
        cell = sheet.cell(row=r, column=c)
        if value is None or value == "":
            cell.value = None
        elif kind in ("money", "int", "pct") and isinstance(value, (int, float)):
            cell.value = value
            cell.number_format = {"money": "#,##0.##;-#,##0.##", "int": "#,##0", "pct": '0"%"'}[kind]
            if kind == "money" and isinstance(value, int):
                cell.number_format = "#,##0;-#,##0"
        elif kind == "date" and isinstance(value, (date, datetime)):
            cell.value = value
            cell.number_format = "dd/mm/yyyy"
        else:
            cell.value = str(value)
            cell.data_type = "s"  # toujours du TEXTE : jamais interprété comme une formule (=, +, -, @) par Excel
        cell.font = Font(bold=bold, color=color, size=size)
        if fill:
            cell.fill = fill
        cell.alignment = Alignment(horizontal=align or ("right" if kind in ("money", "int", "pct") else "left"), vertical="top", wrap_text=kind == "text")
        return cell

    r = 1
    put(ws, r, 1, doc["title"], bold=True, size=15, color=BLUE)
    put(ws, r + 1, 1, doc["subtitle"], color="5B6770")
    r += 3
    for k, v in doc.get("meta", []):
        put(ws, r, 1, k, bold=True)
        put(ws, r, 2, v)
        r += 1
    r += 1
    sheets = []
    for b in doc["blocks"]:
        t = b["type"]
        if t == "kpis":
            for it in b["items"]:
                put(ws, r, 1, it["label"], bold=True, fill=soft)
                put(ws, r, 2, it["value"], it["kind"], bold=True, fill=soft)
                r += 1
            r += 1
        elif t == "facts":
            put(ws, r, 1, b["title"], bold=True, color=BLUE)
            r += 1
            for k, v in b["items"]:
                put(ws, r, 1, k, bold=True)
                put(ws, r, 2, v)
                r += 1
            r += 1
        elif t == "note":
            put(ws, r, 1, b["text"], color="5B6770")
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
            ws.row_dimensions[r].height = 30
            r += 1
        elif t == "text":
            put(ws, r, 1, b["title"], bold=True, color=BLUE)
            put(ws, r + 1, 1, b["text"])
            ws.merge_cells(start_row=r + 1, start_column=1, end_row=r + 1, end_column=6)
            ws.row_dimensions[r + 1].height = min(400, 15 * (len(str(b["text"])) // 90 + str(b["text"]).count("\n") + 1))
            r += 3
        elif t == "signatures":
            r += 1
            for role, name in b["items"]:
                put(ws, r, 1, role, bold=True)
                put(ws, r, 2, name)
                r += 1
        elif t == "table":
            sheets.append(b)
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 26
    for b in sheets:
        s = wb.create_sheet(_sheet_title(b["title"], used))
        put(s, 1, 1, b["title"], bold=True, size=13, color=BLUE)
        cols = b["columns"]
        for j, c in enumerate(cols, 1):
            put(s, 3, j, c["label"], bold=True, fill=head_fill, color="FFFFFF", align="center")
            s.column_dimensions[s.cell(row=3, column=j).column_letter].width = {"date": 13, "money": 17, "int": 13, "pct": 11}.get(c["kind"], max(14, min(46, round(11 * c["w"]))))
        row = 4
        for data in b["rows"]:
            for j, c in enumerate(cols, 1):
                put(s, row, j, data.get(c["key"]), c["kind"])
            row += 1
        if not b["rows"] and b.get("empty"):
            put(s, row, 1, b["empty"], color="5B6770")
            row += 1
        if b.get("footer"):
            for j, c in enumerate(cols, 1):
                cell = put(s, row, j, b["footer"].get(c["key"]), c["kind"], bold=True, fill=soft)
                cell.border = Border(top=thin)
        s.freeze_panes = "A4"
        if len(b["rows"]) > 15:
            s.auto_filter.ref = f"A3:{s.cell(row=3, column=len(cols)).column_letter}{3 + len(b['rows'])}"
        s.sheet_view.showGridLines = False
        s.page_setup.orientation = "landscape" if len(cols) > 6 else "portrait"
        s.page_setup.fitToWidth, s.page_setup.fitToHeight = 1, 0
        s.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_view.showGridLines = False
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ------------------------------------------------------------------ moteur PDF
def _pdf(s):
    """Texte sûr pour une police standard (WinAnsi) : les caractères hors jeu deviennent « ? » au lieu d'un carré noir."""
    return str(s if s is not None else "").replace("\u202f", "\u00a0").replace("\u2009", " ").encode("cp1252", "replace").decode("cp1252")


def to_pdf(doc, logo=None, clip=400):
    """clip : longueur maximale d'un texte dans une cellule du PDF (un texte plus long est coupé par « … » ; Excel garde tout)."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.platypus.doctemplate import LayoutError

    blue, ink, grey, line = colors.HexColor("#" + BLUE), colors.HexColor("#1B2A33"), colors.HexColor("#5B6770"), colors.HexColor("#C9D3E3")
    soft = colors.HexColor("#" + SOFT)
    esc = lambda s: escape(_pdf(s))  # le texte saisi par les utilisateurs est TOUJOURS échappé (aucune balise reportlab interprétée)
    st = {
        "title": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=ink),
        "sub": ParagraphStyle("s", fontName="Helvetica", fontSize=10.5, leading=14, textColor=grey),
        "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=blue, spaceBefore=12, spaceAfter=5, keepWithNext=1),
        "p": ParagraphStyle("p", fontName="Helvetica", fontSize=8.6, leading=11, textColor=ink),
        "pr": ParagraphStyle("pr", fontName="Helvetica", fontSize=8.6, leading=11, textColor=ink, alignment=TA_RIGHT),
        "ph": ParagraphStyle("ph", fontName="Helvetica-Bold", fontSize=8.4, leading=10.5, textColor=colors.white),
        "phr": ParagraphStyle("phr", fontName="Helvetica-Bold", fontSize=8.4, leading=10.5, textColor=colors.white, alignment=TA_RIGHT),
        "b": ParagraphStyle("b", fontName="Helvetica-Bold", fontSize=8.6, leading=11, textColor=ink),
        "br": ParagraphStyle("br", fontName="Helvetica-Bold", fontSize=8.6, leading=11, textColor=ink, alignment=TA_RIGHT),
        "note": ParagraphStyle("n", fontName="Helvetica-Oblique", fontSize=8.4, leading=11, textColor=grey, spaceBefore=4),
        "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9.8, leading=13.6, textColor=ink),
        "kl": ParagraphStyle("kl", fontName="Helvetica", fontSize=7.8, leading=10, textColor=grey),
        "kv": ParagraphStyle("kv", fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=ink),
    }
    page = landscape(A4) if doc.get("orientation") == "landscape" else A4
    margin = 14 * mm
    pad = 6  # marge interne du cadre de page de reportlab : les tableaux doivent rester dans le texte, pas déborder
    width = page[0] - 2 * margin - 2 * pad

    def cell_text(c, v, bold=False):
        k = c["kind"]
        if v is None or v == "":
            txt = ""
        elif k == "money":
            txt = money(v)
        elif k == "int":
            txt = f"{int(num(v)):,}".replace(",", "\u00a0")
        elif k == "pct":
            txt = f"{v} %"
        elif k == "date":
            txt = fr(v)
        else:
            txt = v if len(str(v)) <= clip else str(v)[:clip].rstrip() + "…"
        right = k in ("money", "int", "pct")
        return Paragraph(esc(txt), st[("br" if right else "b") if bold else ("pr" if right else "p")])

    story = []
    head = [Paragraph(esc(doc["title"]), st["title"]), Spacer(1, 2), Paragraph(esc(doc["subtitle"]), st["sub"])]
    if logo:
        try:
            from reportlab.lib.utils import ImageReader
            iw, ih = ImageReader(io.BytesIO(logo)).getSize()
            h = 15 * mm
            img = Image(io.BytesIO(logo), width=h * iw / ih, height=h)
            tb = Table([[head, img]], colWidths=[width - (h * iw / ih) - 4 * mm, h * iw / ih + 4 * mm])
            tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
            story.append(tb)
        except Exception:  # logo illisible : le rapport reste valable sans lui
            story += head
    else:
        story += head
    story.append(Spacer(1, 6))
    for k, v in doc.get("meta", []):
        story.append(Paragraph(f"<b>{esc(k)} :</b> {esc(v)}", st["p"]))

    def table_flow(b):
        cols = b["columns"]
        tw = sum(c["w"] for c in cols)
        widths = [width * c["w"] / tw for c in cols]
        data = [[Paragraph(esc(c["label"]), st["phr" if c["kind"] in ("money", "int", "pct") else "ph"]) for c in cols]]
        data += [[cell_text(c, r.get(c["key"])) for c in cols] for r in b["rows"]]
        n = len(data)
        if b.get("footer"):
            data.append([cell_text(c, b["footer"].get(c["key"]), bold=True) for c in cols])
        t = Table(data, colWidths=widths, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), blue), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
                 ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
        style += [("BACKGROUND", (0, i), (-1, i), soft) for i in range(2, n, 2)]
        if b.get("footer"):
            style += [("BACKGROUND", (0, n), (-1, n), colors.HexColor("#DCE6F7")), ("LINEABOVE", (0, n), (-1, n), 0.8, blue)]
        t.setStyle(TableStyle(style))
        return t

    for b in doc["blocks"]:
        t = b["type"]
        if t == "kpis":
            items, per = b["items"], 4 if page[0] < 300 * mm else 5
            rows = []
            for i in range(0, len(items), per):
                chunk = items[i:i + per]
                rows.append([[Paragraph(esc(it["label"]), st["kl"]), Paragraph(esc(money(it["value"]) + " FCFA"), st["kv"])] for it in chunk] + [""] * (per - len(chunk)))
            k = Table(rows, colWidths=[width / per] * per)
            k.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), soft), ("BOX", (0, 0), (-1, -1), 0.4, line), ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.white),
                                   ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
            story += [Spacer(1, 8), k]
        elif t == "facts" and b["items"]:
            story.append(Paragraph(esc(b["title"]), st["h"]))
            f = Table([[Paragraph(esc(k), st["b"]), Paragraph(esc(v), st["p"])] for k, v in b["items"]], colWidths=[width * 0.28, width * 0.72])
            f.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, line), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
            story.append(f)
        elif t == "table":
            story.append(Paragraph(esc(b["title"]), st["h"]))
            story.append(table_flow(b) if b["rows"] else Paragraph(esc(b.get("empty") or "Aucune donnée."), st["note"]))
        elif t == "text":
            story.append(Paragraph(esc(b["title"]), st["h"]))
            for para in str(b["text"]).replace("\r", "").split("\n"):  # un paragraphe par ligne : les retours à la ligne saisis sont conservés
                story.append(Paragraph(esc(para) if para.strip() else "&nbsp;", st["body"]))
        elif t == "note":
            story.append(Paragraph(esc(b["text"]), st["note"]))
        elif t == "signatures":
            n = len(b["items"])
            gap = 14 * mm
            cw = (width - gap * (n - 1)) / n
            cells = lambda f: [x for i, it in enumerate(b["items"]) for x in ([f(it)] + ([""] if i < n - 1 else []))]
            sig = Table([cells(lambda it: Paragraph(esc(it[0]), st["b"])), cells(lambda it: Paragraph(esc(it[1]), st["p"])), cells(lambda it: Spacer(1, 22 * mm))],
                        colWidths=[w for i in range(n) for w in ([cw] + ([gap] if i < n - 1 else []))])
            sig.setStyle(TableStyle([("LINEBELOW", (i * 2, 2), (i * 2, 2), 0.6, ink) for i in range(n)] + [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
            story.append(KeepTogether([Spacer(1, 14), Paragraph("Fait à ____________________, le ____ / ____ / ________", st["p"]), Spacer(1, 6), sig]))

    footer_txt = _pdf(f"{doc.get('meta_org', 'ADEPHARM')} · {doc['title']}")

    class Numbered(canvas.Canvas):  # numérotation « Page i / n » : le total n'est connu qu'à la fin
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._pages)
            for s in self._pages:
                self.__dict__.update(s)
                self.setFont("Helvetica", 7.6)
                self.setFillColor(grey)
                self.drawString(margin + pad, 8 * mm, footer_txt[:110])
                self.drawRightString(page[0] - margin - pad, 8 * mm, f"Page {self._pageNumber} / {n}")
                super().showPage()
            super().save()

    out = io.BytesIO()
    try:
        SimpleDocTemplate(out, pagesize=page, leftMargin=margin, rightMargin=margin, topMargin=13 * mm, bottomMargin=16 * mm,
                          title=_pdf(doc["title"]), author="ADEPHARM").build(story, canvasmaker=Numbered)
    except LayoutError:
        if clip <= 60:
            raise
        return to_pdf(doc, logo, clip=60)  # filet de sécurité : une cellule trop haute pour une page ne doit jamais empêcher le rapport
    return out.getvalue()


def render(doc, fmt, logo=None):
    """Renvoie (octets, type MIME, nom de fichier)."""
    if fmt == "xlsx":
        return to_xlsx(doc), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", doc["slug"] + ".xlsx"
    return to_pdf(doc, logo), "application/pdf", doc["slug"] + ".pdf"

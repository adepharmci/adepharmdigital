"""ADEPHARM — serveur de gestion (Flask).

- Mode LOCAL (test sur un ordinateur) : si DATABASE_URL est absent, les données
  sont gardées dans un fichier SQLite (adepharm-local.db).
- Mode PRODUCTION : DATABASE_URL = base PostgreSQL externe partagée par toutes
  les instances (Neon, Supabase, ...). Le serveur ne garde alors aucune donnée.
"""
import base64
import hashlib
import hmac
import json
import logging
import mimetypes
import os
import re
import secrets
import sqlite3
import struct
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from functools import wraps
from urllib.parse import quote, urlsplit

from flask import Flask, Response, g, has_request_context, jsonify, request, send_from_directory, session
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL and not (os.environ.get("ADEPHARM_LOCAL") == "1" or os.environ.get("LOCAL_DB")):
    # Sécurité : sans base PostgreSQL, on refuse de démarrer plutôt que de s'ouvrir en mode test (admin / admin1234).
    raise RuntimeError("DATABASE_URL est manquant. Pour tester sur votre ordinateur uniquement : ADEPHARM_LOCAL=1")
LOCAL = not DATABASE_URL

# Champs autorisés par collection (même structure que l'interface)
FIELDS = {
    "membres": {"nom": "t", "prenoms": "t", "promotion": "t", "telephone": "t",
                "fonction": "t", "statut": "t", "attendu": "n", "paye": "n", "date_adhesion": "t", "exercice": "t"},
    "finances": {"date": "t", "type": "t", "categorie": "t", "montant": "n",
                 "libelle": "t", "mode": "t", "reference": "t", "projet": "t"},
    "activites": {"nom": "t", "date": "t", "heure": "t", "lieu": "t", "statut": "t", "presents": "n",
                  "categorie": "t", "audience": "t", "lien": "t", "description": "t", "publie": "t"},
    "partenaires": {"nom": "t", "type": "t", "contact": "t", "telephone": "t",
                    "email": "t", "statut": "t", "apport": "n", "description": "t", "site": "t", "publie": "t"},
    "courriers": {"objet": "t", "type": "t", "date": "t", "reference": "t",
                  "correspondant": "t", "statut": "t"},
    "reunions": {"titre": "t", "type": "t", "date": "t", "lieu": "t", "ordre": "t", "statut": "t"},
    "ressources": {"titre": "t", "type": "t", "matiere": "t", "niveau": "t", "annee": "t",
                   "auteur": "t", "description": "t"},
    "transactions": {"partenaire": "t", "date": "t", "type": "t", "montant": "n",
                     "mode": "t", "libelle": "t"},
    "projets": {"nom": "t", "responsable": "t", "echeance": "t", "statut": "t", "budget": "n", "avancement": "n",
                "lieu": "t", "description": "t", "image": "t", "publie": "t"},
}
ADMIN_ONLY = {"finances"}  # visible par l'administrateur uniquement
RANK = {"lecteur": 0, "contributeur": 1, "tresorier": 1, "secretaire": 2, "president": 3}  # le trésorier = contributeur + trésorerie
SG_ONLY = {"courriers", "reunions"}  # secrétariat général : secrétaire + administrateur
FILE_EXT = {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "txt", "odt", "ods", "odp",
            "png", "jpg", "jpeg", "webp", "zip"}
MAX_UP = 8 * 1024 * 1024
FILES_QUOTA = int(os.environ.get("FILES_QUOTA_MB", "400")) * 1024 * 1024  # espace total des documents
LOGIN_WINDOW, LOGIN_MAX_USER_IP, LOGIN_MAX_IP = 15 * 60, 5, 30  # anti force brute
SESSION_ABS, SESSION_IDLE = 12 * 3600, 2 * 3600
DATE_FIELDS = {"membres": "date_adhesion", "finances": "date", "activites": "date", "courriers": "date", "reunions": "date",
               "transactions": "date", "projets": "echeance"}
# Valeurs autorisées (identiques à la liste de l'interface). Le 2e élément : la valeur vide est-elle acceptée ?
ENUMS = {
    ("membres", "statut"): (["Actif", "Inactif", "Suspendu", "Ancien membre"], True),
    ("finances", "type"): (["Recette", "Dépense"], False),
    ("activites", "statut"): (["Prévue", "Confirmée", "Réalisée", "Reportée", "Annulée"], True),
    ("partenaires", "type"): (["Institution", "Entreprise", "ONG / Association", "Particulier", "Autre"], True),
    ("partenaires", "statut"): (["Actif", "En discussion", "Terminé", "Inactif"], True),
    ("projets", "statut"): (["À planifier", "En cours", "En attente", "Terminée", "Annulée"], True),
    ("courriers", "type"): (["Arrivée", "Départ"], True),
    ("courriers", "statut"): (["À traiter", "En cours", "Traité", "Archivé"], True),
    ("reunions", "type"): (["Assemblée générale", "Bureau exécutif", "Commission", "Autre"], True),
    ("reunions", "statut"): (["À rédiger", "Rédigé", "Validé", "Archivé"], True),
    ("transactions", "type"): (["Apport reçu", "Paiement versé"], False),
}
PUBLIC_FIELDS = ("nom", "description", "lieu", "echeance", "statut", "image")  # visibles sur le site public
ACT_PUBLIC_FIELDS = ("nom", "categorie", "date", "heure", "lieu", "statut", "audience", "lien", "description")  # activités : champs visibles sur le site vitrine
PART_PUBLIC_FIELDS = ("nom", "type", "statut", "description", "site")  # partenaires : jamais le contact, le téléphone, l'e-mail ni l'apport
PUBLIC_BY_COL = {"projets": PUBLIC_FIELDS, "activites": ACT_PUBLIC_FIELDS, "partenaires": PART_PUBLIC_FIELDS}
RETRAIT_PUBLIC = {"projets": "Projet retiré du site public (modifié, à revalider)", "activites": "Activité retirée du site public (modifiée, à revalider)",
                  "partenaires": "Partenaire retiré du site public (modifié, à revalider)"}
COMMON_PW = {"12345678", "123456789", "1234567890", "azerty123", "azertyuiop1", "qwerty123", "password1",
             "motdepasse1", "admin1234", "admin12345", "adepharm1", "adepharm123", "adepharm2026", "abcd1234"}
MODULES = (set(FIELDS) - {"transactions"}) | {"general", "validations", "commissions"}


def min_role(col):
    return "president" if col in ADMIN_ONLY else "secretaire" if col in SG_ONLY else "lecteur"


def allowed(col, role):
    if col in ("finances", "validations"):  # trésorerie : le trésorier la gère, le président la supervise
        return role in ("president", "tresorier")
    return RANK[role] >= RANK[min_role(col)]
USER_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
DUMMY_HASH = generate_password_hash("dummy")


# ================================================================== stockage
# ================================================================== gouvernance : mandats, validations, notifications
GOV_DDL = [
    """CREATE TABLE IF NOT EXISTS mandates (id TEXT PRIMARY KEY, reference TEXT NOT NULL, start_date TEXT, end_date TEXT,
       status TEXT NOT NULL, president TEXT NOT NULL, treasurer TEXT NOT NULL, created_at {BIG}, created_by TEXT,
       closed_at {BIG}, closed_by TEXT)""",
    """CREATE TABLE IF NOT EXISTS validations (id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL, title TEXT,
       amount {NUM} DEFAULT 0, category TEXT, payload TEXT NOT NULL, requested_by TEXT NOT NULL, created_at {BIG},
       submitted_at {BIG}, decided_by TEXT, decided_at {BIG}, reason TEXT, via_delegation TEXT, target_id TEXT, mandate_id TEXT)""",
    """CREATE TABLE IF NOT EXISTS notifications (id TEXT PRIMARY KEY, username TEXT NOT NULL, kind TEXT NOT NULL, title TEXT,
       body TEXT, ref_type TEXT, ref_id TEXT, created_at {BIG}, read_at {BIG})""",
    "CREATE INDEX IF NOT EXISTS notif_user_idx ON notifications (username, created_at)",
    """CREATE TABLE IF NOT EXISTS receipts (id TEXT PRIMARY KEY, number TEXT NOT NULL UNIQUE, request_id TEXT UNIQUE, kind TEXT NOT NULL,
       member_id TEXT, payer TEXT NOT NULL, phone TEXT, amount {NUM} NOT NULL, mode TEXT, period TEXT, label TEXT, pay_date TEXT,
       issued_by TEXT, issued_at {BIG}, status TEXT NOT NULL, cancelled_by TEXT, cancelled_at {BIG}, cancel_reason TEXT,
       finance_id TEXT, due_after {NUM}, notes TEXT)""",
    "CREATE INDEX IF NOT EXISTS rcp_issued_idx ON receipts (issued_at, number)",
    "CREATE INDEX IF NOT EXISTS rcp_paydate_idx ON receipts (pay_date)",
    "CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value {BIG} NOT NULL)",
    """CREATE TABLE IF NOT EXISTS partner_photos (partner_id TEXT PRIMARY KEY, mime TEXT NOT NULL, b64 TEXT NOT NULL, v TEXT NOT NULL,
       updated_by TEXT, updated_at {BIG})""",
    """CREATE TABLE IF NOT EXISTS solicitations (id TEXT PRIMARY KEY, partner_id TEXT NOT NULL, sent_date TEXT, motif TEXT,
       amount_requested {NUM} DEFAULT 0, amount_promised {NUM} DEFAULT 0, status TEXT NOT NULL, response_date TEXT, response_note TEXT,
       created_by TEXT, created_at {BIG}, updated_by TEXT, updated_at {BIG})""",
    "CREATE INDEX IF NOT EXISTS sol_partner_idx ON solicitations (partner_id)",
    """CREATE TABLE IF NOT EXISTS contributions (id TEXT PRIMARY KEY, number TEXT NOT NULL UNIQUE, request_id TEXT UNIQUE, partner_id TEXT NOT NULL,
       solicitation_id TEXT, amount {NUM} NOT NULL, received_date TEXT, motif TEXT, mode TEXT, notes TEXT, status TEXT NOT NULL, finance_id TEXT,
       recorded_by TEXT, recorded_at {BIG}, cancelled_by TEXT, cancelled_at {BIG}, cancel_reason TEXT, replaces TEXT)""",
    "CREATE INDEX IF NOT EXISTS ctb_partner_idx ON contributions (partner_id)",
    """CREATE TABLE IF NOT EXISTS sol_events (id TEXT PRIMARY KEY, solicitation_id TEXT, partner_id TEXT NOT NULL, at {BIG}, by_user TEXT,
       kind TEXT, detail TEXT, amount {NUM})""",
    "CREATE INDEX IF NOT EXISTS evt_partner_idx ON sol_events (partner_id)",
    """CREATE TABLE IF NOT EXISTS vault (id TEXT PRIMARY KEY, platform TEXT NOT NULL, label TEXT NOT NULL, login TEXT, url TEXT,
       recovery TEXT, secret_enc TEXT NOT NULL, notes_enc TEXT, created_by TEXT, created_at {BIG}, updated_by TEXT, updated_at {BIG})""",
    """CREATE TABLE IF NOT EXISTS delegations (id TEXT PRIMARY KEY, delegate TEXT NOT NULL, starts_at {BIG}, ends_at {BIG},
       reason TEXT, created_by TEXT, created_at {BIG}, revoked_at {BIG}, revoked_by TEXT)""",
    """CREATE TABLE IF NOT EXISTS commissions (id TEXT PRIMARY KEY, name TEXT NOT NULL, mission TEXT, status TEXT NOT NULL,
       created_by TEXT, created_at {BIG}, updated_at {BIG}, closed_at {BIG}, closed_by TEXT, mandate_id TEXT, budget {NUM})""",
    """CREATE TABLE IF NOT EXISTS commission_members (commission_id TEXT NOT NULL, username TEXT NOT NULL, role TEXT NOT NULL,
       added_at {BIG}, PRIMARY KEY (commission_id, username))""",
    "CREATE INDEX IF NOT EXISTS cmm_user_idx ON commission_members (username)",
    """CREATE TABLE IF NOT EXISTS commission_reports (id TEXT PRIMARY KEY, commission_id TEXT NOT NULL, title TEXT NOT NULL, activity_id TEXT,
       period_start TEXT, period_end TEXT, summary TEXT, results TEXT, participants {NUM} DEFAULT 0, spent {NUM} DEFAULT 0,
       difficulties TEXT, next_steps TEXT, status TEXT NOT NULL, created_by TEXT, created_at {BIG}, updated_at {BIG},
       submitted_at {BIG}, reviewed_by TEXT, reviewed_at {BIG}, review_note TEXT)""",
    "CREATE INDEX IF NOT EXISTS cmr_com_idx ON commission_reports (commission_id)",
    """CREATE TABLE IF NOT EXISTS commission_requests (id TEXT PRIMARY KEY, commission_id TEXT NOT NULL, title TEXT NOT NULL, motif TEXT,
       amount {NUM} NOT NULL, needed_date TEXT, activity_id TEXT, status TEXT NOT NULL, created_by TEXT, created_at {BIG}, updated_at {BIG},
       submitted_at {BIG}, decided_by TEXT, decided_at {BIG}, decision_note TEXT, granted {NUM} DEFAULT 0, finance_id TEXT, validation_id TEXT)""",
    "CREATE INDEX IF NOT EXISTS cmq_com_idx ON commission_requests (commission_id)",
]


class GovMixin:
    """Requêtes de gouvernance, communes à SQLite et PostgreSQL. Les opérations sensibles sont atomiques (une transaction)."""

    def gov_init(self):
        with self._tx() as c:
            for ddl in GOV_DDL:
                c.execute(ddl.format(BIG=self.BIG, NUM=self.NUM))
        try:  # base créée avant l'enveloppe budgétaire des commissions : on ajoute la colonne (sans effet si elle existe déjà)
            with self._tx() as c:
                c.execute("ALTER TABLE commissions ADD COLUMN budget " + self.NUM)
        except Exception:
            pass

    def _rows(self, sql, params=()):
        with self._tx() as c:
            return [dict(r) for r in c.execute(self.Q(sql), params).fetchall()]

    def _one(self, sql, params=()):
        r = self._rows(sql, params)
        return r[0] if r else None

    @staticmethod
    def _load(row):
        if row and isinstance(row.get("payload"), str):
            row["payload"] = json.loads(row["payload"])
        return row

    # --- comptes
    def users_by_role(self, role):
        return [r["username"] for r in self._rows("SELECT username FROM users WHERE role=? ORDER BY username", (role,))]

    # --- notifications (persistantes : conservées jusqu'à lecture, même si la personne est déconnectée)
    def _notify(self, c, users, kind, title, body, ref_type, ref_id, now):
        for u in dict.fromkeys(users):
            c.execute(self.Q("INSERT INTO notifications (id,username,kind,title,body,ref_type,ref_id,created_at) VALUES (?,?,?,?,?,?,?,?)"),
                      (f"{time.time_ns():020d}{uuid.uuid4().hex[:4]}", u, kind, title, body, ref_type, ref_id, now))
        push_enqueue(users, title)  # alerte sur le téléphone : envoyée seulement si la requête réussit (voir push_flush)

    def notify(self, users, kind, title, body="", ref_type="", ref_id="", now=None):
        with self._tx() as c:
            self._notify(c, users, kind, title, body, ref_type, ref_id, now or int(time.time()))

    def notif_list(self, user, limit=80):
        return self._rows("SELECT * FROM notifications WHERE username=? ORDER BY id DESC LIMIT ?", (user, limit))

    def notif_unread(self, user):
        return self._one("SELECT COUNT(*) AS n FROM notifications WHERE username=? AND read_at IS NULL", (user,))["n"]

    def notif_mark(self, user, nid, now):
        with self._tx() as c:
            c.execute(self.Q("UPDATE notifications SET read_at=? WHERE username=? AND read_at IS NULL" + (" AND id=?" if nid else "")),
                      (now, user) + ((nid,) if nid else ()))

    # --- mandats
    def mandates(self):
        return self._rows("SELECT * FROM mandates ORDER BY start_date DESC, created_at DESC")

    def mandate_active(self):
        return self._one("SELECT * FROM mandates WHERE status='en_cours' ORDER BY start_date DESC, created_at DESC")

    def mandate_install(self, m, by, now, roles, notes):
        """Clôture le mandat en cours et installe le nouveau bureau, en une seule transaction."""
        with self._tx() as c:
            q = self.Q
            if c.execute(q("SELECT COUNT(*) AS n FROM validations WHERE status='en_attente'")).fetchone()["n"]:
                raise ValueError("pending")
            c.execute(q("UPDATE mandates SET status='clos', closed_at=?, closed_by=? WHERE status='en_cours'"), (now, by))
            c.execute(q("UPDATE validations SET status='annulee', reason='Brouillon abandonné : fin de mandat' WHERE status='brouillon'"))
            c.execute(q("UPDATE delegations SET revoked_at=?, revoked_by=? WHERE revoked_at IS NULL"), (now, by))
            c.execute(q("""INSERT INTO mandates (id,reference,start_date,end_date,status,president,treasurer,created_at,created_by)
                           VALUES (?,?,?,?,'en_cours',?,?,?,?)"""),
                      (m["id"], m["reference"], m["start_date"], m["end_date"], m["president"], m["treasurer"], now, by))
            for u, r in roles:
                c.execute(q("UPDATE users SET role=? WHERE username=?"), (r, u))
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "mandate", m["id"], now)

    # --- demandes de validation
    def val_create(self, v):
        with self._tx() as c:
            c.execute(self.Q("""INSERT INTO validations (id,kind,status,title,amount,category,payload,requested_by,created_at,mandate_id)
                                VALUES (?,?,'brouillon',?,?,?,?,?,?,?)"""),
                      (v["id"], v["kind"], v["title"], v["amount"], v["category"], json.dumps(v["payload"], ensure_ascii=False),
                       v["by"], v["now"], v.get("mandate_id")))

    def val_get(self, vid):
        return self._load(self._one("SELECT * FROM validations WHERE id=?", (vid,)))

    def val_list(self, user=None, statuses=None):
        where, p = [], []
        if user:
            where.append("requested_by=?"); p.append(user)
        if statuses:
            where.append("status IN (%s)" % ",".join("?" * len(statuses))); p += list(statuses)
        sql = "SELECT * FROM validations" + (" WHERE " + " AND ".join(where) if where else "") + \
              " ORDER BY COALESCE(submitted_at, created_at) DESC"
        return [self._load(r) for r in self._rows(sql, tuple(p))]

    def val_pending(self):
        return self._one("SELECT COUNT(*) AS n FROM validations WHERE status='en_attente'")["n"]

    def val_target_busy(self, target):
        return self._one("SELECT id FROM validations WHERE status IN ('brouillon','en_attente') AND target_id=?", (target,)) is not None

    def val_set_target(self, vid, target):
        with self._tx() as c:
            c.execute(self.Q("UPDATE validations SET target_id=? WHERE id=?"), (target, vid))

    def val_draft_delete(self, vid, user):
        with self._tx() as c:
            return c.execute(self.Q("DELETE FROM validations WHERE id=? AND requested_by=? AND status='brouillon'"), (vid, user)).rowcount == 1

    def val_submit(self, vid, user, now, users, title, body):
        with self._tx() as c:
            n = c.execute(self.Q("UPDATE validations SET status='en_attente', submitted_at=? WHERE id=? AND requested_by=? AND status='brouillon'"),
                          (now, vid, user)).rowcount
            if n != 1:
                return False
            self._notify(c, users, "validation_demande", title, body, "validation", vid, now)
            return True

    def _apply_ops(self, c, ops, by):
        """Écritures sur les données (création / modification / suppression), dans la transaction en cours."""
        q = self.Q
        for op in ops:
            if op[0] == "create":
                c.execute(q("INSERT INTO records (collection,id,data,updated_by) VALUES (?,?,?,?)"), (op[1], op[2], self.jv(op[3]), by))
            elif op[0] == "update":
                if c.execute(q("UPDATE records SET data=?, updated_by=?, updated_at=CURRENT_TIMESTAMP WHERE collection=? AND id=?"),
                             (self.jv(op[3]), by, op[1], op[2])).rowcount != 1:
                    raise LookupError(op[2])
            elif op[0] == "delete":
                if c.execute(q("DELETE FROM records WHERE collection=? AND id=?"), (op[1], op[2])).rowcount != 1:
                    raise LookupError(op[2])

    # --- reçus de paiement (numérotation continue, non modifiables ; seule l'annulation motivée est possible)
    def _next_number(self, c, year, prefix="receipt"):
        q, name = self.Q, f"{prefix}:{year}"
        c.execute(q("INSERT INTO counters (name,value) VALUES (?,0) ON CONFLICT (name) DO NOTHING"), (name,))
        c.execute(q("UPDATE counters SET value=value+1 WHERE name=?"), (name,))
        return c.execute(q("SELECT value FROM counters WHERE name=?"), (name,)).fetchone()["value"]

    def receipt_issue(self, specs, by, now):
        """Émet un ou plusieurs reçus avec leurs écritures (membre, recette) : tout ou rien."""
        out, q = [], self.Q
        with self._tx() as c:
            for sp in specs:
                if sp.get("request_id"):  # double clic / renvoi : on rend le reçu déjà émis
                    ex = c.execute(q("SELECT * FROM receipts WHERE request_id=?"), (sp["request_id"],)).fetchone()
                    if ex:
                        out.append(dict(ex))
                        continue
                year = datetime.fromtimestamp(now, timezone.utc).year
                number = f"REC-{year}-{self._next_number(c, year):04d}"
                c.execute(q("""INSERT INTO receipts (id,number,request_id,kind,member_id,payer,phone,amount,mode,period,label,pay_date,
                               issued_by,issued_at,status,finance_id,due_after,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'valide',?,?,?)"""),
                          (sp["id"], number, sp.get("request_id"), sp["kind"], sp.get("member_id"), sp["payer"], sp.get("phone", ""), sp["amount"],
                           sp["mode"], sp.get("period", ""), sp["label"], sp["pay_date"], by, now, sp["finance_id"], sp.get("due_after"), sp.get("notes", "")))
                self._apply_ops(c, sp["ops"](number), by)
                out.append(dict(c.execute(q("SELECT * FROM receipts WHERE id=?"), (sp["id"],)).fetchone()))
        return out

    def receipt_by_request(self, rq):
        return self._rows("SELECT * FROM receipts WHERE request_id=? OR request_id=? ORDER BY number", (rq, f"{rq}:c"))

    def receipt_list(self, limit=500):
        return self._rows("SELECT * FROM receipts ORDER BY issued_at DESC, number DESC LIMIT ?", (limit,))

    def receipt_cotisations(self, member_id=None):
        """Les reçus de cotisation (valides ET annulés : un reçu annulé garde la trace du tarif de l'époque), du plus ancien au plus récent."""
        return self._rows("SELECT member_id, period, amount, due_after, pay_date, status FROM receipts "
                          "WHERE kind='cotisation' AND member_id IS NOT NULL" + (" AND member_id=?" if member_id else "") + " ORDER BY issued_at ASC, number ASC",
                          (member_id,) if member_id else ())

    def receipt_search(self, kind="", status="", date_from="", date_to="", q="", limit=50, offset=0):
        """Une page de reçus, filtrés en SQL (plus récents d'abord) + le nombre total qui correspond aux filtres."""
        where, p = ["1=1"], []
        for col, op, val in (("kind", "=", kind), ("status", "=", status), ("pay_date", ">=", date_from), ("pay_date", "<=", date_to)):
            if val:
                where.append(f"{col}{op}?")
                p.append(val)
        if q:
            like = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(LOWER(number) LIKE ? ESCAPE '\\' OR LOWER(payer) LIKE ? ESCAPE '\\' OR LOWER(label) LIKE ? ESCAPE '\\')")
            p += [like, like, like]
        w = " AND ".join(where)
        total = int(self._one(f"SELECT COUNT(*) AS n FROM receipts WHERE {w}", tuple(p))["n"])
        rows = self._rows(f"SELECT * FROM receipts WHERE {w} ORDER BY issued_at DESC, number DESC LIMIT ? OFFSET ?", tuple(p) + (int(limit), int(offset)))
        return rows, total

    def receipt_totals(self, year):
        """Totaux sur TOUS les reçus (jamais sur une page) : encaissé de l'année par nature, et nombre de reçus par nature et statut."""
        paid = self._rows("SELECT kind, COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total FROM receipts WHERE status='valide' AND pay_date>=? AND pay_date<=? GROUP BY kind",
                          (f"{year}-01-01", f"{year}-12-31"))
        every = self._rows("SELECT kind, status, COUNT(*) AS n FROM receipts GROUP BY kind, status")
        return paid, every

    def receipt_get(self, rid):
        return self._one("SELECT * FROM receipts WHERE id=?", (rid,))

    def receipt_cancel(self, rid, by, now, reason, ops, notes):
        with self._tx() as c:
            if c.execute(self.Q("UPDATE receipts SET status='annule', cancelled_by=?, cancelled_at=?, cancel_reason=? WHERE id=? AND status='valide'"),
                         (by, now, reason, rid)).rowcount != 1:
                return "done"
            self._apply_ops(c, ops, by)
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "receipt", rid, now)
            return "ok"

    def val_decide(self, vid, status, by, now, reason, via, ops, target, notes):
        """Décision + exécution de l'opération + notifications : tout ou rien. Une demande ne se traite qu'une fois."""
        with self._tx() as c:
            q = self.Q
            n = c.execute(q("""UPDATE validations SET status=?, decided_by=?, decided_at=?, reason=?, via_delegation=?
                               WHERE id=? AND status='en_attente'"""), (status, by, now, reason, via, vid)).rowcount
            if n != 1:
                return "done"
            self._apply_ops(c, ops, by)
            if target:
                c.execute(q("UPDATE validations SET target_id=? WHERE id=?"), (target, vid))
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "validation", vid, now)
            return "ok"

    # --- coffre des accès (mots de passe chiffrés)
    def vault_list(self):
        return self._rows("SELECT id,platform,label,login,url,recovery,created_by,created_at,updated_by,updated_at,"
                          "(notes_enc IS NOT NULL AND notes_enc <> '') AS has_notes FROM vault ORDER BY platform, label")

    def vault_get(self, vid):
        return self._one("SELECT * FROM vault WHERE id=?", (vid,))

    def vault_add(self, v):
        with self._tx() as c:
            c.execute(self.Q("""INSERT INTO vault (id,platform,label,login,url,recovery,secret_enc,notes_enc,created_by,created_at,updated_by,updated_at)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"""),
                      (v["id"], v["platform"], v["label"], v["login"], v["url"], v["recovery"], v["secret_enc"], v["notes_enc"],
                       v["by"], v["now"], v["by"], v["now"]))

    def vault_update(self, v):
        with self._tx() as c:
            return c.execute(self.Q("""UPDATE vault SET platform=?, label=?, login=?, url=?, recovery=?, secret_enc=?, notes_enc=?,
                                       updated_by=?, updated_at=? WHERE id=?"""),
                             (v["platform"], v["label"], v["login"], v["url"], v["recovery"], v["secret_enc"], v["notes_enc"],
                              v["by"], v["now"], v["id"])).rowcount == 1

    def vault_delete(self, vid):
        with self._tx() as c:
            return c.execute(self.Q("DELETE FROM vault WHERE id=?"), (vid,)).rowcount == 1

    # --- partenaires : photos, sollicitations, contributions (liées aux finances), historique
    def photo_get(self, pid):
        return self._one("SELECT * FROM partner_photos WHERE partner_id=?", (pid,))

    def photo_versions(self):
        return {r["partner_id"]: r["v"] for r in self._rows("SELECT partner_id, v FROM partner_photos")}

    def photo_put(self, pid, mime, b64, v, by, now):
        with self._tx() as c:
            c.execute(self.Q("DELETE FROM partner_photos WHERE partner_id=?"), (pid,))
            c.execute(self.Q("INSERT INTO partner_photos (partner_id,mime,b64,v,updated_by,updated_at) VALUES (?,?,?,?,?,?)"), (pid, mime, b64, v, by, now))

    def photo_delete(self, pid):
        with self._tx() as c:
            return c.execute(self.Q("DELETE FROM partner_photos WHERE partner_id=?"), (pid,)).rowcount == 1

    def _event(self, c, sid, pid, by, now, kind, detail, amount=None):
        c.execute(self.Q("INSERT INTO sol_events (id,solicitation_id,partner_id,at,by_user,kind,detail,amount) VALUES (?,?,?,?,?,?,?,?)"),
                  (f"{time.time_ns():020d}{uuid.uuid4().hex[:4]}", sid, pid, now, by, kind, detail, amount))

    def _sol_refresh(self, c, sid, by, now):
        """Le statut « partiellement / entièrement payée » suit les contributions réellement encaissées."""
        q = self.Q
        s = c.execute(q("SELECT * FROM solicitations WHERE id=?"), (sid,)).fetchone()
        if not s:
            return
        got = c.execute(q("SELECT COALESCE(SUM(amount),0) AS t FROM contributions WHERE solicitation_id=? AND status='valide'"), (sid,)).fetchone()["t"]
        target = s["amount_promised"] or s["amount_requested"]
        if got > 0:
            new = "payee" if got >= target else "partielle"
        elif s["status"] in ("partielle", "payee"):
            new = "engagement" if s["amount_promised"] > 0 else "acceptee"
        else:
            new = s["status"]
        if new != s["status"]:
            c.execute(q("UPDATE solicitations SET status=?, updated_by=?, updated_at=? WHERE id=?"), (new, by, now, sid))
            self._event(c, sid, s["partner_id"], by, now, "statut", f"{s['status']} → {new} (automatique, selon les paiements)")

    SOL_SQL = ("SELECT s.*, COALESCE((SELECT SUM(c.amount) FROM contributions c WHERE c.solicitation_id=s.id AND c.status='valide'),0) AS collected "
               "FROM solicitations s")

    def sol_list(self, pid=None):
        return self._rows(self.SOL_SQL + (" WHERE s.partner_id=?" if pid else "") + " ORDER BY s.sent_date DESC, s.created_at DESC", (pid,) if pid else ())

    def sol_get(self, sid):
        return self._one(self.SOL_SQL + " WHERE s.id=?", (sid,))

    def sol_create(self, s, by, now):
        with self._tx() as c:
            c.execute(self.Q("""INSERT INTO solicitations (id,partner_id,sent_date,motif,amount_requested,amount_promised,status,response_date,response_note,
                                created_by,created_at,updated_by,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)"""),
                      (s["id"], s["partner_id"], s["sent_date"], s["motif"], s["amount_requested"], s["amount_promised"], s["status"], s["response_date"],
                       s["response_note"], by, now, by, now))
            self._event(c, s["id"], s["partner_id"], by, now, "creation", f"Sollicitation envoyée le {s['sent_date']} : {s['motif']}", s["amount_requested"])
            if s["amount_promised"] > 0:
                self._event(c, s["id"], s["partner_id"], by, now, "promesse", f"Montant promis : {int(s['amount_promised'])}", s["amount_promised"])

    def sol_apply(self, sid, new, events, by, now):
        with self._tx() as c:
            c.execute(self.Q("""UPDATE solicitations SET sent_date=?, motif=?, amount_requested=?, amount_promised=?, status=?, response_date=?, response_note=?,
                                updated_by=?, updated_at=? WHERE id=?"""),
                      (new["sent_date"], new["motif"], new["amount_requested"], new["amount_promised"], new["status"], new["response_date"],
                       new["response_note"], by, now, sid))
            for kind, detail, amount in events:
                self._event(c, sid, new["partner_id"], by, now, kind, detail, amount)
            self._sol_refresh(c, sid, by, now)

    def sol_delete(self, sid):
        with self._tx() as c:
            c.execute(self.Q("DELETE FROM sol_events WHERE solicitation_id=?"), (sid,))
            return c.execute(self.Q("DELETE FROM solicitations WHERE id=?"), (sid,)).rowcount == 1

    def ctb_list(self, pid=None):
        return self._rows("SELECT * FROM contributions" + (" WHERE partner_id=?" if pid else "") + " ORDER BY received_date DESC, number DESC", (pid,) if pid else ())

    def ctb_get(self, cid):
        return self._one("SELECT * FROM contributions WHERE id=?", (cid,))

    def ctb_by_request(self, rq):
        return self._one("SELECT * FROM contributions WHERE request_id=?", (rq,))

    def ctb_count(self):
        return self._one("SELECT COUNT(*) AS n FROM contributions")["n"]

    def partner_has_ctb(self, pid):
        return self._one("SELECT id FROM contributions WHERE partner_id=?", (pid,)) is not None

    def partner_purge(self, pid):
        with self._tx() as c:
            for t in ("sol_events", "solicitations", "partner_photos"):
                c.execute(self.Q(f"DELETE FROM {t} WHERE partner_id=?"), (pid,))

    def events(self, pid, limit=400):
        return self._rows("SELECT * FROM sol_events WHERE partner_id=? ORDER BY id DESC LIMIT ?", (pid, limit))

    def _ctb_insert(self, c, sp, by, now):
        q = self.Q
        number = f"CTB-{datetime.fromtimestamp(now, timezone.utc).year}-{self._next_number(c, datetime.fromtimestamp(now, timezone.utc).year, 'ctb'):04d}"
        c.execute(q("""INSERT INTO contributions (id,number,request_id,partner_id,solicitation_id,amount,received_date,motif,mode,notes,status,finance_id,
                       recorded_by,recorded_at,replaces) VALUES (?,?,?,?,?,?,?,?,?,?,'valide',?,?,?,?)"""),
                  (sp["id"], number, sp.get("request_id"), sp["partner_id"], sp.get("solicitation_id"), sp["amount"], sp["received_date"], sp["motif"],
                   sp["mode"], sp.get("notes", ""), sp["finance_id"], by, now, sp.get("replaces")))
        self._apply_ops(c, sp["ops"](number), by)
        self._event(c, sp.get("solicitation_id"), sp["partner_id"], by, now, "paiement", sp["detail"](number), sp["amount"])
        if sp.get("solicitation_id"):
            self._sol_refresh(c, sp["solicitation_id"], by, now)
        for users, kind, title, body in sp["notes_fn"](number):
            self._notify(c, users, kind, title, body, "contribution", sp["id"], now)
        return number

    def _ctb_cancel_in(self, c, cid, by, now, reason, ops):
        q = self.Q
        row = c.execute(q("SELECT * FROM contributions WHERE id=? AND status='valide'"), (cid,)).fetchone()
        if not row:
            return None
        c.execute(q("UPDATE contributions SET status='annule', cancelled_by=?, cancelled_at=?, cancel_reason=? WHERE id=?"), (by, now, reason, cid))
        self._apply_ops(c, ops, by)
        self._event(c, row["solicitation_id"], row["partner_id"], by, now, "annulation_paiement", f"Contribution {row['number']} annulée : {reason}", row["amount"])
        return dict(row)

    def ctb_record(self, sp, by, now):
        with self._tx() as c:
            if sp.get("request_id"):
                ex = c.execute(self.Q("SELECT * FROM contributions WHERE request_id=?"), (sp["request_id"],)).fetchone()
                if ex:
                    return dict(ex)
            self._ctb_insert(c, sp, by, now)
            return dict(c.execute(self.Q("SELECT * FROM contributions WHERE id=?"), (sp["id"],)).fetchone())

    def ctb_cancel(self, cid, by, now, reason, ops, notes):
        with self._tx() as c:
            row = self._ctb_cancel_in(c, cid, by, now, reason, ops)
            if not row:
                return "done"
            if row["solicitation_id"]:
                self._sol_refresh(c, row["solicitation_id"], by, now)
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "contribution", cid, now)
            return "ok"

    def ctb_correct(self, old_id, sp, by, now, reason, cancel_ops, notes):
        """Correction = annulation de l'ancienne contribution + nouvelle contribution, en une seule transaction (traçabilité complète)."""
        with self._tx() as c:
            old = self._ctb_cancel_in(c, old_id, by, now, f"Correction : {reason}", cancel_ops)
            if not old:
                return None
            self._ctb_insert(c, {**sp, "replaces": old_id}, by, now)
            if old["solicitation_id"] and old["solicitation_id"] != sp.get("solicitation_id"):
                self._sol_refresh(c, old["solicitation_id"], by, now)
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "contribution", sp["id"], now)
            return dict(c.execute(self.Q("SELECT * FROM contributions WHERE id=?"), (sp["id"],)).fetchone())

    # --- délégations temporaires
    def deleg_create(self, d):
        with self._tx() as c:
            c.execute(self.Q("INSERT INTO delegations (id,delegate,starts_at,ends_at,reason,created_by,created_at) VALUES (?,?,?,?,?,?,?)"),
                      (d["id"], d["delegate"], d["starts_at"], d["ends_at"], d["reason"], d["by"], d["starts_at"]))
            self._notify(c, [d["delegate"]], "delegation", "Délégation de validation",
                         f"Vous pouvez valider les demandes de la trésorerie jusqu'au {d['until_txt']}. Motif : {d['reason']}", "delegation", d["id"], d["starts_at"])

    def deleg_list(self):
        return self._rows("SELECT * FROM delegations ORDER BY created_at DESC LIMIT 50")

    def deleg_active(self, now, user=None):
        sql, p = "SELECT * FROM delegations WHERE revoked_at IS NULL AND starts_at<=? AND ends_at>=?", [now, now]
        if user:
            sql += " AND delegate=?"; p.append(user)
        return self._rows(sql, tuple(p))

    def deleg_revoke(self, did, by, now):
        with self._tx() as c:
            return c.execute(self.Q("UPDATE delegations SET revoked_at=?, revoked_by=? WHERE id=? AND revoked_at IS NULL"), (now, by, did)).rowcount == 1

    # --- commissions : le bureau complet organisé en commissions, avec bilans d'activité et requêtes de financement
    _CR = ("commission_id", "title", "activity_id", "period_start", "period_end", "summary", "results", "participants", "spent",
           "difficulties", "next_steps", "status", "created_by", "created_at", "updated_at", "submitted_at", "reviewed_by", "reviewed_at", "review_note")
    _CQ = ("commission_id", "title", "motif", "amount", "needed_date", "activity_id", "status", "created_by", "created_at", "updated_at",
           "submitted_at", "decided_by", "decided_at", "decision_note", "granted", "finance_id", "validation_id")

    def bulk_create(self, col, items, by):
        """Crée plusieurs lignes d'un coup : tout ou rien (import de membres)."""
        with self._tx() as c:
            self._apply_ops(c, [("create", col, rid, data) for rid, data in items], by)

    def com_list(self):
        return self._rows("SELECT * FROM commissions ORDER BY status, name")

    def com_get(self, cid):
        return self._one("SELECT * FROM commissions WHERE id=?", (cid,))

    def com_members(self, cid=None):
        return self._rows("SELECT * FROM commission_members" + (" WHERE commission_id=?" if cid else "") + " ORDER BY role DESC, username",
                          (cid,) if cid else ())

    def com_of_user(self, user):
        return self._rows("""SELECT m.commission_id AS id, m.role AS role, c.name AS name FROM commission_members m
                             JOIN commissions c ON c.id=m.commission_id WHERE m.username=? AND c.status='active' ORDER BY c.name""", (user,))

    def com_name_taken(self, name, except_id=""):
        return self._one("SELECT id FROM commissions WHERE LOWER(name)=LOWER(?) AND status='active' AND id<>?", (name, except_id)) is not None

    def com_save(self, cid, name, mission, members, by, now, notes, mandate_id=None, budget=None):
        """Crée ou modifie une commission et remplace sa liste de membres, avec les notifications : tout ou rien."""
        with self._tx() as c:
            q = self.Q
            if c.execute(q("SELECT 1 FROM commissions WHERE id=?"), (cid,)).fetchone():
                c.execute(q("UPDATE commissions SET name=?, mission=?, budget=?, updated_at=? WHERE id=?"), (name, mission, budget, now, cid))
            else:
                c.execute(q("INSERT INTO commissions (id,name,mission,status,created_by,created_at,updated_at,mandate_id,budget) VALUES (?,?,?,'active',?,?,?,?,?)"),
                          (cid, name, mission, by, now, now, mandate_id, budget))
            c.execute(q("DELETE FROM commission_members WHERE commission_id=?"), (cid,))
            for u, r in members.items():
                c.execute(q("INSERT INTO commission_members (commission_id,username,role,added_at) VALUES (?,?,?,?)"), (cid, u, r, now))
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "commission", cid, now)

    def com_set_status(self, cid, status, by, now, notes):
        with self._tx() as c:
            off = status != "active"
            n = c.execute(self.Q("UPDATE commissions SET status=?, closed_at=?, closed_by=?, updated_at=? WHERE id=?"),
                          (status, now if off else None, by if off else None, now, cid)).rowcount
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "commission", cid, now)
            return n == 1

    def com_remove_user(self, user):
        with self._tx() as c:
            c.execute(self.Q("DELETE FROM commission_members WHERE username=?"), (user,))

    def _cx_list(self, table, cid, statuses):
        where, p = [], []
        if cid:
            where.append("commission_id=?"); p.append(cid)
        if statuses:
            where.append("status IN (%s)" % ",".join("?" * len(statuses))); p += list(statuses)
        return self._rows(f"SELECT * FROM {table}" + (" WHERE " + " AND ".join(where) if where else "") +
                          " ORDER BY COALESCE(submitted_at, created_at) DESC", tuple(p))

    def _cx_save(self, table, cols, xid, d, cid, notes, now):
        """Crée ou met à jour une ligne (par identifiant) et enregistre les notifications dans la même transaction."""
        with self._tx() as c:
            q = self.Q
            ks = [k for k in cols if k in d]
            if c.execute(q(f"SELECT 1 FROM {table} WHERE id=?"), (xid,)).fetchone():
                if ks:
                    c.execute(q(f"UPDATE {table} SET " + ",".join(f"{k}=?" for k in ks) + " WHERE id=?"), tuple(d[k] for k in ks) + (xid,))
            else:
                c.execute(q(f"INSERT INTO {table} (id," + ",".join(ks) + ") VALUES (?," + ",".join("?" * len(ks)) + ")"), (xid,) + tuple(d[k] for k in ks))
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "commission", cid, now)

    def _cx_move(self, table, cols, xid, from_statuses, fields, cid, notes, now):
        """Changement d'état « seulement si l'élément est encore dans l'état attendu » : deux décisions simultanées ne peuvent pas passer."""
        with self._tx() as c:
            ks = [k for k in fields if k in cols]
            n = c.execute(self.Q(f"UPDATE {table} SET " + ",".join(f"{k}=?" for k in ks) + " WHERE id=? AND status IN (%s)" % ",".join("?" * len(from_statuses))),
                          tuple(fields[k] for k in ks) + (xid,) + tuple(from_statuses)).rowcount
            if n != 1:
                return False
            for users, kind, title, body in notes:
                self._notify(c, users, kind, title, body, "commission", cid, now)
            return True

    def cr_list(self, cid=None, statuses=None):
        return self._cx_list("commission_reports", cid, statuses)

    def cr_get(self, rid):
        return self._one("SELECT * FROM commission_reports WHERE id=?", (rid,))

    def cr_save(self, rid, d, cid, notes=(), now=0):
        self._cx_save("commission_reports", self._CR, rid, d, cid, notes, now)

    def cr_move(self, rid, from_statuses, fields, cid, notes, now):
        return self._cx_move("commission_reports", self._CR, rid, from_statuses, fields, cid, notes, now)

    def cr_delete(self, rid):
        with self._tx() as c:
            return c.execute(self.Q("DELETE FROM commission_reports WHERE id=? AND status='brouillon'"), (rid,)).rowcount == 1

    def cq_list(self, cid=None, statuses=None):
        return self._cx_list("commission_requests", cid, statuses)

    def cq_get(self, qid):
        return self._one("SELECT * FROM commission_requests WHERE id=?", (qid,))

    def cq_by_validation(self, vid):
        return self._one("SELECT * FROM commission_requests WHERE validation_id=?", (vid,))

    def cq_save(self, qid, d, cid, notes=(), now=0):
        self._cx_save("commission_requests", self._CQ, qid, d, cid, notes, now)

    def cq_move(self, qid, from_statuses, fields, cid, notes, now):
        return self._cx_move("commission_requests", self._CQ, qid, from_statuses, fields, cid, notes, now)

    def cq_delete(self, qid):
        with self._tx() as c:
            return c.execute(self.Q("DELETE FROM commission_requests WHERE id=? AND status='brouillon'"), (qid,)).rowcount == 1


class SqliteStore(GovMixin):
    """Mode local : un simple fichier, aucune installation."""

    BIG, NUM = "INTEGER", "REAL"

    def __init__(self, path):
        self.path = path

    @staticmethod
    def Q(sql):
        return sql

    @staticmethod
    def jv(data):
        return json.dumps(data, ensure_ascii=False)

    @contextmanager
    def _tx(self):
        c = self._c()
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def _c(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        return c

    def init(self, admin_name, admin_hash):
        with self._c() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
                role TEXT NOT NULL)""")
            if "display_name" not in [r["name"] for r in c.execute("PRAGMA table_info(users)")]:
                c.execute("ALTER TABLE users ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
            c.execute("""CREATE TABLE IF NOT EXISTS records (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT NOT NULL,
                id TEXT NOT NULL, data TEXT NOT NULL, updated_by TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE (collection, id))""")
            c.execute("""CREATE TABLE IF NOT EXISTS files (
                id TEXT PRIMARY KEY, module TEXT NOT NULL, ref_id TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL, mime TEXT, size INTEGER, mandat TEXT, note TEXT, uploaded_by TEXT,
                uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP, removed INTEGER NOT NULL DEFAULT 0,
                removed_by TEXT, data BLOB NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT DEFAULT CURRENT_TIMESTAMP,
                username TEXT, action TEXT NOT NULL, target TEXT, detail TEXT)""")
            c.execute("""CREATE TABLE IF NOT EXISTS sessions (
                sid TEXT PRIMARY KEY, username TEXT NOT NULL, created INTEGER NOT NULL, seen INTEGER NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS login_fail (
                id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, ip TEXT, username TEXT)""")
            if admin_hash and not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                c.execute("INSERT OR IGNORE INTO users (username,password_hash,role) VALUES (?,?, 'president')",
                          (admin_name, admin_hash))

    def user(self, name):
        with self._c() as c:
            r = c.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
        return dict(r) if r else None

    def users(self):
        with self._c() as c:
            return [dict(r) for r in c.execute("SELECT username, role, display_name FROM users ORDER BY username")]

    def add_user(self, name, h, role, display=""):
        with self._c() as c:
            return c.execute("INSERT OR IGNORE INTO users (username,password_hash,role,display_name) VALUES (?,?,?,?)",
                             (name, h, role, display)).rowcount > 0

    def set_display(self, name, display):
        with self._c() as c:
            return c.execute("UPDATE users SET display_name=? WHERE username=?", (display, name)).rowcount > 0

    def set_password(self, name, h):
        with self._c() as c:
            return c.execute("UPDATE users SET password_hash=? WHERE username=?", (h, name)).rowcount > 0

    def del_user(self, name):
        with self._c() as c:
            c.execute("DELETE FROM users WHERE username=?", (name,))

    def records(self):
        with self._c() as c:
            return [(r["collection"], r["id"], json.loads(r["data"]))
                    for r in c.execute("SELECT collection, id, data FROM records ORDER BY seq")]

    def col(self, collection):
        with self._c() as c:
            return [(r["id"], json.loads(r["data"])) for r in c.execute("SELECT id, data FROM records WHERE collection=? ORDER BY seq", (collection,))]

    def add(self, col, rid, data, by):
        with self._c() as c:
            c.execute("INSERT INTO records (collection,id,data,updated_by) VALUES (?,?,?,?)",
                      (col, rid, json.dumps(data, ensure_ascii=False), by))

    def update(self, col, rid, data, by):
        with self._c() as c:
            return c.execute("""UPDATE records SET data=?, updated_by=?, updated_at=CURRENT_TIMESTAMP
                                WHERE collection=? AND id=?""",
                             (json.dumps(data, ensure_ascii=False), by, col, rid)).rowcount > 0

    def delete(self, col, rid):
        with self._c() as c:
            c.execute("DELETE FROM records WHERE collection=? AND id=?", (col, rid))

    def file_add(self, m, data):
        with self._c() as c:
            c.execute("INSERT INTO files (id,module,ref_id,name,mime,size,mandat,note,uploaded_by,data) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (m["id"], m["module"], m["ref_id"], m["name"], m["mime"], m["size"], m["mandat"], m["note"], m["by"], data))

    def files(self, module=None, ref=None):
        q, p = "SELECT id, module, ref_id, name, mime, size, mandat, note, uploaded_by, uploaded_at FROM files WHERE removed=0", []
        if module:
            q += " AND module=?"; p.append(module)
        if ref is not None:
            q += " AND ref_id=?"; p.append(ref)
        with self._c() as c:
            return [dict(r) for r in c.execute(q + " ORDER BY uploaded_at DESC", p)]

    def file_get(self, fid):
        with self._c() as c:
            r = c.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
        return dict(r) if r else None

    def file_remove(self, fid, by):
        with self._c() as c:
            c.execute("UPDATE files SET removed=1, removed_by=? WHERE id=?", (by, fid))

    def file_counts(self):
        with self._c() as c:
            return {(r[0], r[1]): r[2] for r in c.execute("SELECT module, ref_id, COUNT(*) FROM files WHERE removed=0 GROUP BY 1,2")}

    def get(self, col, rid):
        with self._c() as c:
            r = c.execute("SELECT data FROM records WHERE collection=? AND id=?", (col, rid)).fetchone()
        return json.loads(r["data"]) if r else None

    def delete_partner_tx(self, pid):
        with self._c() as c:
            c.execute("DELETE FROM records WHERE collection='transactions' AND json_extract(data,'$.partenaire')=?", (pid,))

    def replace_all(self, rows, by, cols):
        with self._c() as c:  # une seule transaction ; seules les collections fournies sont remplacées
            c.executemany("DELETE FROM records WHERE collection=?", [(x,) for x in cols])
            c.executemany("""INSERT INTO records (collection,id,data,updated_by) VALUES (?,?,?,?)
                             ON CONFLICT (collection,id) DO UPDATE SET data=excluded.data""",
                          [(a, b, json.dumps(d, ensure_ascii=False), by) for a, b, d in rows])

    def recent(self, limit=40):
        with self._c() as c:
            return [(r["collection"], json.loads(r["data"]), r["updated_by"], str(r["updated_at"]).replace(" ", "T") + "Z")
                    for r in c.execute("""SELECT collection, data, updated_by, updated_at FROM records
                                          WHERE collection <> 'config' ORDER BY updated_at DESC, seq DESC LIMIT ?""", (limit,))]

    def audit_add(self, by, action, target, detail):
        with self._c() as c:
            c.execute("INSERT INTO audit (username,action,target,detail) VALUES (?,?,?,?)",
                      (by, action, target, detail))

    def audit_list(self, limit=1000):
        with self._c() as c:
            return [dict(r) for r in c.execute(
                "SELECT id, at, username, action, target, detail FROM audit ORDER BY id DESC LIMIT ?", (limit,))]

    # --- sessions (côté serveur : révocables)
    def session_create(self, sid, name, now):
        with self._c() as c:
            c.execute("INSERT INTO sessions (sid,username,created,seen) VALUES (?,?,?,?)", (sid, name, now, now))

    def session_get(self, sid):
        with self._c() as c:
            r = c.execute("""SELECT u.username, u.role, u.display_name, s.created, s.seen FROM sessions s
                             JOIN users u ON u.username = s.username WHERE s.sid=?""", (sid,)).fetchone()
        return dict(r) if r else None

    def session_touch(self, sid, now):
        with self._c() as c:
            c.execute("UPDATE sessions SET seen=? WHERE sid=?", (now, sid))

    def session_delete(self, sid):
        with self._c() as c:
            c.execute("DELETE FROM sessions WHERE sid=?", (sid,))

    def sessions_revoke(self, name, keep=None):
        with self._c() as c:
            c.execute("DELETE FROM sessions WHERE username=? AND sid <> ?", (name, keep or ""))

    def sessions_purge(self, created_before, seen_before):
        with self._c() as c:
            c.execute("DELETE FROM sessions WHERE created < ? OR seen < ?", (created_before, seen_before))

    # --- tentatives de connexion échouées
    def fail_add(self, ip, name, now):
        with self._c() as c:
            c.execute("INSERT INTO login_fail (at,ip,username) VALUES (?,?,?)", (now, ip, name))
            c.execute("DELETE FROM login_fail WHERE at < ?", (now - 86400,))

    def fail_stat(self, since, ip, name=None):
        q, p = "SELECT COUNT(*), MIN(at) FROM login_fail WHERE at > ? AND ip = ?", [since, ip]
        if name is not None:
            q += " AND username = ?"; p.append(name)
        with self._c() as c:
            n, first = c.execute(q, p).fetchone()
        return n, first

    def fail_clear(self, ip, name):
        with self._c() as c:
            c.execute("DELETE FROM login_fail WHERE ip=? AND username=?", (ip, name))

    def files_total(self):
        with self._c() as c:
            return c.execute("SELECT COALESCE(SUM(size),0) FROM files").fetchone()[0]

    def ping(self):
        with self._c() as c:
            c.execute("SELECT 1")


class PgStore(GovMixin):
    """Production : PostgreSQL externe, partagé par toutes les instances."""

    BIG, NUM = "BIGINT", "DOUBLE PRECISION"

    @staticmethod
    def Q(sql):
        return sql.replace("?", "%s")

    def jv(self, data):
        return self.Jsonb(data)

    @contextmanager
    def _tx(self):
        with self.pool.connection() as c, c.transaction():
            yield c

    def __init__(self, url):
        from psycopg.rows import dict_row
        from psycopg.types.json import Jsonb
        from psycopg_pool import ConnectionPool
        self.Jsonb = Jsonb
        self.pool = ConnectionPool(
            url, min_size=1, max_size=5,
            kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row},
            check=ConnectionPool.check_connection,  # reconnecte si la base s'est endormie
            open=False)

    def init(self, admin_name, admin_hash):
        self.pool.open(wait=True, timeout=30)
        with self.pool.connection() as c:
            c.execute("SELECT pg_advisory_lock(727001)")  # une seule instance initialise à la fois
            try:
                c.execute("""CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
                    role TEXT NOT NULL)""")
                c.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS display_name TEXT NOT NULL DEFAULT ''")
                c.execute("""CREATE TABLE IF NOT EXISTS records (
                    collection TEXT NOT NULL, id TEXT NOT NULL, data JSONB NOT NULL,
                    seq BIGSERIAL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_by TEXT, PRIMARY KEY (collection, id))""")
                c.execute("CREATE INDEX IF NOT EXISTS records_seq_idx ON records (seq)")
                c.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check")
                c.execute("""CREATE TABLE IF NOT EXISTS files (
                    id TEXT PRIMARY KEY, module TEXT NOT NULL, ref_id TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL, mime TEXT, size INTEGER, mandat TEXT, note TEXT, uploaded_by TEXT,
                    uploaded_at TIMESTAMPTZ DEFAULT now(), removed INTEGER NOT NULL DEFAULT 0,
                    removed_by TEXT, data BYTEA NOT NULL)""")
                c.execute("""CREATE TABLE IF NOT EXISTS audit (
                    id BIGSERIAL PRIMARY KEY, at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    username TEXT, action TEXT NOT NULL, target TEXT, detail TEXT)""")
                c.execute("""CREATE TABLE IF NOT EXISTS sessions (
                    sid TEXT PRIMARY KEY, username TEXT NOT NULL, created BIGINT NOT NULL, seen BIGINT NOT NULL)""")
                c.execute("""CREATE TABLE IF NOT EXISTS login_fail (
                    id BIGSERIAL PRIMARY KEY, at BIGINT NOT NULL, ip TEXT, username TEXT)""")
                c.execute("CREATE INDEX IF NOT EXISTS login_fail_idx ON login_fail (ip, at)")
                if admin_hash and not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                    c.execute("INSERT INTO users (username,password_hash,role) VALUES (%s,%s,'president') ON CONFLICT DO NOTHING",
                              (admin_name, admin_hash))
            finally:
                c.execute("SELECT pg_advisory_unlock(727001)")

    def user(self, name):
        with self.pool.connection() as c:
            return c.execute("SELECT * FROM users WHERE username=%s", (name,)).fetchone()

    def users(self):
        with self.pool.connection() as c:
            return c.execute("SELECT username, role, display_name FROM users ORDER BY username").fetchall()

    def add_user(self, name, h, role, display=""):
        with self.pool.connection() as c:
            return c.execute("INSERT INTO users (username,password_hash,role,display_name) VALUES (%s,%s,%s,%s) "
                             "ON CONFLICT DO NOTHING RETURNING username", (name, h, role, display)).fetchone() is not None

    def set_display(self, name, display):
        with self.pool.connection() as c:
            return c.execute("UPDATE users SET display_name=%s WHERE username=%s RETURNING username",
                             (display, name)).fetchone() is not None

    def set_password(self, name, h):
        with self.pool.connection() as c:
            return c.execute("UPDATE users SET password_hash=%s WHERE username=%s RETURNING username",
                             (h, name)).fetchone() is not None

    def del_user(self, name):
        with self.pool.connection() as c:
            c.execute("DELETE FROM users WHERE username=%s", (name,))

    def records(self):
        with self.pool.connection() as c:
            return [(r["collection"], r["id"], r["data"])
                    for r in c.execute("SELECT collection, id, data FROM records ORDER BY seq")]

    def col(self, collection):
        with self.pool.connection() as c:
            return [(r["id"], r["data"]) for r in c.execute("SELECT id, data FROM records WHERE collection=%s ORDER BY seq", (collection,))]

    def add(self, col, rid, data, by):
        with self.pool.connection() as c:
            c.execute("INSERT INTO records (collection,id,data,updated_by) VALUES (%s,%s,%s,%s)",
                      (col, rid, self.Jsonb(data), by))

    def update(self, col, rid, data, by):
        with self.pool.connection() as c:
            return c.execute("""UPDATE records SET data=%s, updated_at=now(), updated_by=%s
                                WHERE collection=%s AND id=%s RETURNING id""",
                             (self.Jsonb(data), by, col, rid)).fetchone() is not None

    def delete(self, col, rid):
        with self.pool.connection() as c:
            c.execute("DELETE FROM records WHERE collection=%s AND id=%s", (col, rid))

    def file_add(self, m, data):
        with self.pool.connection() as c:
            c.execute("INSERT INTO files (id,module,ref_id,name,mime,size,mandat,note,uploaded_by,data) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                      (m["id"], m["module"], m["ref_id"], m["name"], m["mime"], m["size"], m["mandat"], m["note"], m["by"], data))

    def files(self, module=None, ref=None):
        q, p = "SELECT id, module, ref_id, name, mime, size, mandat, note, uploaded_by, uploaded_at FROM files WHERE removed=0", []
        if module:
            q += " AND module=%s"; p.append(module)
        if ref is not None:
            q += " AND ref_id=%s"; p.append(ref)
        with self.pool.connection() as c:
            return c.execute(q + " ORDER BY uploaded_at DESC", p).fetchall()

    def file_get(self, fid):
        with self.pool.connection() as c:
            return c.execute("SELECT * FROM files WHERE id=%s", (fid,)).fetchone()

    def file_remove(self, fid, by):
        with self.pool.connection() as c:
            c.execute("UPDATE files SET removed=1, removed_by=%s WHERE id=%s", (by, fid))

    def file_counts(self):
        with self.pool.connection() as c:
            return {(r["module"], r["ref_id"]): r["n"] for r in c.execute("SELECT module, ref_id, COUNT(*) AS n FROM files WHERE removed=0 GROUP BY 1,2")}

    def get(self, col, rid):
        with self.pool.connection() as c:
            r = c.execute("SELECT data FROM records WHERE collection=%s AND id=%s", (col, rid)).fetchone()
        return r["data"] if r else None

    def delete_partner_tx(self, pid):
        with self.pool.connection() as c:
            c.execute("DELETE FROM records WHERE collection='transactions' AND data->>'partenaire'=%s", (pid,))

    def replace_all(self, rows, by, cols):
        with self.pool.connection() as c, c.transaction():
            c.execute("DELETE FROM records WHERE collection = ANY(%s)", (list(cols),))
            with c.cursor() as cur:
                cur.executemany("""INSERT INTO records (collection,id,data,updated_by) VALUES (%s,%s,%s,%s)
                                   ON CONFLICT (collection,id) DO UPDATE SET data=EXCLUDED.data""",
                                [(a, b, self.Jsonb(d), by) for a, b, d in rows])

    def recent(self, limit=40):
        with self.pool.connection() as c:
            return [(r["collection"], r["data"], r["updated_by"], r["updated_at"].isoformat())
                    for r in c.execute("""SELECT collection, data, updated_by, updated_at FROM records
                                          WHERE collection <> 'config' ORDER BY updated_at DESC, seq DESC LIMIT %s""", (limit,)).fetchall()]

    def audit_add(self, by, action, target, detail):
        with self.pool.connection() as c:
            c.execute("INSERT INTO audit (username,action,target,detail) VALUES (%s,%s,%s,%s)",
                      (by, action, target, detail))

    def audit_list(self, limit=1000):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT id, at, username, action, target, detail FROM audit ORDER BY id DESC LIMIT %s",
                (limit,)).fetchall()

    # --- sessions (côté serveur : révocables)
    def session_create(self, sid, name, now):
        with self.pool.connection() as c:
            c.execute("INSERT INTO sessions (sid,username,created,seen) VALUES (%s,%s,%s,%s)", (sid, name, now, now))

    def session_get(self, sid):
        with self.pool.connection() as c:
            return c.execute("""SELECT u.username, u.role, u.display_name, s.created, s.seen FROM sessions s
                                JOIN users u ON u.username = s.username WHERE s.sid=%s""", (sid,)).fetchone()

    def session_touch(self, sid, now):
        with self.pool.connection() as c:
            c.execute("UPDATE sessions SET seen=%s WHERE sid=%s", (now, sid))

    def session_delete(self, sid):
        with self.pool.connection() as c:
            c.execute("DELETE FROM sessions WHERE sid=%s", (sid,))

    def sessions_revoke(self, name, keep=None):
        with self.pool.connection() as c:
            c.execute("DELETE FROM sessions WHERE username=%s AND sid <> %s", (name, keep or ""))

    def sessions_purge(self, created_before, seen_before):
        with self.pool.connection() as c:
            c.execute("DELETE FROM sessions WHERE created < %s OR seen < %s", (created_before, seen_before))

    # --- tentatives de connexion échouées
    def fail_add(self, ip, name, now):
        with self.pool.connection() as c:
            c.execute("INSERT INTO login_fail (at,ip,username) VALUES (%s,%s,%s)", (now, ip, name))
            c.execute("DELETE FROM login_fail WHERE at < %s", (now - 86400,))

    def fail_stat(self, since, ip, name=None):
        q, p = "SELECT COUNT(*) AS n, MIN(at) AS first FROM login_fail WHERE at > %s AND ip = %s", [since, ip]
        if name is not None:
            q += " AND username = %s"; p.append(name)
        with self.pool.connection() as c:
            r = c.execute(q, p).fetchone()
        return r["n"], r["first"]

    def fail_clear(self, ip, name):
        with self.pool.connection() as c:
            c.execute("DELETE FROM login_fail WHERE ip=%s AND username=%s", (ip, name))

    def files_total(self):
        with self.pool.connection() as c:
            return int(c.execute("SELECT COALESCE(SUM(size),0) AS t FROM files").fetchone()["t"])

    def ping(self):
        with self.pool.connection() as c:
            c.execute("SELECT 1")


def secret_key():
    s = os.environ.get("SECRET_KEY")
    if s:
        return s
    if not LOCAL:
        raise RuntimeError("SECRET_KEY est obligatoire en production (identique sur toutes les instances).")
    path = os.path.join(BASE, ".secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


store = SqliteStore(os.environ.get("LOCAL_DB", os.path.join(BASE, "adepharm-local.db"))) if LOCAL \
    else PgStore(DATABASE_URL)

ADMIN_NAME = os.environ.get("ADMIN_USERNAME", "admin").strip().lower()
ADMIN_PW = os.environ.get("ADMIN_PASSWORD") or ("admin1234" if LOCAL else None)
store.init(ADMIN_NAME, generate_password_hash(ADMIN_PW) if ADMIN_PW else None)
store.gov_init()

_reset2fa = os.environ.get("RESET_2FA_USER", "").strip().lower()
if _reset2fa:  # procédure d'urgence (voir RESTAURATION.md) : à retirer des variables juste après la reconnexion
    store.delete("config", "2fa:" + _reset2fa)
    store.sessions_revoke(_reset2fa)
    try:
        store.audit_add(_reset2fa, "Double authentification réinitialisée (procédure d'urgence)", _reset2fa, "variable RESET_2FA_USER")
    except Exception:
        pass
    logging.getLogger("adepharm").warning("RESET_2FA_USER=%s : double authentification réinitialisée. RETIREZ cette variable.", _reset2fa)

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config.update(
    SECRET_KEY=secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0" if LOCAL else "1") == "1",  # sécurisé par défaut en ligne
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
    SEND_FILE_MAX_AGE_DEFAULT=0,
)


if os.environ.get("TRUST_PROXY", "0" if LOCAL else "1") == "1":  # Render place un relais devant l'application
    hops = int(os.environ.get("TRUST_PROXY_HOPS", "1"))
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)
if not LOCAL and (not ADMIN_PW or len(ADMIN_PW) < 10 or ADMIN_PW in ("mot-de-passe-solide", "change-me")):
    logging.getLogger("adepharm").warning("ADMIN_PASSWORD absent ou faible : choisissez un mot de passe long et unique.")
if not LOCAL and not os.environ.get("VAULT_KEY"):
    logging.getLogger("adepharm").warning("VAULT_KEY absente : le coffre des accès dépend de SECRET_KEY. Définissez VAULT_KEY et conservez-la hors de GitHub (voir CLES_A_CONSERVER.md).")


class ApiError(Exception):
    def __init__(self, msg, code=400, extra=None):
        self.msg, self.code, self.extra = msg, code, extra or {}


@app.errorhandler(ApiError)
def _api_error(e):
    return jsonify(error=e.msg, **e.extra), e.code


@app.errorhandler(413)
def _too_big(_):
    return jsonify(error="Fichier trop volumineux"), 413


# ================================================================== authentification
def current_session():
    """Session valide côté serveur (révoquée à la déconnexion, au changement de mot de passe, à la suppression du compte)."""
    sid = session.get("sid")
    if not sid:
        return None
    r, now = store.session_get(sid), int(time.time())
    if not r:
        return None
    if now - r["created"] > SESSION_ABS or now - r["seen"] > SESSION_IDLE:
        store.session_delete(sid)
        return None
    if now - r["seen"] > 60:
        store.session_touch(sid, now)
    return r


def need(role):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **k):
            row = current_session()  # compte et rôle relus à chaque requête
            if not row:
                raise ApiError("Non connecté", 401)
            if RANK[row["role"]] < RANK[role]:
                raise ApiError("Droits insuffisants", 403)
            if REQUIRE_2FA and row["role"] in TWOFA_ROLES and f.__name__ not in TWOFA_OPEN and not twofa_enabled(row["username"]):
                raise ApiError("Double authentification obligatoire pour votre rôle : activez-la pour continuer.", 403, {"need_2fa_setup": True})
            g.sid = session["sid"]
            g.user = {"username": row["username"], "role": row["role"], "display_name": row["display_name"] or ""}
            return f(*a, **k)
        wrapper._min_role = role  # lisible par les tests : la matrice « route × rôle » est vérifiée automatiquement
        return wrapper
    return deco


def body():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        raise ApiError("Requête invalide")
    return d


def label(col, d):
    """Texte court identifiant une ligne (1er champ renseigné) pour le journal d'audit."""
    for k in FIELDS.get(col, {}):
        if d.get(k):
            return str(d[k])[:80]
    return ""


def audit(action, target="", detail="", by=None):
    """Enregistre une action dans le journal d'audit. Ne doit jamais faire échouer la requête."""
    try:
        who = by or (g.user["username"] if getattr(g, "user", None) else "?")
        store.audit_add(who, action, str(target)[:120], str(detail)[:300])
    except Exception:
        app.logger.exception("audit: écriture impossible")


def check_pw(p, username=""):
    if not isinstance(p, str) or len(p) < 8:
        raise ApiError("8 caractères minimum.")
    if len(p) > 128:
        raise ApiError("128 caractères maximum.")
    if not (re.search(r"[A-Za-z]", p) and re.search(r"\d", p)):
        raise ApiError("Le mot de passe doit contenir des lettres et des chiffres.")
    if p.lower() in COMMON_PW or (len(username) >= 3 and username.lower() in p.lower()):
        raise ApiError("Mot de passe trop facile à deviner : choisissez-en un autre.")


def client_ip():
    return (request.remote_addr or "?")[:64]


# ================================================================== mot de passe oublié (sans e-mail : le président remet un code à usage unique)
PWRESET_TTL, PWRESET_TRIES, PWRESET_ASK_GAP, PWRESET_IP_MAX = 30 * 60, 5, 10 * 60, 10


def pwreset_key(name):
    return "pwreset:" + name


def pwreset_hash(name, code):
    return hmac.new(app.config["SECRET_KEY"].encode(), f"{name}:{code}".encode(), hashlib.sha256).hexdigest()


def pwreset_norm(code):
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())


def pwreset_allow():
    """Au plus 10 demandes ou essais par heure et par adresse : pas de spam de notifications, pas de force brute sur les codes."""
    ip, now = "pw:" + client_ip(), int(time.time())  # clé distincte : ne gêne pas la limite de connexion
    n, _ = store.fail_stat(now - 3600, ip)
    if n >= PWRESET_IP_MAX:
        return False
    store.fail_add(ip, "pwreset", now)
    return True


def pwreset_put(name, rec, by):
    (store.update if store.get("config", pwreset_key(name)) is not None else store.add)("config", pwreset_key(name), rec, by)


def pwreset_state(name):
    rec, now = store.get("config", pwreset_key(name)), int(time.time())
    if not rec:
        return {"reset_requested": False, "reset_code_active": False, "reset_code_until": None}
    active = bool(rec.get("hash")) and now <= int(rec.get("expires") or 0) and int(rec.get("tries") or 0) < PWRESET_TRIES
    asked = int(rec.get("requested_at") or 0) > 0 and now - int(rec["requested_at"]) < 7 * 86400
    return {"reset_requested": asked, "reset_code_active": active, "reset_code_until": int(rec["expires"]) if active else None}


_rp_user, _rp_pw = os.environ.get("RESET_PASSWORD_USER", "").strip().lower(), os.environ.get("RESET_PASSWORD_NEW", "")
if _rp_user:  # procédure d'urgence (voir RESTAURATION.md) : président qui a oublié son mot de passe. À RETIRER des variables juste après la reconnexion.
    try:
        if not store.user(_rp_user):
            raise ValueError("compte introuvable")
        check_pw(_rp_pw, _rp_user)
        store.set_password(_rp_user, generate_password_hash(_rp_pw))
        store.sessions_revoke(_rp_user)
        store.delete("config", pwreset_key(_rp_user))
        try:
            store.audit_add(_rp_user, "Mot de passe réinitialisé (procédure d'urgence)", _rp_user, "variable RESET_PASSWORD_USER")
        except Exception:
            pass
        logging.getLogger("adepharm").warning("RESET_PASSWORD_USER=%s : mot de passe réinitialisé. RETIREZ les variables RESET_PASSWORD_USER et RESET_PASSWORD_NEW.", _rp_user)
    except Exception as _e:
        logging.getLogger("adepharm").error("RESET_PASSWORD_USER=%s : réinitialisation impossible (%s).", _rp_user, getattr(_e, "msg", _e))


# ================================================================== double authentification (TOTP, RFC 6238)
# Application d'authentification (Google Authenticator, Microsoft Authenticator, Aegis, FreeOTP…) : code à 6 chiffres, 30 s.
# Le secret est chiffré (AES-256-GCM, même clé que le coffre). 8 codes de secours à usage unique, conservés hachés.
TWOFA_ROLES = ("president", "tresorier")
REQUIRE_2FA = os.environ.get("REQUIRE_2FA", "0") == "1"  # 1 = obligatoire pour le président et le trésorier
TWOFA_OPEN = {"me", "twofa_status", "twofa_setup", "twofa_enable"}  # accessibles même quand elle est exigée mais pas encore activée
BACKUP_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sans I, L, O, 0, 1 (lisibles à la main)


def totp_at(secret_b32, step):
    mac = hmac.new(base64.b32decode(secret_b32), struct.pack(">Q", step), hashlib.sha1).digest()
    o = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[o:o + 4])[0] & 0x7fffffff) % 10**6:06d}"


def twofa_key(name):
    return "2fa:" + name


def twofa_get(name):
    return store.get("config", twofa_key(name))


def twofa_save(name, rec):
    (store.update if store.get("config", twofa_key(name)) else store.add)("config", twofa_key(name), rec, name)


def twofa_enabled(name):
    rec = twofa_get(name)
    return bool(rec and rec.get("enabled"))


def twofa_verify_totp(name, rec, code):
    """Accepte le code courant ±30 s ; un code déjà utilisé (ou plus ancien) est refusé : pas de rejeu."""
    secret = vault_open(rec["secret"], twofa_key(name), "totp")
    now_step, last, found = int(time.time() // 30), int(rec.get("last_step", 0)), None
    for off in (0, -1, 1):
        step = now_step + off
        if hmac.compare_digest(totp_at(secret, step), code) and step > last and found is None:
            found = step
    if found is None:
        return False
    rec["last_step"] = found
    twofa_save(name, rec)
    return True


def twofa_use_backup(name, rec, code):
    code = code.upper()
    for i, h in enumerate(rec.get("backup", [])):
        if check_password_hash(h, code):
            rec["backup"] = rec["backup"][:i] + rec["backup"][i + 1:]
            twofa_save(name, rec)
            audit("Code de secours utilisé", name, f"{len(rec['backup'])} restant(s)", by=name)
            return True
    return False


def twofa_check(name, rec, raw):
    c = str(raw or "").replace(" ", "").replace("-", "")
    if c.isdigit() and len(c) == 6:
        return twofa_verify_totp(name, rec, c)
    return len(c) == 10 and twofa_use_backup(name, rec, c)


def new_backup_codes():
    codes = ["".join(secrets.choice(BACKUP_ALPHABET) for _ in range(5)) + "-" + "".join(secrets.choice(BACKUP_ALPHABET) for _ in range(5))
             for _ in range(8)]
    return codes, [generate_password_hash(c.replace("-", "")) for c in codes]


def throttle():
    """Même limite que la connexion : 5 erreurs par 15 minutes (adresse + compte)."""
    n, _ = store.fail_stat(int(time.time()) - LOGIN_WINDOW, client_ip(), g.user["username"])
    if n >= LOGIN_MAX_USER_IP:
        raise ApiError("Trop de tentatives. Réessayez dans quelques minutes.", 429)


def throttle_fail():
    store.fail_add(client_ip(), g.user["username"], int(time.time()))


def reauth(d):
    """Action sensible : on redemande le mot de passe de connexion."""
    throttle()
    if not check_password_hash(store.user(g.user["username"])["password_hash"], str(d.get("password", ""))):
        throttle_fail()
        raise ApiError("Mot de passe incorrect.", 403)


@app.get("/api/2fa")
@need("lecteur")
def twofa_status():
    rec = twofa_get(g.user["username"]) or {}
    on = bool(rec.get("enabled"))
    return jsonify(enabled=on, codes_left=len(rec.get("backup", [])) if on else 0,
                   concerned=g.user["role"] in TWOFA_ROLES, required=REQUIRE_2FA and g.user["role"] in TWOFA_ROLES)


@app.post("/api/2fa/setup")
@need("lecteur")
def twofa_setup():
    name = g.user["username"]
    reauth(body())
    if twofa_enabled(name):
        raise ApiError("La double authentification est déjà active. Désactivez-la d'abord pour la reconfigurer.", 409)
    secret = base64.b32encode(os.urandom(20)).decode()  # 160 bits
    twofa_save(name, {"enabled": False, "secret": vault_seal(secret, twofa_key(name), "totp"), "last_step": 0, "backup": []})
    uri = f"otpauth://totp/{quote('ADEPHARM:' + name, safe=':')}?secret={secret}&issuer=ADEPHARM&algorithm=SHA1&digits=6&period=30"
    return jsonify(secret=" ".join(secret[i:i + 4] for i in range(0, len(secret), 4)), uri=uri)


@app.post("/api/2fa/enable")
@need("lecteur")
def twofa_enable():
    name, d = g.user["username"], body()
    rec = twofa_get(name)
    if not rec or not rec.get("secret") or rec.get("enabled"):
        raise ApiError("Aucune activation en cours : recommencez depuis le début.", 409)
    throttle()
    code = str(d.get("code", "")).replace(" ", "")
    if not (code.isdigit() and len(code) == 6 and twofa_verify_totp(name, rec, code)):
        throttle_fail()
        raise ApiError("Code incorrect. Vérifiez que l'heure de votre téléphone est automatique, puis réessayez avec le code affiché maintenant.", 400)
    codes, hashes = new_backup_codes()
    rec.update(enabled=True, backup=hashes)
    twofa_save(name, rec)
    store.sessions_revoke(name, keep=g.sid)  # les autres appareils devront se reconnecter avec un code
    audit("Double authentification activée", name)
    return jsonify(ok=True, codes=codes)


@app.post("/api/2fa/codes")
@need("lecteur")
def twofa_new_codes():
    name, d = g.user["username"], body()
    rec = twofa_get(name)
    if not rec or not rec.get("enabled"):
        raise ApiError("La double authentification n'est pas active.", 409)
    reauth(d)
    code = str(d.get("code", "")).replace(" ", "")
    if not (code.isdigit() and len(code) == 6 and twofa_verify_totp(name, rec, code)):
        throttle_fail()
        raise ApiError("Code incorrect ou déjà utilisé : attendez le code suivant (30 s).", 400)
    codes, hashes = new_backup_codes()
    rec["backup"] = hashes
    twofa_save(name, rec)
    audit("Codes de secours régénérés", name)
    return jsonify(ok=True, codes=codes)


@app.post("/api/2fa/disable")
@need("lecteur")
def twofa_disable():
    name, d = g.user["username"], body()
    if REQUIRE_2FA and g.user["role"] in TWOFA_ROLES:
        raise ApiError("La double authentification est obligatoire pour votre rôle : elle ne peut pas être désactivée.", 403)
    rec = twofa_get(name)
    if not rec:
        return jsonify(ok=True)
    reauth(d)
    if rec.get("enabled") and not twofa_check(name, rec, d.get("code")):
        throttle_fail()
        raise ApiError("Code incorrect ou déjà utilisé.", 400)
    store.delete("config", twofa_key(name))
    store.sessions_revoke(name, keep=g.sid)
    audit("Double authentification désactivée", name)
    return jsonify(ok=True)


@app.post("/api/users/<name>/2fa/reset")
@need("president")
def twofa_reset_user(name):
    """Téléphone perdu : le président réinitialise la double authentification d'un autre compte (il la réactivera à sa prochaine connexion)."""
    if name == g.user["username"]:
        raise ApiError("Pour votre propre compte, utilisez un code de secours. Si vous les avez perdus, voir RESTAURATION.md (procédure d'urgence).", 400)
    if not store.user(name):
        raise ApiError("Utilisateur introuvable", 404)
    reauth(body())
    store.delete("config", twofa_key(name))
    store.sessions_revoke(name)
    audit("Double authentification réinitialisée", name)
    return jsonify(ok=True)


# ================================================================== alertes sur le téléphone (Web Push : RFC 8030, 8291, 8292)
# Une alerte s'affiche sur le téléphone même application fermée. Elle ne contient QUE le titre (jamais de montant :
# un écran verrouillé se lit par-dessus l'épaule). Le détail se lit dans l'application, après connexion.
PUSH_ENABLED = os.environ.get("PUSH_ENABLED", "1") == "1"
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:admin@example.org")  # contact exigé par les services de notification
PUSH_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "push.apple.com", "notify.windows.com")  # Chrome/Android, Firefox, Safari, Edge
PUSH_MAX_DEVICES = 5
_push_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="push")
_push_test_at = {}
_vapid = None


def b64u(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64u(txt):
    return base64.urlsafe_b64decode(txt + "=" * (-len(txt) % 4))


def vapid_keys():
    """Identité du serveur auprès des services de notification : créée au premier usage, gardée en base (chiffrée), donc sauvegardée avec elle."""
    global _vapid
    if _vapid:
        return _vapid
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    for _ in range(2):  # 2e tour : un autre processus a créé la clé en même temps
        rec = store.get("config", "vapid")
        if rec:
            priv = ec.derive_private_key(int.from_bytes(unb64u(vault_open(rec["priv"], "vapid", "key")), "big"), ec.SECP256R1())
            break
        priv = ec.generate_private_key(ec.SECP256R1())
        try:
            store.add("config", "vapid", {"priv": vault_seal(b64u(priv.private_numbers().private_value.to_bytes(32, "big")), "vapid", "key")}, "system")
            break
        except Exception:
            continue
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    _vapid = (priv, b64u(pub))
    return _vapid


def webpush_encrypt(payload, ua_public_b64u, auth_b64u, as_priv=None, salt=None):
    """Chiffrement du message pour un appareil (RFC 8291, aes128gcm). Seul le téléphone destinataire peut le lire."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    ua_pub_raw, auth = unb64u(ua_public_b64u), unb64u(auth_b64u)
    ua_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_raw)
    as_priv = as_priv or ec.generate_private_key(ec.SECP256R1())
    as_pub_raw = as_priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    salt = salt or os.urandom(16)
    shared = as_priv.exchange(ec.ECDH(), ua_pub)
    ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=auth, info=b"WebPush: info\x00" + ua_pub_raw + as_pub_raw).derive(shared)
    cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt, info=b"Content-Encoding: nonce\x00").derive(ikm)
    cipher = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)  # 0x02 = dernier (et seul) bloc
    return salt + struct.pack(">IB", 4096, len(as_pub_raw)) + as_pub_raw + cipher


def vapid_authorization(endpoint):
    """Preuve (JWT signé ES256, RFC 8292) que l'envoi vient bien de ce serveur."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    u = urlsplit(endpoint)
    j = lambda o: b64u(json.dumps(o, separators=(",", ":")).encode())
    unsigned = f'{j({"typ": "JWT", "alg": "ES256"})}.{j({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": VAPID_SUBJECT})}'
    priv, pub = vapid_keys()
    r, s_ = decode_dss_signature(priv.sign(unsigned.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={unsigned}.{b64u(r.to_bytes(32, 'big') + s_.to_bytes(32, 'big'))}, k={pub}"


def push_endpoint_ok(endpoint):
    """Le serveur n'envoie qu'aux vrais services de notification (https) : un compte ne peut pas lui faire appeler une adresse interne."""
    try:
        u = urlsplit(str(endpoint))
        host = (u.hostname or "").lower()
        if len(str(endpoint)) > 600 or u.username or u.password:
            return False
        if LOCAL and u.scheme == "http" and host in ("127.0.0.1", "localhost"):  # essais sur l'ordinateur uniquement
            return True
        return u.scheme == "https" and u.port in (None, 443) and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)
    except ValueError:
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def push_send_one(sub, payload):
    """Renvoie le code HTTP du service de notification (404 / 410 = appareil désinscrit), ou None en cas d'échec réseau."""
    if not push_endpoint_ok(sub.get("endpoint")):
        return 400
    try:
        req = urllib.request.Request(sub["endpoint"], data=webpush_encrypt(payload, sub["p256dh"], sub["auth"]), method="POST", headers={
            "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400", "Urgency": "high",
            "Authorization": vapid_authorization(sub["endpoint"])})
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=8) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        logging.getLogger("adepharm").warning("push: envoi impossible", exc_info=True)
        return None


def push_user(username, title):
    """Envoie à tous les appareils d'un compte ; retire ceux que le service signale comme désinscrits. Renvoie (envoyés, échecs)."""
    key = "push:" + username
    rec = store.get("config", key)
    if not rec or not rec.get("subs"):
        return 0, 0
    payload = json.dumps({"title": str(title)[:120], "body": "Touchez pour ouvrir ADEPHARM.", "url": "/"}, ensure_ascii=False).encode()
    keep, ok, ko = [], 0, 0
    for sub in rec["subs"]:
        code = push_send_one(sub, payload)
        if code in (404, 410):
            continue  # appareil désinscrit : on l'oublie
        keep.append(sub)
        if code is not None and 200 <= code < 300:
            ok += 1
        else:
            ko += 1
    if len(keep) != len(rec["subs"]):
        store.update("config", key, {**rec, "subs": keep}, username)
    return ok, ko


def _push_job(items):
    for u, title in items:
        try:
            push_user(u, title)
        except Exception:
            logging.getLogger("adepharm").warning("push: échec pour %s", u, exc_info=True)


def push_enqueue(users, title):
    """Appelé par _notify, au milieu d'une transaction : on note seulement qui prévenir. L'envoi a lieu après la réponse (push_flush)."""
    if not PUSH_ENABLED:
        return
    items = [(u, title) for u in dict.fromkeys(users)]
    if has_request_context():
        g.setdefault("_push", []).extend(items)
    else:
        _push_pool.submit(_push_job, items)


@app.after_request
def push_flush(resp):
    items = g.pop("_push", None) if has_request_context() else None
    if items and resp.status_code < 400:  # une opération refusée ou annulée n'alerte personne
        _push_pool.submit(_push_job, list(dict.fromkeys(items)))
    return resp


def push_available():
    if not PUSH_ENABLED:
        return None
    try:
        return vapid_keys()[1]
    except Exception:
        logging.getLogger("adepharm").warning("push: clés indisponibles (VAULT_KEY / SECRET_KEY modifiée ?)", exc_info=True)
        return None


@app.get("/api/push")
@need("lecteur")
def push_status():
    key = push_available()
    rec = store.get("config", "push:" + g.user["username"]) or {}
    return jsonify(available=bool(key), public_key=key or "", devices=len(rec.get("subs", [])))


@app.post("/api/push/subscribe")
@need("lecteur")
def push_subscribe():
    d, name = body(), g.user["username"]
    keys = d.get("keys") if isinstance(d.get("keys"), dict) else {}
    ep, p256, auth = str(d.get("endpoint", "")), str(keys.get("p256dh", "")), str(keys.get("auth", ""))
    if not push_available():
        raise ApiError("Les alertes sur téléphone sont indisponibles sur ce serveur.", 503)
    if not push_endpoint_ok(ep):
        raise ApiError("Service de notification non reconnu.", 400)
    try:
        if len(unb64u(p256)) != 65 or len(unb64u(auth)) != 16:
            raise ValueError
    except ValueError:
        raise ApiError("Clés d'abonnement invalides.", 400)
    rec = store.get("config", "push:" + name) or {"subs": []}
    subs = [x for x in rec["subs"] if x["endpoint"] != ep]  # même appareil : on remplace
    subs.append({"endpoint": ep, "p256dh": p256, "auth": auth, "at": int(time.time())})
    subs = subs[-PUSH_MAX_DEVICES:]  # au plus 5 appareils par compte : les plus anciens sont retirés
    (store.update if store.get("config", "push:" + name) else store.add)("config", "push:" + name, {"subs": subs}, name)
    audit("Alertes téléphone activées", name, f"{len(subs)} appareil(s)")
    return jsonify(ok=True, devices=len(subs))


@app.post("/api/push/unsubscribe")
@need("lecteur")
def push_unsubscribe():
    name, ep = g.user["username"], str(body().get("endpoint", ""))
    rec = store.get("config", "push:" + name)
    if rec:
        subs = [x for x in rec["subs"] if x["endpoint"] != ep]
        store.update("config", "push:" + name, {"subs": subs}, name)
        audit("Alertes téléphone désactivées", name, f"{len(subs)} appareil(s) restant(s)")
    return jsonify(ok=True)


@app.post("/api/push/test")
@need("lecteur")
def push_test():
    name, now = g.user["username"], time.time()
    if now - _push_test_at.get(name, 0) < 20:
        raise ApiError("Patientez quelques secondes avant un nouvel essai.", 429)
    if not push_available():
        raise ApiError("Les alertes sur téléphone sont indisponibles sur ce serveur.", 503)
    _push_test_at[name] = now
    ok, ko = push_user(name, "Essai : les alertes ADEPHARM fonctionnent")
    return jsonify(sent=ok, failed=ko)


@app.post("/api/login")
def login():
    d = body()
    name, ip, now = str(d.get("username", "")).strip().lower()[:64], client_ip(), int(time.time())
    # Limitation des essais : par (adresse, compte) et par adresse, avant même de vérifier le mot de passe
    since = now - LOGIN_WINDOW
    n_user, first_user = store.fail_stat(since, ip, name)
    n_ip, first_ip = store.fail_stat(since, ip)
    if n_user >= LOGIN_MAX_USER_IP or n_ip >= LOGIN_MAX_IP:
        first = first_user if n_user >= LOGIN_MAX_USER_IP else first_ip
        wait = max(1, -(-(first + LOGIN_WINDOW - now) // 60))
        raise ApiError(f"Trop de tentatives. Réessayez dans {wait} minute{'s' if wait > 1 else ''}.", 429)
    u = store.user(name)
    ok = check_password_hash(u["password_hash"] if u else DUMMY_HASH, str(d.get("password", "")))
    if not (ok and u):
        store.fail_add(ip, name if u else "", now)
        if u:  # on ne journalise que les vrais comptes : pas de pollution, pas de mot de passe saisi par erreur
            audit("Connexion échouée", by=name, detail=f"IP {ip}")
            if n_user + 1 >= LOGIN_MAX_USER_IP:
                audit("Verrouillage temporaire (trop d'essais)", name, f"IP {ip}", by=name)
        raise ApiError("Identifiant ou mot de passe incorrect.", 401)
    tf = twofa_get(u["username"])
    if tf and tf.get("enabled"):  # mot de passe juste : le code est exigé (aucune session n'est créée avant)
        code = str(d.get("code", "")).strip()
        if not code:
            return jsonify(need_2fa=True)
        if not twofa_check(u["username"], tf, code):
            store.fail_add(ip, name, now)  # les mauvais codes comptent dans la limite de 5 essais
            audit("Code de double authentification refusé", by=name, detail=f"IP {ip}")
            if n_user + 1 >= LOGIN_MAX_USER_IP:
                audit("Verrouillage temporaire (trop d'essais)", name, f"IP {ip}", by=name)
            raise ApiError("Code incorrect ou expiré.", 401)
    store.fail_clear(ip, name)
    store.sessions_purge(now - SESSION_ABS, now - SESSION_IDLE)
    session.clear()
    session.permanent = True
    sid = secrets.token_urlsafe(32)
    store.session_create(sid, u["username"], now)
    session["sid"] = sid
    audit("Connexion", by=u["username"], detail=f"IP {ip}")
    return jsonify(user_payload(u))


@app.post("/api/logout")
def logout():
    row = current_session()
    if row:
        audit("Déconnexion", by=row["username"])
        store.session_delete(session["sid"])
    session.clear()
    return jsonify(ok=True)


def can_write_finances(role):
    """Seul le trésorier écrit dans la trésorerie. Tant qu'aucun trésorier n'existe, le président garde la saisie (transition)."""
    return role == "tresorier" or (role == "president" and not store.users_by_role("tresorier"))


def user_payload(row):
    now, role = int(time.time()), row["role"]
    dele = store.deleg_active(now, row["username"]) if role not in ("president", "tresorier") else []
    return {"username": row["username"], "role": role, "display_name": row.get("display_name") or "",
            "decider": role == "president" or bool(dele), "delegation_until": max((d["ends_at"] for d in dele), default=None),
            "finance_write": can_write_finances(role),
            "twofa": twofa_enabled(row["username"]),
            "commissions": store.com_of_user(row["username"]),
            "twofa_missing": REQUIRE_2FA and role in TWOFA_ROLES and not twofa_enabled(row["username"])}


@app.get("/api/me")
@need("lecteur")
def me():
    return jsonify(user_payload(g.user))


@app.post("/api/password")
@need("lecteur")
def change_password():
    d = body()
    check_pw(d.get("new"), g.user["username"])
    row = store.user(g.user["username"])
    if not check_password_hash(row["password_hash"], str(d.get("old", ""))):
        raise ApiError("Ancien mot de passe incorrect.", 403)
    store.set_password(g.user["username"], generate_password_hash(d["new"]))
    store.sessions_revoke(g.user["username"], keep=g.sid)  # les autres appareils doivent se reconnecter
    audit("Mot de passe modifié", g.user["username"])
    return jsonify(ok=True)


# ---------------------------------------------------------------- mot de passe oublié : demande, code remis par le président, nouveau mot de passe
@app.post("/api/password/forgot")
def password_forgot():
    """Public. Réponse identique que le compte existe ou non (aucune fuite d'identifiants). Le président est prévenu."""
    d = body()
    name, now = str(d.get("username", "")).strip().lower()[:64], int(time.time())
    if not pwreset_allow():
        raise ApiError("Trop de demandes. Réessayez dans une heure.", 429)
    u = store.user(name) if USER_RE.match(name) else None
    if u:
        rec = store.get("config", pwreset_key(name)) or {}
        if now - int(rec.get("requested_at") or 0) > PWRESET_ASK_GAP:  # une seule notification toutes les 10 minutes et par compte
            rec["requested_at"] = now
            pwreset_put(name, rec, name)
            audit("Mot de passe oublié : demande de réinitialisation", name, by=name)
            to = [p for p in store.users_by_role("president") if p != name]
            if to:
                store.notify(to, "mdp_oublie", "Mot de passe oublié",
                             f"{display_of(u)} demande une réinitialisation. Ouvrez « Utilisateurs » pour lui remettre un code.", "user", name)
    return jsonify(ok=True)


@app.post("/api/password/reset")
def password_reset():
    """Public. Identifiant + code remis par le président (usage unique, 30 min, 5 essais) + nouveau mot de passe."""
    d = body()
    name, now = str(d.get("username", "")).strip().lower()[:64], int(time.time())
    if not pwreset_allow():
        raise ApiError("Trop de tentatives. Réessayez dans une heure.", 429)
    bad = ApiError("Code invalide ou expiré. Demandez-en un nouveau au président.", 400)
    rec = store.get("config", pwreset_key(name)) if USER_RE.match(name) else None
    if not rec or not rec.get("hash") or now > int(rec.get("expires") or 0) or int(rec.get("tries") or 0) >= PWRESET_TRIES or not store.user(name):
        raise bad
    if not hmac.compare_digest(pwreset_hash(name, pwreset_norm(d.get("code"))), str(rec["hash"])):
        rec["tries"] = int(rec.get("tries") or 0) + 1
        if rec["tries"] >= PWRESET_TRIES:
            store.delete("config", pwreset_key(name))
            audit("Code de réinitialisation annulé (trop d'essais)", name, by=name)
        else:
            store.update("config", pwreset_key(name), rec, name)
        raise bad
    check_pw(d.get("password"), name)  # le code n'est consommé que si le nouveau mot de passe est valable
    store.set_password(name, generate_password_hash(d["password"]))
    store.delete("config", pwreset_key(name))
    store.sessions_revoke(name)
    store.fail_clear(client_ip(), name)
    audit("Mot de passe réinitialisé avec un code", name, by=name)
    to = [p for p in store.users_by_role("president") if p != name]
    if to:
        store.notify(to, "mdp_oublie", "Mot de passe réinitialisé", f"{display_of(store.user(name))} a choisi un nouveau mot de passe avec le code remis.", "user", name)
    return jsonify(ok=True)


@app.post("/api/users/<name>/reset-code")
@need("president")
def pwreset_issue(name):
    """Le président génère un code à remettre à la personne (en main propre, par téléphone ou WhatsApp). Affiché une seule fois."""
    if name == g.user["username"]:
        raise ApiError("Pour votre propre compte, utilisez « Changer mon mot de passe ». Si vous l'avez oublié : voir RESTAURATION.md (procédure d'urgence).", 400)
    if not store.user(name):
        raise ApiError("Utilisateur introuvable", 404)
    reauth(body())
    code, now = "".join(secrets.choice(BACKUP_ALPHABET) for _ in range(8)), int(time.time())
    old = store.get("config", pwreset_key(name)) or {}
    pwreset_put(name, {"hash": pwreset_hash(name, code), "expires": now + PWRESET_TTL, "tries": 0, "requested_at": int(old.get("requested_at") or 0),
                       "issued_by": g.user["username"], "issued_at": now}, g.user["username"])
    audit("Code de réinitialisation émis", name, f"valable {PWRESET_TTL // 60} minutes")
    return jsonify(code=code[:4] + "-" + code[4:], expires_at=now + PWRESET_TTL, minutes=PWRESET_TTL // 60)


@app.delete("/api/users/<name>/reset-code")
@need("president")
def pwreset_cancel(name):
    """Ignorer une demande ou annuler un code déjà remis."""
    if store.get("config", pwreset_key(name)) is not None:
        store.delete("config", pwreset_key(name))
        audit("Demande de réinitialisation classée", name)
    return jsonify(ok=True)


# ================================================================== données
def clean(col, d, strict=False):
    """Nettoie une ligne. strict=True (saisie) : refuse dates, listes et nombres invalides ; strict=False (restauration) : tolérant."""
    if not isinstance(d, dict):
        raise ApiError("Données invalides")
    out = {}
    for k, ty in FIELDS[col].items():
        v = d.get(k)
        if ty == "n":
            try:
                v = float(v or 0)
                v = int(v) if v == int(v) else v
            except (TypeError, ValueError, OverflowError):
                if strict:  # « 4OO000 » (lettre O) ne doit pas devenir 0 en silence
                    raise ApiError(f"Valeur invalide pour « {k} » : un nombre est attendu.")
                v = 0
        else:
            v = str(v if v is not None else "")[: 2000 if k in ("description", "ordre") else 500]
        out[k] = v
    if col == "finances":
        out["reference"] = " ".join(out["reference"].split())[:60]  # n° de transaction (Mobile Money, chèque…) : espaces nets, 60 caractères
        out["projet"] = out["projet"].strip()[:40]  # identifiant du projet rattaché (vide = aucun)
    if col == "projets":
        out["avancement"] = max(0, min(100, out["avancement"]))
        img = out["image"].strip()
        out["image"] = img if img.lower().startswith("https://") else ""  # https uniquement
        out["publie"] = "Oui" if out["publie"] == "Oui" else "Non"
    if col == "activites":
        out["publie"] = "Oui" if out["publie"] == "Oui" else "Non"
        out["heure"], out["categorie"], out["audience"] = out["heure"].strip()[:20], out["categorie"].strip()[:40], out["audience"].strip()[:80]
        lien = out["lien"].strip()
        out["lien"] = lien if lien.lower().startswith("https://") and len(lien) <= 300 else ""  # https uniquement (jamais javascript:)
        out["description"] = out["description"].strip()[:1500]
    if col == "partenaires":
        out["publie"] = "Oui" if out["publie"] == "Oui" else "Non"
        site = out["site"].strip()
        out["site"] = site if site.lower().startswith("https://") and len(site) <= 300 else ""
        out["description"] = out["description"].strip()[:1000]
    if strict:
        for k, ty in FIELDS[col].items():
            if ty == "n" and not (0 <= out[k] <= 1e12):
                raise ApiError(f"Valeur invalide pour « {k} » : un nombre positif est attendu.")
        dk = DATE_FIELDS.get(col)
        if dk and out[dk]:
            try:
                datetime.strptime(out[dk], "%Y-%m-%d")
            except ValueError:
                raise ApiError("Date invalide (format AAAA-MM-JJ).")
        for (c, k), (opts, empty_ok) in ENUMS.items():
            if c == col and not (out[k] == "" and empty_ok) and out[k] not in opts:
                raise ApiError(f"Valeur non autorisée pour « {k} ».")
    return out


def check_col(col):
    if col not in FIELDS:
        raise ApiError("Collection inconnue", 404)
    if not allowed(col, g.user["role"]):
        raise ApiError("Droits insuffisants", 403)


GOV_DEFAULTS = {"seuil": 100000, "rule_depense": True, "rule_modif": True, "rule_annul": True, "rule_exception": True,
                "proof_required": True, "alert_pct": 50, "delegation_max_days": 30,
                "adhesion_fee": 1500, "cotisation_fee": 5000, "org_contact": ""}
KINDS = {"depense": "Dépense au-delà du seuil", "modification": "Modification d'une opération validée",
         "annulation": "Annulation d'une opération", "exceptionnelle": "Opération exceptionnelle"}


def gov():
    s = dict(GOV_DEFAULTS)
    s.update({k: v for k, v in (store.get("config", "gouvernance") or {}).items() if k in GOV_DEFAULTS})
    return s


def fcfa(n):
    return f"{int(n):,}".replace(",", " ") + " FCFA"


def require_finance_writer():
    """Seul le trésorier écrit en trésorerie (le président tant qu'il n'y en a pas) : ce contrôle passe AVANT tout autre message."""
    if not can_write_finances(g.user["role"]):
        raise ApiError("La trésorerie est tenue par le trésorier. Le président la supervise : il consulte et valide, sans la modifier.", 403)


def finance_guard(action, data, old=None, rid=""):
    """Contrôle côté serveur : qui peut écrire dans la trésorerie, et quand la validation du président est obligatoire."""
    role = g.user["role"]
    if action in ("update", "delete") and old and old.get("_contrib"):
        raise ApiError(f"Cette recette est la contribution {old['_ctb']} d'un partenaire : gérez-la depuis le module Partenaires (annulation ou correction tracée).",
                       409, {"locked_contribution": old["_ctb"]})
    if action in ("update", "delete") and old and old.get("_recu"):
        raise ApiError(f"Cette recette provient du reçu {old['_recu']} : annulez le reçu (menu « Reçus de paiement ») pour la corriger.",
                       409, {"locked_receipt": old["_recu"]})
    require_finance_writer()
    if role != "tresorier":
        return
    st, locked = gov(), bool(old and old.get("_val"))
    over = bool(data and data.get("type") == "Dépense" and st["rule_depense"] and data["montant"] > st["seuil"])
    if action == "create" and over:
        raise ApiError(f"Cette dépense dépasse le seuil de {fcfa(st['seuil'])} : elle doit être soumise à la validation du président.",
                       409, {"needs_validation": "depense"})
    if action == "update" and (over or (locked and st["rule_modif"])):
        raise ApiError("Cette opération exige la validation du président (opération déjà validée ou montant au-delà du seuil).",
                       409, {"needs_validation": "modification", "target": rid})
    if action == "delete" and locked and st["rule_annul"]:
        raise ApiError("Cette opération a été validée par le président : son annulation passe par une demande de validation.",
                       409, {"needs_validation": "annulation", "target": rid})


def check_finance_links(data, rid=""):
    """Projet rattaché : il doit exister. Référence de transaction : une seule écriture par référence (rapprochement, anti-doublon)."""
    if data.get("projet") and store.get("projets", data["projet"]) is None:
        raise ApiError("Projet introuvable (supprimé par un autre utilisateur ?).", 404)
    ref = (data.get("reference") or "").lower()
    if ref:
        for fid, f in store.col("finances"):
            if fid != rid and (f.get("reference") or "").lower() == ref:
                raise ApiError(f"Cette référence est déjà enregistrée (opération du {f.get('date') or '?'} : {fcfa(f.get('montant') or 0)}). "
                               f"Vérifiez qu'il ne s'agit pas d'un doublon ; sinon ajoutez un suffixe (ex. {data['reference']}-2).",
                               409, {"duplicate_reference": fid})


def _num(v):
    try:
        v = float(v or 0)
        return int(v) if v == int(v) else v
    except (TypeError, ValueError, OverflowError):
        return 0


def budget_report(projets, finances):
    """Budget prévu, dépensé et reste par projet, à partir des écritures de trésorerie rattachées. Fonction pure (testée seule)."""
    agg = {}
    for _, f in finances:
        a = agg.setdefault((f.get("projet") or "").strip(), {"depense": 0, "recette": 0, "nb": 0, "nb_dep": 0})
        a["nb"] += 1
        if f.get("type") == "Dépense":
            a["depense"] += _num(f.get("montant"))
            a["nb_dep"] += 1
        elif f.get("type") == "Recette":
            a["recette"] += _num(f.get("montant"))
    items, known = [], set()
    for pid, p in projets:
        known.add(pid)
        a, budget = agg.get(pid, {"depense": 0, "recette": 0, "nb": 0, "nb_dep": 0}), _num(p.get("budget"))
        items.append({"id": pid, "nom": p.get("nom", ""), "statut": p.get("statut", ""), "budget": budget, "depense": a["depense"], "recette": a["recette"],
                      "nb": a["nb"], "reste": budget - a["depense"], "pct": round(100 * a["depense"] / budget) if budget > 0 else None,
                      "depasse": budget > 0 and a["depense"] > budget})
    none = agg.get("", {"depense": 0, "nb_dep": 0})
    lost = [a for k, a in agg.items() if k and k not in known]  # rattachées à un projet qui n'existe plus (restauration, suppression)
    return {"items": items,
            "sans_projet": {"depense": none["depense"], "nb": none["nb_dep"]},
            "inconnu": {"depense": sum(a["depense"] for a in lost), "nb": sum(a["nb"] for a in lost)},
            "totaux": {"budget": sum(i["budget"] for i in items), "depense": sum(i["depense"] for i in items)}}


# ---------------------------------------------------------------- rapports Excel et PDF (voir reports.py)
REPORT_FORMATS = ("pdf", "xlsx")


def reports_lib():
    try:
        import reports
        return reports
    except ImportError:
        raise ApiError("Les rapports ne sont pas disponibles sur ce serveur (bibliothèques openpyxl / reportlab manquantes).", 503)


def reports_access():
    if g.user["role"] not in ("president", "tresorier"):
        raise ApiError("Droits insuffisants", 403)


def report_format():
    f = (request.args.get("format") or "pdf").lower()
    if f not in REPORT_FORMATS:
        raise ApiError("Format invalide (pdf ou xlsx).")
    return f


def report_meta():
    """Informations d'en-tête et de signature : bureau en fonction et coordonnées de l'association."""
    m, names = store.mandate_active(), names_map()
    return {"generated_txt": datetime.now(timezone.utc).strftime("%d/%m/%Y à %H:%M UTC"), "contact": gov()["org_contact"],
            "mandate": f"{m['reference']} ({m['start_date'] or '?'} au {m['end_date'] or '?'})" if m else "",
            "president": names.get(m["president"], m["president"]) if m else "", "treasurer": names.get(m["treasurer"], m["treasurer"]) if m else ""}


def report_logo():
    try:
        rec = store.get("config", "logo")
        if rec:
            return base64.b64decode(rec["b64"])
        with open(os.path.join(app.static_folder, "logo.jpg"), "rb") as f:
            return f.read()
    except Exception:
        return None  # pas de logo : le rapport reste valable


def finance_entries():
    return [{"id": fid, **data} for fid, data in store.col("finances")]


def send_report(lib, doc, fmt, what, detail):
    data, mime, name = lib.render(doc, fmt, report_logo() if fmt == "pdf" else None)
    audit("Rapport exporté", what, f"{detail} · {fmt.upper()}")
    resp = Response(data, mimetype=mime)
    resp.headers["Content-Disposition"] = f'attachment; filename="adepharm-{name}"'  # nom fabriqué par slug() : caractères sûrs uniquement
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/reports/tresorerie")
@need("lecteur")
def report_tresorerie():
    """État de trésorerie sur une période : solde d'ouverture, journal, synthèses par catégorie, mode de paiement et projet."""
    reports_access()
    fmt, lib = report_format(), reports_lib()
    d1, d2 = parse_date(request.args.get("from"), "Date de début"), parse_date(request.args.get("to"), "Date de fin")
    if d2 < d1:
        raise ApiError("La date de fin précède la date de début.")
    if (d2 - d1).days > 366 * 5:
        raise ApiError("Période trop longue (5 ans au maximum).")
    doc = lib.tresorerie(finance_entries(), store.col("projets"), d1, d2, report_meta())
    return send_report(lib, doc, fmt, "Trésorerie", f"{d1.isoformat()} au {d2.isoformat()}")


@app.get("/api/reports/annuel")
@need("lecteur")
def report_annuel():
    """Rapport financier d'un exercice (année civile), pour l'assemblée générale."""
    reports_access()
    fmt, lib = report_format(), reports_lib()
    try:
        year = int(request.args.get("annee", ""))
    except ValueError:
        raise ApiError("Année invalide.")
    if not 2000 <= year <= 2100:
        raise ApiError("Année invalide.")
    cur, st, receipts = current_exercice(), gov(), store.receipt_cotisations()
    cot = cotisation_report(store.col("membres"), receipts, st["cotisation_fee"], str(year), cur, store.get("config", "relances:" + str(year)) or {})["totals"]
    if str(year) != cur and not any(r["period"] == str(year) for r in receipts):
        cot = None  # année passée sans aucun paiement enregistré : afficher des « impayés » serait trompeur
    ctb = [c for c in store.ctb_list() if c["status"] == "valide" and str(c["received_date"] or "").startswith(str(year))]
    pnames = {pid: p.get("nom", "") for pid, p in store.col("partenaires")}
    doc = lib.annuel(finance_entries(), store.col("projets"), year, cot, [{"partner_id": c["partner_id"], "amount": c["amount"]} for c in ctb], pnames, report_meta())
    return send_report(lib, doc, fmt, "Rapport annuel", str(year))


@app.get("/api/reports/partenaire/<pid>")
@need("lecteur")
def report_partenaire(pid):
    """Situation d'un partenaire : sollicitations, promesses, sommes encaissées."""
    reports_access()
    fmt, lib = report_format(), reports_lib()
    partner = store.get("partenaires", pid)
    if partner is None:
        raise ApiError("Partenaire introuvable.", 404)
    names = names_map()
    doc = lib.partenaire(partner, [sol_out(r, names) for r in store.sol_list(pid)], [ctb_out(r, names) for r in store.ctb_list(pid)], SOL_STATUS, report_meta())
    return send_report(lib, doc, fmt, "Partenaire", partner.get("nom", pid))


@app.get("/api/projets/budget")
@need("lecteur")
def projets_budget():
    """Suivi budgétaire des projets : réservé à la trésorerie et au président, comme les finances elles-mêmes."""
    if g.user["role"] not in ("president", "tresorier"):
        raise ApiError("Droits insuffisants", 403)
    return no_store(jsonify(budget_report(store.col("projets"), store.col("finances"))))


def treasury_alert(data, rid):
    """Information du président : dépense du trésorier proche du seuil de validation (repère aussi les dépenses fractionnées)."""
    st = gov()
    if g.user["role"] == "tresorier" and data.get("type") == "Dépense" and st["seuil"] > 0 \
            and data["montant"] >= st["seuil"] * st["alert_pct"] / 100:
        store.notify(store.users_by_role("president"), "financiere", "Dépense proche du seuil",
                     f"{fcfa(data['montant'])} · {data.get('libelle') or data.get('categorie') or 'dépense'}", "finances", rid)


@app.get("/api/data")
@need("lecteur")
def all_data():
    out = {k: [] for k in FIELDS}
    for col, rid, data in store.records():
        if col in out and allowed(col, g.user["role"]):
            out[col].append({"id": rid, **data})
    out["_files"] = {f"{m}:{r}": n for (m, r), n in store.file_counts().items() if allowed(m, g.user["role"])}
    out["_mandat"] = current_mandat()
    out["_logo"] = logo_version()
    if g.user["role"] in ("president", "tresorier"):
        m = store.mandate_active()
        out["_mandate"] = {k: m[k] for k in ("reference", "start_date", "end_date", "president", "treasurer")} if m else None
        out["_gov"] = gov()
    if g.user["role"] == "president":
        snap = store.get("config", "snapshot")
        out["_snapshot"] = {"at": snap["at"], "by": snap["by"]} if snap else None
    rec = []
    for col, data, by, at in store.recent():
        if col in FIELDS and allowed(col, g.user["role"]):
            if col == "transactions":
                p = store.get("partenaires", data.get("partenaire", "")) or {}
                lab = f'{p.get("nom", "Partenaire")} · {data.get("montant", 0):,} FCFA'.replace(",", " ")
            else:
                lab = label(col, data)
            rec.append({"col": col, "label": lab, "by": by, "at": at})
        if len(rec) >= 8:
            break
    out["_recent"] = rec
    return jsonify(out)


@app.post("/api/c/<col>")
@need("contributeur")
def create(col):
    check_col(col)
    if col == "transactions":
        raise ApiError("Les apports des partenaires s'enregistrent désormais comme contributions (Partenaires), liées automatiquement aux finances.", 403)
    if col == "membres" and not can_write_finances(g.user["role"]):
        raise ApiError("Seule la trésorerie enregistre une nouvelle adhésion : le trésorier encaisse les frais d'adhésion et émet le reçu.", 403)
    data, rid = clean(col, body(), strict=True), uuid.uuid4().hex[:12]
    if col == "transactions" and not data["partenaire"]:
        raise ApiError("Partenaire manquant")
    if col in PUBLIC_BY_COL and g.user["role"] != "president":
        data["publie"] = "Non"  # seul l'administrateur publie
    if col == "finances":
        require_finance_writer()
        check_finance_links(data)
        finance_guard("create", data)
    store.add(col, rid, data, g.user["username"])
    audit("Création", col, label(col, data))
    if col == "finances":
        treasury_alert(data, rid)
    return jsonify({"id": rid, **data}), 201


@app.put("/api/c/<col>/<rid>")
@need("contributeur")
def update(col, rid):
    check_col(col)
    if col == "transactions":
        raise ApiError("Les apports des partenaires s'enregistrent désormais comme contributions (Partenaires), liées automatiquement aux finances.", 403)
    raw = body()
    data = clean(col, raw, strict=True)
    if col == "partenaires" and "apport" not in raw:  # ancien champ « engagement prévu » : conservé s'il n'est pas renvoyé
        data["apport"] = (store.get(col, rid) or {}).get("apport", 0)
    if col == "membres":
        old = store.get(col, rid)
        if old is None:
            raise ApiError("Ligne introuvable (supprimée par un autre utilisateur ?)", 404)
        if not can_write_finances(g.user["role"]):  # cotisations, adhésion et exercice : propres à la trésorerie
            for k, ty in (("attendu", "n"), ("paye", "n"), ("exercice", "t"), ("date_adhesion", "t")):
                data[k] = old.get(k, 0 if ty == "n" else "")
            if g.user["role"] != "president":  # le statut revient au président et à la trésorerie
                data["statut"] = old.get("statut", "")
    if col == "transactions" and not data["partenaire"]:
        raise ApiError("Partenaire manquant")
    if col == "finances":
        require_finance_writer()
        old = store.get(col, rid)
        if not old:
            raise ApiError("Ligne introuvable (supprimée par un autre utilisateur ?)", 404)
        check_finance_links(data, rid)
        finance_guard("update", data, old, rid)
    if col in PUBLIC_BY_COL and g.user["role"] != "president":
        old = store.get(col, rid) or {}
        data["publie"] = old.get("publie", "Non")
        if data["publie"] == "Oui" and any(data.get(k) != old.get(k) for k in PUBLIC_BY_COL[col]):
            # un élément publié, modifié par un non-administrateur, repasse hors ligne jusqu'à validation du président
            data["publie"] = "Non"
            audit(RETRAIT_PUBLIC[col], col, label(col, data))
    if not store.update(col, rid, data, g.user["username"]):
        raise ApiError("Ligne introuvable (supprimée par un autre utilisateur ?)", 404)
    audit("Modification", col, label(col, data))
    if col == "finances":
        treasury_alert(data, rid)
    return jsonify({"id": rid, **data})


@app.delete("/api/c/<col>/<rid>")
@need("contributeur")
def delete(col, rid):
    check_col(col)
    if col == "finances":
        old = store.get(col, rid)
        if not old:
            raise ApiError("Ligne introuvable", 404)
        finance_guard("delete", None, old, rid)
    elif g.user["role"] != "president":
        raise ApiError("Droits insuffisants", 403)
    elif store.get(col, rid) is None:
        raise ApiError("Ligne introuvable", 404)
    if col == "projets":
        n = sum(1 for _, f in store.col("finances") if f.get("projet") == rid)
        if n:
            raise ApiError(f"Ce projet porte {n} écriture(s) de trésorerie (historique financier) : passez son statut à « Terminée » ou « Annulée » plutôt que de le supprimer.", 409)
    if col == "partenaires" and store.partner_has_ctb(rid):
        raise ApiError("Ce partenaire a des contributions enregistrées (historique financier) : passez son statut à « Inactif » plutôt que de le supprimer.", 409)
    audit("Suppression", col, label(col, store.get(col, rid) or {}))
    store.delete(col, rid)
    if col == "partenaires":  # supprime aussi ses anciennes transactions, sollicitations et photo
        store.delete_partner_tx(rid)
        store.partner_purge(rid)
    return jsonify(ok=True)


@app.post("/api/restore")
@need("president")
def restore():
    d = body()
    skip = [] if can_write_finances("president") else ["finances", "membres"]  # trésorerie et cotisations : domaine du trésorier
    if store.ctb_count():  # des contributions s'appuient sur les fiches partenaires
        skip.append("partenaires")
    cols = [k for k in FIELDS if k in d and k not in skip]  # seules les collections présentes dans le fichier sont remplacées
    if not cols or not all(isinstance(d[k], list) for k in cols):
        raise ApiError("Fichier de sauvegarde non valide")
    rows = []
    for col in cols:
        for item in d[col]:
            if not isinstance(item, dict):
                raise ApiError("Fichier de sauvegarde non valide")
            rows.append((col, str(item.get("id") or uuid.uuid4().hex[:12])[:64], clean(col, item)))
    if len(rows) > 50000:
        raise ApiError("Sauvegarde trop volumineuse")
    # copie de sécurité automatique : la restauration peut être annulée depuis la page Sauvegarde
    snap = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), "by": g.user["username"],
            "data": {c: [{"id": rid, **dd} for cc, rid, dd in store.records() if cc == c] for c in FIELDS}}
    (store.update if store.get("config", "snapshot") else store.add)("config", "snapshot", snap, g.user["username"])
    store.replace_all(rows, g.user["username"], cols)
    audit("Restauration de sauvegarde", "", f"{len(rows)} ligne(s) · {', '.join(cols)}")
    pids = {rid for rid, _ in store.col("projets")}  # les écritures de trésorerie ne sont pas toujours remplacées : on signale celles qui perdent leur projet
    lost = sum(1 for _, f in store.col("finances") if f.get("projet") and f["projet"] not in pids)
    warns = [f"{lost} écriture(s) de trésorerie sont rattachées à un projet absent de cette sauvegarde : elles apparaîtront sous « (projet supprimé) »."] if lost else []
    return jsonify(ok=True, lignes=len(rows), collections=cols, ignorees=[k for k in skip if k in d], avertissements=warns)


@app.post("/api/restore/undo")
@need("president")
def undo_restore():
    snap = store.get("config", "snapshot")
    if not snap:
        raise ApiError("Aucune restauration à annuler.", 404)
    cols = [c for c in FIELDS if (c not in ("finances", "membres") or can_write_finances("president")) and (c != "partenaires" or not store.ctb_count())]
    rows = [(c, str(i.get("id") or uuid.uuid4().hex[:12])[:64], clean(c, i)) for c in cols for i in snap["data"].get(c, [])]
    store.replace_all(rows, g.user["username"], cols)
    store.delete("config", "snapshot")
    audit("Restauration annulée", "", f"{len(rows)} ligne(s) rétablie(s)")
    return jsonify(ok=True, lignes=len(rows))


# ================================================================== validations, mandat, délégation, notifications
def parse_date(v, label_="Date"):
    try:
        return datetime.strptime(str(v or ""), "%Y-%m-%d").date()
    except ValueError:
        raise ApiError(f"{label_} invalide (format AAAA-MM-JJ).")


def deciders():
    """Personnes pouvant traiter les demandes : le président en fonction et ses délégués du moment."""
    now = int(time.time())
    return store.users_by_role("president") + [d["delegate"] for d in store.deleg_active(now)]


def decider_via():
    """'' si c'est le président ; identifiant de la délégation si c'est un délégué ; sinon refus."""
    if g.user["role"] == "president":
        return ""
    d = store.deleg_active(int(time.time()), g.user["username"])
    if d and g.user["role"] != "tresorier":
        return d[0]["id"]
    raise ApiError("Seul le président en fonction (ou son délégué désigné) peut traiter les demandes.", 403)


def val_access(v):
    if g.user["role"] == "tresorier":
        return v["requested_by"] == g.user["username"]
    return v["status"] != "brouillon" and g.user["username"] in deciders()


def val_out(v):
    return {k: v[k] for k in ("id", "kind", "status", "title", "amount", "category", "payload", "requested_by", "created_at",
                              "submitted_at", "decided_by", "decided_at", "reason", "via_delegation", "target_id")}


def build_request(kind, d):
    """Valide une demande et retourne (titre, montant, catégorie, contenu)."""
    st = gov()
    if kind not in KINDS:
        raise ApiError("Type de demande inconnu.")
    if not {"depense": st["rule_depense"], "modification": st["rule_modif"], "annulation": st["rule_annul"],
            "exceptionnelle": st["rule_exception"]}[kind]:
        raise ApiError("Ce type d'opération n'est pas soumis à validation : vous pouvez l'enregistrer directement.")
    motif = str(d.get("motif", "")).strip()[:500]
    if kind != "depense" and len(motif) < 5:
        raise ApiError("Le motif est obligatoire (5 caractères minimum).")
    if kind in ("depense", "exceptionnelle"):
        data = clean("finances", d.get("data"), strict=True)
        if data["montant"] <= 0:
            raise ApiError("Le montant doit être supérieur à zéro.")
        if kind == "depense" and data["type"] != "Dépense":
            raise ApiError("Une dépense est attendue.")
        if kind == "depense" and data["montant"] <= st["seuil"]:
            raise ApiError(f"Cette dépense ne dépasse pas le seuil ({fcfa(st['seuil'])}) : enregistrez-la directement.")
        check_finance_links(data)
        return (f"{KINDS[kind]} — {data['libelle'] or data['categorie'] or 'opération'}", data["montant"], data["categorie"],
                {"op": "create", "data": data, "motif": motif}, "")
    target = str(d.get("target", ""))
    old = store.get("finances", target)
    if not old:
        raise ApiError("Opération introuvable.", 404)
    if old.get("_contrib"):
        raise ApiError(f"Cette recette est la contribution {old['_ctb']} d'un partenaire : seule son annulation ou sa correction (module Partenaires) est possible.", 409)
    if old.get("_recu"):
        raise ApiError(f"Cette recette provient du reçu {old['_recu']} : seule l'annulation du reçu permet de la corriger.", 409)
    if store.val_target_busy(target):
        raise ApiError("Une demande est déjà en cours pour cette opération.", 409)
    if kind == "modification":
        data = clean("finances", d.get("data"), strict=True)
        if data["montant"] <= 0:
            raise ApiError("Le montant doit être supérieur à zéro.")
        blank = lambda k: "" if FIELDS["finances"][k] == "t" else 0  # anciennes écritures : champs récents absents = vides
        if all(data[k] == (blank(k) if old.get(k) is None else old.get(k)) for k in data):
            raise ApiError("Aucune modification détectée.")
        check_finance_links(data, target)
        return (f"{KINDS[kind]} — {old.get('libelle') or old.get('categorie') or 'opération'}", data["montant"], data["categorie"],
                {"op": "update", "target": target, "before": old, "data": data, "motif": motif}, target)
    return (f"{KINDS[kind]} — {old.get('libelle') or old.get('categorie') or 'opération'}", old.get("montant", 0), old.get("categorie", ""),
            {"op": "delete", "target": target, "before": old, "motif": motif}, target)


def build_ops(v):
    """Opération à exécuter si la demande est approuvée (rejouée côté serveur, jamais crue sur parole)."""
    p = v["payload"]
    if p["op"] == "create":
        rid = uuid.uuid4().hex[:12]
        return [("create", "finances", rid, {**clean("finances", p["data"], strict=True), "_val": v["id"]})], rid
    if store.get("finances", p["target"]) is None:
        raise ApiError("L'opération concernée n'existe plus : la demande ne peut pas être approuvée.", 409)
    if p["op"] == "update":
        return [("update", "finances", p["target"], {**clean("finances", p["data"], strict=True), "_val": v["id"]})], p["target"]
    return [("delete", "finances", p["target"])], p["target"]


@app.get("/api/validations")
@need("lecteur")
def list_validations():
    if g.user["role"] == "tresorier":
        rows = store.val_list(user=g.user["username"])
    elif g.user["username"] in deciders():
        rows = store.val_list(statuses=["en_attente", "approuvee", "refusee"])
    else:
        raise ApiError("Droits insuffisants", 403)
    return jsonify([val_out(v) for v in rows])


@app.post("/api/validations")
@need("contributeur")
def create_validation():
    if g.user["role"] != "tresorier":
        raise ApiError("Seul le trésorier prépare une demande de validation.", 403)
    d = body()
    kind = d.get("kind")
    title, amount, cat, payload, target = build_request(kind, d)
    m = store.mandate_active()
    vid = uuid.uuid4().hex[:12]
    store.val_create({"id": vid, "kind": kind, "title": title[:200], "amount": amount, "category": cat, "payload": payload,
                      "by": g.user["username"], "now": int(time.time()), "mandate_id": m["id"] if m else None})
    if target:
        store.val_set_target(vid, target)
    return jsonify(id=vid, status="brouillon"), 201


@app.delete("/api/validations/<vid>")
@need("contributeur")
def delete_validation(vid):
    if not store.val_draft_delete(vid, g.user["username"]):
        raise ApiError("Seul un brouillon de votre demande peut être supprimé.", 409)
    return jsonify(ok=True)


@app.post("/api/validations/<vid>/submit")
@need("contributeur")
def submit_validation(vid):
    v = store.val_get(vid)
    if g.user["role"] != "tresorier" or not v or v["requested_by"] != g.user["username"]:
        raise ApiError("Demande introuvable", 404)
    if v["status"] != "brouillon":
        raise ApiError("Cette demande a déjà été soumise.", 409)
    if gov()["proof_required"] and not store.files("validations", vid):
        raise ApiError("Joignez au moins un justificatif avant de soumettre la demande.")
    to = deciders()
    if not to:
        raise ApiError("Aucun président en fonction : la demande ne peut pas être soumise.", 409)
    if not store.val_submit(vid, g.user["username"], int(time.time()), to, "Nouvelle demande de validation",
                            f"{v['title']} · {fcfa(v['amount'])}"):
        raise ApiError("Cette demande a déjà été soumise.", 409)
    audit("Demande de validation soumise", "trésorerie", f"{v['title']} · {fcfa(v['amount'])}")
    return jsonify(ok=True, status="en_attente")


@app.post("/api/validations/<vid>/decision")
@need("lecteur")
def decide_validation(vid):
    via = decider_via()
    d = body()
    decision, reason = d.get("decision"), str(d.get("reason", "")).strip()[:500]
    v = store.val_get(vid)
    if not v or v["status"] == "brouillon":
        raise ApiError("Demande introuvable", 404)
    if v["requested_by"] == g.user["username"]:
        raise ApiError("Vous ne pouvez pas traiter votre propre demande.", 403)
    if v["status"] != "en_attente":
        raise ApiError("Cette demande a déjà été traitée.", 409)
    if decision not in ("approuver", "refuser"):
        raise ApiError("Décision invalide.")
    if decision == "refuser" and len(reason) < 5:
        raise ApiError("Un motif de refus est obligatoire (5 caractères minimum).")
    me_ = g.user["username"]
    if decision == "approuver":
        ops, target = build_ops(v)
        status, kind, title = "approuvee", "validation_approuvee", "Demande approuvée"
        body_ = f"{v['title']} · {fcfa(v['amount'])} — approuvée par {me_}" + (f" · {reason}" if reason else "")
    else:
        ops, target, status, kind, title = [], None, "refusee", "validation_refusee", "Demande refusée"
        body_ = f"{v['title']} · {fcfa(v['amount'])} — refusée par {me_}. Motif : {reason}"
    notes = [([v["requested_by"]], kind, title, body_)]
    if via:  # décision prise par un délégué : le président en est informé
        notes.append((store.users_by_role("president"), "delegation", "Décision prise par délégation", f"{me_} : {title.lower()} — {v['title']}"))
    try:
        res = store.val_decide(vid, status, me_, int(time.time()), reason if decision == "refuser" else reason, via, ops, target, notes)
    except LookupError:
        raise ApiError("L'opération concernée n'existe plus : la demande ne peut pas être approuvée.", 409)
    if res != "ok":
        raise ApiError("Cette demande a déjà été traitée.", 409)
    audit("Demande approuvée" if decision == "approuver" else "Demande refusée", "trésorerie", f"{v['title']} · {fcfa(v['amount'])}" + (f" · {reason}" if reason else "") + (" · par délégation" if via else ""))
    commission_after_validation(v)
    return jsonify(ok=True, status=status)


@app.get("/api/notifications")
@need("lecteur")
def notifications():
    u = g.user["username"]
    pending = store.val_pending() if u in deciders() else 0
    own = store.val_list(user=u, statuses=["en_attente"]) if g.user["role"] == "tresorier" else []
    return jsonify(items=store.notif_list(u), unread=store.notif_unread(u), pending=pending or len(own), flags=user_payload(g.user))


@app.post("/api/notifications/read")
@need("lecteur")
def read_notifications():
    store.notif_mark(g.user["username"], str(body().get("id") or "")[:32] or None, int(time.time()))
    return jsonify(ok=True)


@app.get("/api/gov")
@need("lecteur")
def gov_info():
    if g.user["role"] not in ("president", "tresorier"):
        raise ApiError("Droits insuffisants", 403)
    out = {"settings": gov(), "mandate": store.mandate_active(), "mandates": store.mandates()}
    if g.user["role"] == "president":
        out["delegations"] = store.deleg_list()
        out["users"] = [{"username": u["username"], "role": u["role"], "display_name": u["display_name"]} for u in store.users()]
    return jsonify(out)


@app.put("/api/gov/settings")
@need("president")
def set_gov_settings():
    d, st = body(), gov()
    try:
        new = {"seuil": int(d.get("seuil", st["seuil"])), "alert_pct": int(d.get("alert_pct", st["alert_pct"])),
               "delegation_max_days": int(d.get("delegation_max_days", st["delegation_max_days"])),
               "adhesion_fee": int(d.get("adhesion_fee", st["adhesion_fee"])), "cotisation_fee": int(d.get("cotisation_fee", st["cotisation_fee"]))}
    except (TypeError, ValueError):
        raise ApiError("Valeur numérique invalide.")
    if not (0 <= new["seuil"] <= 10**12 and 0 <= new["alert_pct"] <= 100 and 1 <= new["delegation_max_days"] <= 90):
        raise ApiError("Valeur hors limites (seuil ≥ 0, alerte 0–100 %, délégation 1–90 jours).")
    if not (0 <= new["adhesion_fee"] <= 10**7 and 0 <= new["cotisation_fee"] <= 10**7):
        raise ApiError("Frais d'adhésion et cotisation : entre 0 et 10 000 000 FCFA.")
    new["org_contact"] = str(d.get("org_contact", st["org_contact"]))[:200]
    for k in ("rule_depense", "rule_modif", "rule_annul", "rule_exception", "proof_required"):
        new[k] = bool(d.get(k, st[k]))
    (store.update if store.get("config", "gouvernance") else store.add)("config", "gouvernance", new, g.user["username"])
    audit("Règles de validation modifiées", "gouvernance", ", ".join(f"{k}={v}" for k, v in new.items() if st[k] != v) or "aucun changement")
    return jsonify(new)


@app.post("/api/mandates")
@need("president")
def renew_mandate():
    """Installe le bureau : président et trésorier prennent fonction ensemble ; l'ancien mandat est clos en même temps."""
    d = body()
    ref = str(d.get("reference", "")).strip()[:40]
    start, end = parse_date(d.get("start_date"), "Date de début"), parse_date(d.get("end_date"), "Date de fin")
    pres, trea = str(d.get("president", "")).strip().lower(), str(d.get("treasurer", "")).strip().lower()
    if not ref:
        raise ApiError("La référence du mandat est obligatoire.")
    if end <= start:
        raise ApiError("La date de fin doit suivre la date de début.")
    users = {u["username"]: u for u in store.users()}
    if pres not in users or trea not in users:
        raise ApiError("Choisissez deux comptes existants.")
    if pres == trea:
        raise ApiError("Le président et le trésorier doivent être deux personnes différentes.")
    if pres != g.user["username"] and d.get("confirm_demotion") is not True:
        raise ApiError("Vous ne serez plus président après cette opération : confirmation requise.", 409, {"needs_confirm": True})
    roles = [(pres, "president"), (trea, "tresorier")]
    for u in users.values():  # un seul président et un seul trésorier en fonction
        if u["role"] in ("president", "tresorier") and u["username"] not in (pres, trea):
            roles.append((u["username"], "lecteur"))
    old = [u for u in users.values() if u["role"] in ("president", "tresorier") and u["username"] not in (pres, trea)]
    txt = f"{ref} ({dfr_(start)} → {dfr_(end)})"
    m = {"id": uuid.uuid4().hex[:12], "reference": ref, "start_date": start.isoformat(), "end_date": end.isoformat(), "president": pres, "treasurer": trea}
    notes = [([pres], "mandat", "Prise de fonction", f"Vous êtes président pour le mandat {txt}."),
             ([trea], "mandat", "Prise de fonction", f"Vous êtes trésorier pour le mandat {txt}.")]
    if old:
        notes.append(([u["username"] for u in old], "mandat", "Fin de mandat", f"Votre fonction s'est achevée avec l'installation du mandat {txt}."))
    try:
        store.mandate_install(m, g.user["username"], int(time.time()), roles, notes)
    except ValueError:
        raise ApiError("Des demandes de validation sont encore en attente : traitez-les avant de renouveler le bureau.", 409)
    (store.update if store.get("config", "mandat") else store.add)("config", "mandat", {"v": ref}, g.user["username"])
    audit("Bureau installé (mandat)", pres, f"{txt} · président {pres} · trésorier {trea}")
    return jsonify(ok=True, mandate=m), 201


def dfr_(d):
    return d.strftime("%d/%m/%Y")


@app.post("/api/delegations")
@need("president")
def create_delegation():
    d, st = body(), gov()
    who, reason = str(d.get("delegate", "")).strip().lower(), str(d.get("reason", "")).strip()[:300]
    try:
        days = int(d.get("days"))
    except (TypeError, ValueError):
        raise ApiError("Durée invalide.")
    row = next((u for u in store.users() if u["username"] == who), None)
    if not row or row["role"] in ("president", "tresorier"):
        raise ApiError("Le délégué doit être un compte existant, ni le président ni le trésorier.")
    if not (1 <= days <= st["delegation_max_days"]):
        raise ApiError(f"Durée : de 1 à {st['delegation_max_days']} jours.")
    if len(reason) < 5:
        raise ApiError("Le motif de la délégation est obligatoire.")
    if store.deleg_active(int(time.time()), who):
        raise ApiError("Ce compte a déjà une délégation en cours.", 409)
    now = int(time.time())
    until = datetime.fromtimestamp(now + days * 86400, timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
    did = uuid.uuid4().hex[:12]
    store.deleg_create({"id": did, "delegate": who, "starts_at": now, "ends_at": now + days * 86400, "reason": reason, "by": g.user["username"], "until_txt": until})
    audit("Délégation de validation accordée", who, f"{days} jour(s) · {reason}")
    return jsonify(id=did), 201


@app.delete("/api/delegations/<did>")
@need("president")
def revoke_delegation(did):
    if not store.deleg_revoke(did, g.user["username"], int(time.time())):
        raise ApiError("Délégation introuvable ou déjà terminée.", 404)
    audit("Délégation révoquée", did)
    return jsonify(ok=True)


# ================================================================== reçus de paiement, adhésions et cotisations
FIN_MODES = ["Espèces", "Orange Money", "MTN Money", "Wave", "Virement", "Chèque"]
RECEIPT_KINDS = {"adhesion": "Adhésion", "cotisation": "Cotisation annuelle", "autre": "Autre paiement"}
PERIOD_RE = re.compile(r"^\d{4}(-\d{4})?$")


def current_exercice():
    return str(datetime.now(timezone.utc).year)


def display_of(u):
    return (u.get("display_name") or "").strip() or " ".join(w.capitalize() for w in re.split(r"[._\-\s]+", u["username"]) if w) or u["username"]


def treasury_only(msg="Seule la trésorerie peut enregistrer les adhésions, les cotisations et émettre des reçus."):
    if not can_write_finances(g.user["role"]):
        raise ApiError(msg, 403)


def member_paid(m, period):
    """Montant déjà payé pour l'exercice demandé (la fiche garde l'exercice auquel se rapportent attendu / payé)."""
    ex = (m.get("exercice") or "").strip()
    return int(m.get("paye") or 0) if (ex == period or (ex == "" and period == current_exercice())) else 0


def member_paid_period(m, mid, period):
    """Déjà payé pour un exercice : la fiche si elle porte cet exercice, sinon les reçus valides (la fiche ne garde qu'un exercice)."""
    ex = (m.get("exercice") or "").strip()
    if ex == period or (ex == "" and period == current_exercice()):
        return int(m.get("paye") or 0)
    return sum(int(r["amount"]) for r in store.receipt_cotisations(mid) if r["period"] == period and r["status"] == "valide")


def receipt_out(r, names):
    out = {k: r[k] for k in ("id", "number", "kind", "member_id", "payer", "phone", "mode", "period", "label", "pay_date", "issued_by",
                             "issued_at", "status", "cancelled_by", "cancelled_at", "cancel_reason", "notes")}
    out.update(amount=int(r["amount"]), due_after=None if r["due_after"] is None else int(r["due_after"]),
               issued_by_name=names.get(r["issued_by"], r["issued_by"]))
    return out


# ---------------------------------------------------------------- cotisations par exercice, impayés et relances
COTIS_SORTIS = ("Ancien membre",)  # ne doivent plus de cotisation (sauf s'ils ont payé pour l'exercice regardé)


def cotisation_report(members, receipts, fee, exercice, cur, relances):
    """Situation de chaque membre pour un exercice. Aucune table en plus : tout vient des fiches et des reçus.
    - exercice porté par la fiche (le plus récent) : la fiche fait foi (reçus ET saisies manuelles d'avant les reçus) ;
    - autre exercice : somme des reçus valides ; tarif de l'époque = plus grand « payé + reste dû » vu sur un reçu, annulé ou non."""
    by = {}
    for r in receipts:
        e = by.setdefault((r["member_id"], r["period"] or ""), {"paid": 0, "fee": 0, "last": ""})
        e["fee"] = max(e["fee"], int(r["amount"]) + int(r["due_after"] or 0))
        if r["status"] == "valide":
            e["paid"] += int(r["amount"])
            e["last"] = max(e["last"], r["pay_date"] or "")
    years = {}
    for (mid, per) in by:
        years.setdefault(mid, set()).add(per)

    def figures(mid, m, per):
        ex = (m.get("exercice") or "").strip()
        if ex == per or (ex == "" and per == cur):
            paye, attendu, last = int(m.get("paye") or 0), int(m.get("attendu") or 0) or fee, (by.get((mid, per)) or {}).get("last", "")
        else:
            e = by.get((mid, per))
            paye, attendu, last = (e["paid"], e["fee"] or fee, e["last"]) if e else (0, fee, "")
        reste = max(0, attendu - paye)
        return {"exercice": per, "paye": paye, "attendu": attendu, "reste": reste, "last_pay": last,
                "etat": "a_jour" if reste == 0 else ("partiel" if paye > 0 else "impaye")}

    end_year = int(exercice[-4:])
    items, all_years = [], {cur}
    for mid, m in members:
        mine = set(years.get(mid, ()))
        ex = (m.get("exercice") or "").strip() or cur
        mine.add(ex)
        all_years |= mine
        now = figures(mid, m, exercice)
        ay = str(m.get("date_adhesion") or "")[:4]
        if now["paye"] == 0 and (m.get("statut") in COTIS_SORTIS or (ay.isdigit() and int(ay) > end_year)):
            continue  # pas encore membre à l'époque, ou plus membre
        rel = relances.get(mid) or {}
        items.append({"id": mid, "nom": m.get("nom", ""), "prenoms": m.get("prenoms", ""), "telephone": m.get("telephone", ""),
                      "statut": m.get("statut", ""), "date_adhesion": m.get("date_adhesion", ""), **now,
                      "relance_count": int(rel.get("count") or 0), "relance_last": rel.get("last", ""),
                      "hist": sorted((figures(mid, m, y) for y in mine), key=lambda x: x["exercice"], reverse=True)})
    items.sort(key=lambda x: (x["nom"].lower(), x["prenoms"].lower()))
    attendu = sum(i["attendu"] for i in items)
    encaisse = sum(min(i["paye"], i["attendu"]) for i in items)  # un trop-perçu ne compense pas l'impayé d'un autre membre
    totals = {"membres": len(items), "a_jour": sum(i["etat"] == "a_jour" for i in items), "partiel": sum(i["etat"] == "partiel" for i in items),
              "impaye": sum(i["etat"] == "impaye" for i in items), "attendu": attendu, "encaisse": encaisse,
              "reste": sum(i["reste"] for i in items), "taux": round(100 * encaisse / attendu) if attendu else 100}
    return {"items": items, "totals": totals, "exercices": sorted(all_years, reverse=True)}


def cotisations_access():
    if g.user["role"] not in ("president", "tresorier"):
        raise ApiError("Droits insuffisants", 403)


@app.get("/api/cotisations")
@need("lecteur")
def list_cotisations():
    cotisations_access()
    cur = current_exercice()
    ex = str(request.args.get("exercice") or cur).strip()
    if not PERIOD_RE.match(ex):
        raise ApiError("Exercice invalide (ex. 2026 ou 2026-2027).")
    st = gov()
    rep = cotisation_report(store.col("membres"), store.receipt_cotisations(), st["cotisation_fee"], ex, cur, store.get("config", "relances:" + ex) or {})
    return no_store(jsonify(exercice=ex, current=cur, fee=st["cotisation_fee"], org_contact=st["org_contact"], **rep))


@app.post("/api/cotisations/relance")
@need("lecteur")
def relance_cotisation():
    """Note qu'un rappel a été envoyé (le message lui-même part depuis le téléphone de la personne : WhatsApp ou copie)."""
    cotisations_access()
    d = body()
    mid, ex = str(d.get("member_id", "")), str(d.get("exercice") or current_exercice()).strip()
    if not PERIOD_RE.match(ex):
        raise ApiError("Exercice invalide.")
    m = store.get("membres", mid)
    if m is None:
        raise ApiError("Membre introuvable.", 404)
    key = "relances:" + ex
    doc = store.get("config", key)
    new = {"count": int((doc or {}).get(mid, {}).get("count") or 0) + 1, "last": datetime.now(timezone.utc).date().isoformat(), "by": g.user["username"]}
    (store.update if doc is not None else store.add)("config", key, {**(doc or {}), mid: new}, g.user["username"])
    audit("Relance de cotisation", f"{m.get('nom', '')} {m.get('prenoms', '')}".strip(), f"Exercice {ex} · rappel n°{new['count']}")
    return jsonify(ok=True, count=new["count"], last=new["last"])


RECEIPT_KINDS = ("adhesion", "cotisation", "autre")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@app.get("/api/receipts")
@need("lecteur")
def list_receipts():
    """Une page de reçus (filtres appliqués par le serveur) + des totaux calculés sur l'ensemble des reçus."""
    if g.user["role"] not in ("president", "tresorier"):
        raise ApiError("Droits insuffisants", 403)
    a = request.args
    kind, status, dfrom, dto, q = (a.get(k, "").strip() for k in ("kind", "status", "from", "to", "q"))
    if kind and kind not in RECEIPT_KINDS:
        raise ApiError("Nature de reçu invalide.")
    if status and status not in ("valide", "annule"):
        raise ApiError("Statut invalide.")
    if any(x and not DATE_RE.match(x) for x in (dfrom, dto)):
        raise ApiError("Date invalide (AAAA-MM-JJ).")
    if len(q) > 100:
        raise ApiError("Recherche trop longue.")
    try:
        limit, offset = min(max(int(a.get("limit", 50)), 1), 200), max(int(a.get("offset", 0)), 0)
    except ValueError:
        raise ApiError("Pagination invalide.")
    rows, total = store.receipt_search(kind, status, dfrom, dto, q, limit, offset)
    year = current_exercice()
    paid, every = store.receipt_totals(year)
    by_kind = {r["kind"]: (int(r["n"]), int(r["total"])) for r in paid}
    counts = {"total": sum(int(r["n"]) for r in every), "annule": sum(int(r["n"]) for r in every if r["status"] == "annule"),
              **{k: sum(int(r["n"]) for r in every if r["kind"] == k) for k in RECEIPT_KINDS}}
    stats = {"year": year, "emis": sum(n for n, _ in by_kind.values()), "encaisse": sum(t for _, t in by_kind.values()),
             **{k: by_kind.get(k, (0, 0))[1] for k in RECEIPT_KINDS}}
    names, st, m = {u["username"]: display_of(u) for u in store.users()}, gov(), store.mandate_active()
    return no_store(jsonify(items=[receipt_out(r, names) for r in rows], total=total, limit=limit, offset=offset, counts=counts, stats=stats,
                            exercice=year, fees={"adhesion": st["adhesion_fee"], "cotisation": st["cotisation_fee"]},
                            org={"contact": st["org_contact"], "mandate": m["reference"] if m else ""},
                            can_issue=can_write_finances(g.user["role"])))


@app.post("/api/receipts")
@need("contributeur")
def issue_receipt():
    """Émet un reçu (adhésion d'un nouveau membre, cotisation annuelle, autre paiement) et enregistre la recette : tout ou rien."""
    treasury_only()
    d, st = body(), gov()
    rq0 = str(d.get("request_id", ""))[:40]
    if rq0:  # même demande renvoyée (double clic, réseau lent) : on rend les reçus déjà émis, sans rien dupliquer
        done = store.receipt_by_request(rq0)
        if done:
            names = {u["username"]: display_of(u) for u in store.users()}
            return jsonify(items=[receipt_out(r, names) for r in done]), 200
    kind = d.get("kind")
    if kind not in RECEIPT_KINDS:
        raise ApiError("Type de reçu inconnu.")
    if d.get("mode") not in FIN_MODES:
        raise ApiError("Mode de paiement invalide.")
    mode = d["mode"]
    ref = " ".join(str(d.get("reference", "")).split())[:60]  # n° de transaction Mobile Money / chèque (facultatif)
    if ref:
        check_finance_links({"reference": ref})
    pay_date = parse_date(d.get("pay_date"), "Date du paiement")
    if pay_date > datetime.now(timezone.utc).date() + timedelta(days=1):
        raise ApiError("La date du paiement ne peut pas être dans le futur.")
    try:
        amount = int(d.get("amount"))
    except (TypeError, ValueError):
        raise ApiError("Montant invalide.")
    if not 0 < amount <= 10**9:
        raise ApiError("Le montant doit être supérieur à zéro.")
    notes, rq = str(d.get("notes", "")).strip()[:300], (str(d.get("request_id", ""))[:40] or None)
    fee_a, fee_c = st["adhesion_fee"], st["cotisation_fee"]
    period = str(d.get("period") or current_exercice()).strip()
    if kind != "autre" and not PERIOD_RE.match(period):
        raise ApiError("Exercice invalide (ex. 2026 ou 2026-2027).")

    def fin(number, payer, categorie, montant):  # la recette liée, repérée par le numéro du reçu
        return {**clean("finances", {"date": pay_date.isoformat(), "type": "Recette", "categorie": categorie, "montant": montant,
                                      "libelle": f"Reçu {number} — {payer}", "mode": mode, "reference": ref}, strict=True), "_recu": number}

    specs = []
    if kind == "adhesion":
        if amount != fee_a:
            raise ApiError(f"Le montant de l'adhésion est fixé à {fcfa(fee_a)}.")
        nm = d.get("member") if isinstance(d.get("member"), dict) else {}
        if not str(nm.get("nom", "")).strip():
            raise ApiError("Le nom du nouveau membre est obligatoire.")
        cot = 0
        if d.get("with_cotisation"):
            try:
                cot = int(d.get("cotisation_amount") or fee_c)
            except (TypeError, ValueError):
                raise ApiError("Montant de cotisation invalide.")
            if not 0 < cot <= fee_c:
                raise ApiError(f"La cotisation annuelle est de {fcfa(fee_c)} au maximum.")
        mid = uuid.uuid4().hex[:12]
        member = clean("membres", {**{k: nm.get(k, "") for k in ("nom", "prenoms", "promotion", "telephone", "fonction")}, "statut": "Actif",
                                    "attendu": fee_c, "paye": cot, "exercice": period, "date_adhesion": pay_date.isoformat()}, strict=True)
        if not d.get("confirm_duplicate"):
            key = lambda x: (str(x.get("nom", "")).strip().lower(), str(x.get("prenoms", "")).strip().lower())
            if any(key(x) == key(member) for _, _, x in [r for r in store.records() if r[0] == "membres"]):
                raise ApiError("Un membre portant ce nom existe déjà : utilisez le renouvellement de cotisation, ou confirmez qu'il s'agit d'une autre personne.",
                               409, {"duplicate": True})
        payer = f"{member['nom']} {member['prenoms']}".strip()
        f1, f2 = uuid.uuid4().hex[:12], uuid.uuid4().hex[:12]
        specs.append({"id": uuid.uuid4().hex[:12], "request_id": rq, "kind": "adhesion", "member_id": mid, "payer": payer, "phone": member["telephone"],
                      "amount": fee_a, "mode": mode, "period": "", "label": "Frais d'adhésion", "pay_date": pay_date.isoformat(), "finance_id": f1, "notes": notes,
                      "ops": lambda n: [("create", "membres", mid, member), ("create", "finances", f1, fin(n, payer, "Adhésions", fee_a))]})
        if cot:
            specs.append({"id": uuid.uuid4().hex[:12], "request_id": f"{rq}:c" if rq else None, "kind": "cotisation", "member_id": mid, "payer": payer,
                          "phone": member["telephone"], "amount": cot, "mode": mode, "period": period, "label": f"Cotisation annuelle {period}",
                          "pay_date": pay_date.isoformat(), "finance_id": f2, "due_after": fee_c - cot, "notes": notes,
                          "ops": lambda n: [("create", "finances", f2, fin(n, payer, "Cotisations", cot))]})
    elif kind == "cotisation":
        m = store.get("membres", str(d.get("member_id", "")))
        if m is None:
            raise ApiError("Membre introuvable.", 404)
        paid = member_paid_period(m, str(d.get("member_id", "")), period)
        due = max(0, fee_c - paid)
        if due <= 0:
            raise ApiError(f"Ce membre est déjà à jour pour l'exercice {period}.", 409)
        if amount > due:
            raise ApiError(f"Le montant dépasse le reste dû ({fcfa(due)}) pour l'exercice {period}.")
        newm = clean("membres", {**m, "attendu": fee_c, "paye": paid + amount, "exercice": period,
                                  "statut": "Actif" if paid + amount >= fee_c else m.get("statut", "")})
        payer, mid, fid = f"{m.get('nom', '')} {m.get('prenoms', '')}".strip(), str(d["member_id"]), uuid.uuid4().hex[:12]
        specs.append({"id": uuid.uuid4().hex[:12], "request_id": rq, "kind": "cotisation", "member_id": mid, "payer": payer, "phone": m.get("telephone", ""),
                      "amount": amount, "mode": mode, "period": period, "label": f"Cotisation annuelle {period}", "pay_date": pay_date.isoformat(),
                      "finance_id": fid, "due_after": due - amount, "notes": notes,
                      "ops": lambda n: [("update", "membres", mid, newm), ("create", "finances", fid, fin(n, payer, "Cotisations", amount))]})
    else:
        payer, label = str(d.get("payer", "")).strip()[:120], str(d.get("label", "")).strip()[:200]
        if not payer or not label:
            raise ApiError("Le nom du payeur et l'objet du paiement sont obligatoires.")
        cat, fid = str(d.get("categorie", "")).strip()[:60] or "Autres recettes", uuid.uuid4().hex[:12]
        specs.append({"id": uuid.uuid4().hex[:12], "request_id": rq, "kind": "autre", "member_id": None, "payer": payer, "phone": str(d.get("phone", ""))[:40],
                      "amount": amount, "mode": mode, "period": "", "label": label, "pay_date": pay_date.isoformat(), "finance_id": fid, "notes": notes,
                      "ops": lambda n: [("create", "finances", fid, fin(n, payer, cat, amount))]})
    rows = store.receipt_issue(specs, g.user["username"], int(time.time()))
    names = {u["username"]: display_of(u) for u in store.users()}
    for r in rows:
        audit("Reçu émis", r["number"], f"{r['label']} · {fcfa(r['amount'])} · {r['payer']}")
    return jsonify(items=[receipt_out(r, names) for r in rows]), 201


@app.post("/api/receipts/<rid>/cancel")
@need("contributeur")
def cancel_receipt(rid):
    """Annule un reçu (jamais supprimé : la numérotation reste continue). Motif obligatoire ; le président est informé."""
    treasury_only()
    reason = str(body().get("reason", "")).strip()[:300]
    if len(reason) < 5:
        raise ApiError("Le motif d'annulation est obligatoire (5 caractères minimum).")
    r = store.receipt_get(rid)
    if not r:
        raise ApiError("Reçu introuvable", 404)
    if r["status"] != "valide":
        raise ApiError("Ce reçu est déjà annulé.", 409)
    ops = []
    if r["finance_id"] and store.get("finances", r["finance_id"]) is not None:
        ops.append(("delete", "finances", r["finance_id"]))
    m = store.get("membres", r["member_id"]) if r["member_id"] else None
    if m is not None:
        if r["kind"] == "cotisation":
            ex = (m.get("exercice") or "").strip()
            if not (ex == r["period"] or (ex == "" and r["period"] == current_exercice())):
                raise ApiError("Un paiement plus récent existe pour ce membre : annulez d'abord les reçus plus récents.", 409)
            ops.append(("update", "membres", r["member_id"], clean("membres", {**m, "paye": max(0, int(m.get("paye") or 0) - int(r["amount"]))})))
        elif r["kind"] == "adhesion" and (m.get("date_adhesion") or "") == r["pay_date"]:
            ops.append(("update", "membres", r["member_id"], clean("membres", {**m, "date_adhesion": ""})))
    notes = [(store.users_by_role("president"), "financiere", "Reçu annulé", f"{r['number']} · {fcfa(r['amount'])} · {r['payer']} — motif : {reason}")]
    try:
        res = store.receipt_cancel(rid, g.user["username"], int(time.time()), reason, ops, notes)
    except LookupError:
        raise ApiError("Les données liées à ce reçu ont changé : réessayez.", 409)
    if res != "ok":
        raise ApiError("Ce reçu est déjà annulé.", 409)
    audit("Reçu annulé", r["number"], f"{fcfa(r['amount'])} · {r['payer']} · {reason}")
    return jsonify(ok=True)


# ================================================================== partenaires : photos, sollicitations, contributions
SOL_STATUS = {"en_attente": "En attente de réponse", "acceptee": "Acceptée", "refusee": "Refusée", "engagement": "Engagement de contribution confirmé",
              "partielle": "Partiellement payée", "payee": "Entièrement payée"}
SOL_MANUAL = ("en_attente", "acceptee", "refusee", "engagement")  # « partielle » et « payée » suivent automatiquement les encaissements
PARTNER_CAT = "Contributions partenaires"
PHOTO_MAX = 2 * 1024 * 1024


def money(v, label_="Montant", minimum=0):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ApiError(f"{label_} invalide.")
    if not (minimum <= n <= 10**12):
        raise ApiError(f"{label_} invalide.")
    return n


def names_map():
    return {u["username"]: display_of(u) for u in store.users()}


def sol_out(r, names):
    return {**{k: r[k] for k in ("id", "partner_id", "sent_date", "motif", "status", "response_date", "response_note", "created_by", "created_at", "updated_by", "updated_at")},
            "amount_requested": int(r["amount_requested"]), "amount_promised": int(r["amount_promised"]), "collected": int(r["collected"]),
            "updated_by_name": names.get(r["updated_by"], r["updated_by"])}


def ctb_out(r, names):
    return {**{k: r[k] for k in ("id", "number", "partner_id", "solicitation_id", "received_date", "motif", "mode", "notes", "status", "recorded_by", "recorded_at",
                                  "cancelled_by", "cancelled_at", "cancel_reason", "replaces")},
            "amount": int(r["amount"]), "recorded_by_name": names.get(r["recorded_by"], r["recorded_by"])}


def not_future(d, label_):
    if d > datetime.now(timezone.utc).date() + timedelta(days=1):
        raise ApiError(f"{label_} ne peut pas être dans le futur.")


def unpublish_partner_if_needed(pid, partner):
    """Le logo est affiché sur le site : changé par quelqu'un d'autre que le président, il repasse hors ligne jusqu'à revalidation."""
    if partner.get("publie") == "Oui" and g.user["role"] != "president":
        store.update("partenaires", pid, {**partner, "publie": "Non"}, g.user["username"])
        audit(RETRAIT_PUBLIC["partenaires"], "partenaires", partner.get("nom", ""))


@app.get("/api/partners/<pid>/photo")
@need("lecteur")
def partner_photo(pid):
    rec = store.photo_get(pid)
    if not rec:
        raise ApiError("Aucune photo", 404)
    r = Response(base64.b64decode(rec["b64"]), mimetype=rec["mime"])
    r.headers["Cache-Control"] = "private, no-cache"
    r.set_etag(rec["v"])
    return r.make_conditional(request)


@app.put("/api/partners/<pid>/photo")
@need("contributeur")
def set_partner_photo(pid):
    partner = store.get("partenaires", pid)
    if partner is None:
        raise ApiError("Partenaire introuvable", 404)
    f = request.files.get("file")
    if not f:
        raise ApiError("Aucun fichier reçu.")
    raw = f.read(PHOTO_MAX + 1)
    if len(raw) > PHOTO_MAX:
        raise ApiError("Image trop lourde : 2 Mo maximum.")
    mime = sniff_image(raw)
    if not mime:
        raise ApiError("Format non pris en charge : utilisez une image PNG, JPG ou WebP.")
    v = secrets.token_hex(4)
    store.photo_put(pid, mime, base64.b64encode(raw).decode(), v, g.user["username"], int(time.time()))
    audit("Photo de partenaire enregistrée", "partenaires", partner.get("nom", ""))
    unpublish_partner_if_needed(pid, partner)
    return jsonify(ok=True, v=v)


@app.delete("/api/partners/<pid>/photo")
@need("contributeur")
def delete_partner_photo(pid):
    partner = store.get("partenaires", pid)
    if not store.photo_delete(pid):
        raise ApiError("Aucune photo à supprimer", 404)
    audit("Photo de partenaire supprimée", "partenaires", (partner or {}).get("nom", ""))
    if partner:
        unpublish_partner_if_needed(pid, partner)
    return jsonify(ok=True)


@app.get("/api/partners/overview")
@need("lecteur")
def partners_overview():
    names = names_map()
    return no_store(jsonify(solicitations=[sol_out(r, names) for r in store.sol_list()], contributions=[ctb_out(r, names) for r in store.ctb_list()],
                            photos=store.photo_versions(), statuses=SOL_STATUS, can_collect=can_write_finances(g.user["role"])))


@app.get("/api/partners/<pid>/history")
@need("lecteur")
def partner_history(pid):
    names = names_map()
    return no_store(jsonify(events=[{**{k: e[k] for k in ("id", "solicitation_id", "at", "by_user", "kind", "detail")}, "amount": None if e["amount"] is None else int(e["amount"]),
                                     "by_name": names.get(e["by_user"], e["by_user"])} for e in store.events(pid)]))


def sol_fields(d, partner, old=None):
    """Valeurs validées d'une sollicitation (création ou modification)."""
    base = old or {}
    sent = parse_date(d.get("sent_date", base.get("sent_date") or datetime.now(timezone.utc).date().isoformat()), "Date d'envoi")
    not_future(sent, "La date d'envoi")
    motif = str(d.get("motif", base.get("motif", ""))).strip()[:300]
    if len(motif) < 3:
        raise ApiError("Le motif de la sollicitation est obligatoire.")
    requested = money(d.get("amount_requested", base.get("amount_requested", 0)), "Montant sollicité", 1)
    promised = money(d.get("amount_promised", base.get("amount_promised", 0)) or 0, "Montant promis")
    return sent.isoformat(), motif, requested, promised


@app.post("/api/solicitations")
@need("contributeur")
def create_solicitation():
    d = body()
    partner = store.get("partenaires", str(d.get("partner_id", "")))
    if partner is None:
        raise ApiError("Partenaire introuvable", 404)
    sent, motif, requested, promised = sol_fields(d, partner)
    status = d.get("status") or "en_attente"
    if status not in SOL_MANUAL:
        raise ApiError("Statut invalide.")
    if status == "engagement" and promised <= 0:
        raise ApiError("Indiquez le montant promis pour confirmer l'engagement.")
    resp = str(d.get("response_date") or "")
    if status != "en_attente":
        resp = parse_date(resp or sent, "Date de réponse").isoformat()
    sid = uuid.uuid4().hex[:12]
    store.sol_create({"id": sid, "partner_id": d["partner_id"], "sent_date": sent, "motif": motif, "amount_requested": requested, "amount_promised": promised,
                      "status": status, "response_date": resp, "response_note": str(d.get("response_note", "")).strip()[:500]}, g.user["username"], int(time.time()))
    audit("Sollicitation enregistrée", partner.get("nom", ""), f"{fcfa(requested)} · {motif}")
    return jsonify(id=sid), 201


@app.put("/api/solicitations/<sid>")
@need("contributeur")
def update_solicitation(sid):
    s = store.sol_get(sid)
    if not s:
        raise ApiError("Sollicitation introuvable", 404)
    d = body()
    sent, motif, requested, promised = sol_fields(d, None, s)
    collected, old_status = int(s["collected"]), s["status"]
    status = d.get("status", old_status)
    note = str(d.get("response_note", s["response_note"] or "")).strip()[:500]
    if status != old_status:
        if status not in SOL_MANUAL:
            raise ApiError("Les statuts « partiellement payée » et « entièrement payée » suivent automatiquement les contributions encaissées.")
        if collected > 0:
            raise ApiError("Des contributions ont déjà été encaissées : le statut suit les paiements.", 409)
    if status == "refusee" and collected > 0:
        raise ApiError("Impossible de marquer comme refusée une sollicitation déjà payée en partie.", 409)
    if status == "engagement" and promised <= 0:
        raise ApiError("Indiquez le montant promis pour confirmer l'engagement.")
    if collected > requested and promised == 0:
        raise ApiError("Le montant sollicité ne peut pas être inférieur aux sommes déjà encaissées.")
    resp = s["response_date"] or ""
    if status != old_status and status != "en_attente":
        resp = parse_date(d.get("response_date") or datetime.now(timezone.utc).date().isoformat(), "Date de réponse").isoformat()
    new = {"partner_id": s["partner_id"], "sent_date": sent, "motif": motif, "amount_requested": requested, "amount_promised": promised, "status": status,
           "response_date": resp, "response_note": note}
    ev = []
    if status != old_status:
        ev.append(("statut", f"{SOL_STATUS[old_status]} → {SOL_STATUS[status]}" + (f" · {note}" if note else ""), None))
    elif note != (s["response_note"] or ""):
        ev.append(("reponse", f"Réponse / remarque : {note}", None))
    if promised != int(s["amount_promised"]):
        ev.append(("promesse", f"Montant promis : {int(s['amount_promised'])} → {promised} FCFA", promised))
    if (motif, requested, sent) != (s["motif"], int(s["amount_requested"]), s["sent_date"]):
        ev.append(("modification", f"Sollicitation modifiée : {motif} · {requested} FCFA · envoyée le {sent}", requested))
    store.sol_apply(sid, new, ev, g.user["username"], int(time.time()))
    audit("Sollicitation modifiée", sid, f"{SOL_STATUS[status]} · promis {fcfa(promised)}")
    return jsonify(ok=True)


@app.delete("/api/solicitations/<sid>")
@need("president")
def delete_solicitation(sid):
    s = store.sol_get(sid)
    if not s:
        raise ApiError("Sollicitation introuvable", 404)
    if any(c["solicitation_id"] == sid for c in store.ctb_list(s["partner_id"])):
        raise ApiError("Des contributions sont liées à cette sollicitation : elle fait partie de l'historique financier et ne peut pas être supprimée.", 409)
    store.sol_delete(sid)
    audit("Sollicitation supprimée", sid, f"{s['motif']} · {fcfa(s['amount_requested'])}")
    return jsonify(ok=True)


def ctb_spec(d, partner, sol, cid, rq, collected_other=0, replaces_fid=""):
    """Contribution validée + écriture de recette liée (catégorie dédiée, références partenaire / sollicitation)."""
    amount = money(d.get("amount"), "Montant", 1)
    rec = parse_date(d.get("received_date"), "Date de réception")
    not_future(rec, "La date de réception")
    mode = d.get("mode")
    if mode not in FIN_MODES:
        raise ApiError("Mode de paiement invalide.")
    motif = str(d.get("motif") or (sol["motif"] if sol else "")).strip()[:300]
    if len(motif) < 3:
        raise ApiError("Le motif de la contribution est obligatoire.")
    # référence : celle qui est envoyée ; en correction, celle de l'écriture remplacée si rien n'est envoyé
    ref = " ".join(str(d["reference"] if "reference" in d else (store.get("finances", replaces_fid) or {}).get("reference", "")).split())[:60]
    if ref:
        check_finance_links({"reference": ref}, replaces_fid)
    if sol:
        target = int(sol["amount_promised"] or sol["amount_requested"])
        if collected_other + amount > target and not d.get("confirm_over"):
            raise ApiError(f"Avec ce versement, le total encaissé ({fcfa(collected_other + amount)}) dépasse le montant attendu ({fcfa(target)}).",
                           409, {"over": True, "target": target, "collected": collected_other})
    pid, sid, fid = partner["_id"], sol["id"] if sol else "", uuid.uuid4().hex[:12]
    pname = partner.get("nom", "")

    def ops(number):
        return [("create", "finances", fid, {**clean("finances", {"date": rec.isoformat(), "type": "Recette", "categorie": PARTNER_CAT, "montant": amount,
                                                                "libelle": f"{pname} — {motif}", "mode": mode, "reference": ref}, strict=True),
                                             "_contrib": cid, "_ctb": number, "_partner": pid, "_sol": sid})]
    return {"id": cid, "request_id": rq, "partner_id": pid, "solicitation_id": sid or None, "amount": amount, "received_date": rec.isoformat(), "motif": motif,
            "mode": mode, "notes": str(d.get("notes", "")).strip()[:300], "finance_id": fid, "ops": ops,
            "detail": lambda n: f"Contribution {n} encaissée : {fcfa(amount)} ({motif}) le {rec.isoformat()}",
            "notes_fn": lambda n: [(store.users_by_role("president"), "financiere", "Contribution de partenaire reçue", f"{pname} · {fcfa(amount)} · {motif} ({n})")]}


def partner_and_sol(d):
    pid = str(d.get("partner_id", ""))
    partner = store.get("partenaires", pid)
    if partner is None:
        raise ApiError("Partenaire introuvable", 404)
    partner = {**partner, "_id": pid}
    sol = None
    if d.get("solicitation_id"):
        sol = store.sol_get(str(d["solicitation_id"]))
        if not sol or sol["partner_id"] != pid:
            raise ApiError("Sollicitation introuvable pour ce partenaire.", 404)
        if sol["status"] == "refusee":
            raise ApiError("Cette sollicitation a été refusée : modifiez d'abord la réponse du partenaire.", 409)
    return partner, sol


@app.post("/api/contributions")
@need("contributeur")
def record_contribution():
    """Encaisse une contribution : elle devient une recette dans les finances (catégorie « Contributions partenaires »), en une transaction."""
    treasury_only("Seule la trésorerie enregistre les contributions encaissées : elles alimentent les finances.")
    d = body()
    rq = str(d.get("request_id", ""))[:40] or None
    if rq and store.ctb_by_request(rq):
        return jsonify(contribution=ctb_out(store.ctb_by_request(rq), names_map())), 200
    partner, sol = partner_and_sol(d)
    cid = uuid.uuid4().hex[:12]
    spec = ctb_spec(d, partner, sol, cid, rq, int(sol["collected"]) if sol else 0)
    row = store.ctb_record(spec, g.user["username"], int(time.time()))
    audit("Contribution encaissée", row["number"], f"{partner.get('nom', '')} · {fcfa(row['amount'])} · {row['motif']}")
    return jsonify(contribution=ctb_out(row, names_map())), 201


@app.post("/api/contributions/<cid>/cancel")
@need("contributeur")
def cancel_contribution(cid):
    treasury_only("Seule la trésorerie peut annuler une contribution encaissée.")
    reason = str(body().get("reason", "")).strip()[:300]
    if len(reason) < 5:
        raise ApiError("Le motif d'annulation est obligatoire (5 caractères minimum).")
    c = store.ctb_get(cid)
    if not c:
        raise ApiError("Contribution introuvable", 404)
    if c["status"] != "valide":
        raise ApiError("Cette contribution est déjà annulée.", 409)
    ops = [("delete", "finances", c["finance_id"])] if c["finance_id"] and store.get("finances", c["finance_id"]) is not None else []
    partner = store.get("partenaires", c["partner_id"]) or {}
    notes = [(store.users_by_role("president"), "financiere", "Contribution annulée", f"{c['number']} · {partner.get('nom', '')} · {fcfa(c['amount'])} — motif : {reason}")]
    if store.ctb_cancel(cid, g.user["username"], int(time.time()), reason, ops, notes) != "ok":
        raise ApiError("Cette contribution est déjà annulée.", 409)
    audit("Contribution annulée", c["number"], f"{partner.get('nom', '')} · {fcfa(c['amount'])} · {reason}")
    return jsonify(ok=True)


@app.put("/api/contributions/<cid>")
@need("contributeur")
def correct_contribution(cid):
    """Correction d'une contribution : l'ancienne est annulée (conservée dans l'historique) et la nouvelle prend sa place, en une transaction."""
    treasury_only("Seule la trésorerie peut corriger une contribution encaissée.")
    d = body()
    reason = str(d.get("reason", "")).strip()[:300]
    if len(reason) < 5:
        raise ApiError("Le motif de la correction est obligatoire (5 caractères minimum).")
    c = store.ctb_get(cid)
    if not c:
        raise ApiError("Contribution introuvable", 404)
    if c["status"] != "valide":
        raise ApiError("Seule une contribution valide peut être corrigée.", 409)
    partner, sol = partner_and_sol({**d, "partner_id": c["partner_id"], "solicitation_id": c["solicitation_id"]})
    others = int(sol["collected"]) - int(c["amount"]) if sol else 0
    new_id = uuid.uuid4().hex[:12]
    spec = ctb_spec({**d, "received_date": d.get("received_date") or c["received_date"]}, partner, sol, new_id, None, others, c["finance_id"] or "")
    ops = [("delete", "finances", c["finance_id"])] if c["finance_id"] and store.get("finances", c["finance_id"]) is not None else []
    notes = [(store.users_by_role("president"), "financiere", "Contribution corrigée", f"{c['number']} → {partner.get('nom', '')} · {fcfa(spec['amount'])} — motif : {reason}")]
    row = store.ctb_correct(cid, spec, g.user["username"], int(time.time()), reason, ops, notes)
    if not row:
        raise ApiError("Cette contribution a déjà été modifiée.", 409)
    audit("Contribution corrigée", c["number"], f"{fcfa(c['amount'])} → {fcfa(row['amount'])} · {reason}")
    return jsonify(contribution=ctb_out(row, names_map()))


# ================================================================== coffre des accès (YouTube, TikTok, WhatsApp, Facebook, Gmail…)
PLATFORMS = ["YouTube", "TikTok", "WhatsApp", "Facebook", "Gmail", "Instagram", "X (Twitter)", "LinkedIn", "Autre"]
_vault_key = None


def vault_aead():
    """AES-256-GCM. Clé : VAULT_KEY si définie, sinon dérivée de SECRET_KEY (ne jamais la changer, sinon les accès deviennent illisibles)."""
    global _vault_key
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    except ImportError:
        raise ApiError("Module de chiffrement indisponible sur le serveur.", 503)
    if _vault_key is None:
        material = (os.environ.get("VAULT_KEY") or app.config["SECRET_KEY"]).encode()
        _vault_key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"adepharm-vault-v1", info=b"vault-aes-256-gcm").derive(material)
    return AESGCM(_vault_key)


def vault_seal(text, vid, field):
    """Chiffre un texte. L'identifiant et le champ sont liés au chiffrement : un secret copié d'une ligne à l'autre devient illisible."""
    if not text:
        return ""
    nonce = os.urandom(12)
    return "v1." + base64.urlsafe_b64encode(nonce + vault_aead().encrypt(nonce, text.encode(), f"{vid}:{field}".encode())).decode()


def vault_open(token, vid, field):
    if not token:
        return ""
    try:
        raw = base64.urlsafe_b64decode(token[3:])
        return vault_aead().decrypt(raw[:12], raw[12:], f"{vid}:{field}".encode()).decode()
    except ApiError:
        raise
    except Exception:
        raise ApiError("Cet accès est illisible : la clé de chiffrement (VAULT_KEY / SECRET_KEY) a changé ou la donnée est altérée.", 500)


def vault_public(r):
    return {k: r[k] for k in ("id", "platform", "label", "login", "url", "recovery", "created_by", "created_at", "updated_by", "updated_at")} | {"has_notes": bool(r["has_notes"])}


def vault_fields(d, creating):
    platform = str(d.get("platform", "")).strip()
    label, login = str(d.get("label", "")).strip()[:120], str(d.get("login", "")).strip()[:200]
    url, recovery = str(d.get("url", "")).strip()[:300], str(d.get("recovery", "")).strip()[:200]
    secret, notes = str(d.get("secret", ""))[:500], str(d.get("notes", ""))[:2000]
    if platform not in PLATFORMS:
        raise ApiError("Plateforme non reconnue.")
    if not label:
        raise ApiError("Le nom du compte ou de la chaîne est obligatoire.")
    if url and not url.lower().startswith(("https://", "http://")):
        raise ApiError("Le lien doit commencer par https://")
    if creating and not secret:
        raise ApiError("Le mot de passe (ou code de connexion) est obligatoire.")
    return platform, label, login, url, recovery, secret, notes


def no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/vault")
@need("president")
def vault_list():
    return no_store(jsonify(platforms=PLATFORMS, items=[vault_public(r) for r in store.vault_list()]))


@app.post("/api/vault")
@need("president")
def vault_create():
    platform, label, login, url, recovery, secret, notes = vault_fields(body(), True)
    vid = uuid.uuid4().hex[:16]
    store.vault_add({"id": vid, "platform": platform, "label": label, "login": login, "url": url, "recovery": recovery,
                     "secret_enc": vault_seal(secret, vid, "secret"), "notes_enc": vault_seal(notes, vid, "notes"),
                     "by": g.user["username"], "now": int(time.time())})
    audit("Accès enregistré dans le coffre", platform, label)
    return no_store(jsonify(id=vid)), 201


@app.put("/api/vault/<vid>")
@need("president")
def vault_edit(vid):
    old = store.vault_get(vid)
    if not old:
        raise ApiError("Accès introuvable", 404)
    d = body()
    platform, label, login, url, recovery, secret, notes = vault_fields(d, False)
    store.vault_update({"id": vid, "platform": platform, "label": label, "login": login, "url": url, "recovery": recovery,
                        # champ vide = on conserve la valeur chiffrée existante (les secrets ne sont jamais renvoyés au formulaire)
                        "secret_enc": vault_seal(secret, vid, "secret") if secret else old["secret_enc"],
                        "notes_enc": vault_seal(notes, vid, "notes") if notes else old["notes_enc"],
                        "by": g.user["username"], "now": int(time.time())})
    audit("Accès modifié dans le coffre", platform, label + (" · mot de passe remplacé" if secret else ""))
    return no_store(jsonify(ok=True))


@app.delete("/api/vault/<vid>")
@need("president")
def vault_remove(vid):
    old = store.vault_get(vid)
    if not old or not store.vault_delete(vid):
        raise ApiError("Accès introuvable", 404)
    audit("Accès supprimé du coffre", old["platform"], old["label"])
    return no_store(jsonify(ok=True))


@app.post("/api/vault/<vid>/reveal")
@need("president")
def vault_reveal(vid):
    """Affiche un mot de passe : le président doit retaper SON mot de passe (protège un ordinateur laissé ouvert). Chaque consultation est journalisée."""
    ip, now, me_ = client_ip(), int(time.time()), g.user["username"]
    n, first = store.fail_stat(now - LOGIN_WINDOW, ip, me_)
    if n >= LOGIN_MAX_USER_IP:
        wait = max(1, -(-(first + LOGIN_WINDOW - now) // 60))
        raise ApiError(f"Trop de tentatives. Réessayez dans {wait} minute{'s' if wait > 1 else ''}.", 429)
    row = store.user(me_)
    if not row or not check_password_hash(row["password_hash"], str(body().get("password", ""))):
        store.fail_add(ip, me_, now)
        audit("Consultation d'un accès refusée (mot de passe incorrect)", "coffre", f"IP {ip}")
        raise ApiError("Mot de passe incorrect.", 403)  # 403 : ce n'est pas une session expirée
    store.fail_clear(ip, me_)
    v = store.vault_get(vid)
    if not v:
        raise ApiError("Accès introuvable", 404)
    out = {"secret": vault_open(v["secret_enc"], vid, "secret"), "notes": vault_open(v["notes_enc"], vid, "notes")}
    audit("Mot de passe d'un accès consulté", v["platform"], v["label"])
    return no_store(jsonify(out))


# ================================================================== utilisateurs (administrateur)
# ================================================================== documents & archives
def current_mandat():
    return (store.get("config", "mandat") or {}).get("v") or f"Bureau {datetime.now().year}"


# ================================================================== logo personnalisable (président)
LOGO_MAX = 1024 * 1024  # 1 Mo


def sniff_image(b):
    """Type d'image d'après les premiers octets (on ne fait pas confiance au nom du fichier)."""
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if b.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    return None


def logo_version():
    return (store.get("config", "logo") or {}).get("v", "")


@app.get("/api/logo")
def get_logo():
    rec = store.get("config", "logo")
    if not rec:
        r = send_from_directory("static", "logo.jpg")
        r.headers["Cache-Control"] = "no-cache"
        return r
    r = Response(base64.b64decode(rec["b64"]), mimetype=rec["mime"])
    r.headers["Cache-Control"] = "no-cache"
    r.set_etag(rec["v"])
    return r.make_conditional(request)


@app.put("/api/logo")
@need("president")
def set_logo():
    f = request.files.get("file")
    if not f:
        raise ApiError("Aucun fichier reçu.")
    raw = f.read(LOGO_MAX + 1)
    if len(raw) > LOGO_MAX:
        raise ApiError("Logo trop lourd : 1 Mo maximum.")
    mime = sniff_image(raw)
    if not mime:
        raise ApiError("Format non pris en charge : utilisez une image PNG, JPG ou WebP.")
    rec = {"mime": mime, "b64": base64.b64encode(raw).decode(), "v": secrets.token_hex(4)}
    (store.update if store.get("config", "logo") else store.add)("config", "logo", rec, g.user["username"])
    audit("Logo modifié", "", f.filename or "")
    return jsonify(ok=True, v=rec["v"])


@app.delete("/api/logo")
@need("president")
def reset_logo():
    store.delete("config", "logo")
    audit("Logo rétabli par défaut")
    return jsonify(ok=True)


@app.put("/api/mandat")
@need("president")
def set_mandat():
    v = str(body().get("mandat", "")).strip()[:60]
    if not v:
        raise ApiError("Mandat vide")
    (store.update if store.get("config", "mandat") else store.add)("config", "mandat", {"v": v}, g.user["username"])
    audit("Mandat modifié", "", v)
    return jsonify(mandat=v)


def content_ok(ext, data):
    """Le contenu doit correspondre à l'extension (un HTML renommé en .pdf est refusé)."""
    if ext == "pdf":
        return b"%PDF-" in data[:1024]
    if ext == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext == "webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if ext in ("docx", "xlsx", "pptx", "odt", "ods", "odp", "zip"):
        return data[:4] in (b"PK\x03\x04", b"PK\x05\x06")
    if ext in ("doc", "xls", "ppt"):
        return data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    return b"\x00" not in data[:4096]  # txt, csv


@app.post("/api/files")
@need("lecteur")
def upload():
    f, m = request.files.get("file"), request.form.get("module", "")
    ref = request.form.get("ref_id", "")[:64]
    if m != "commissions" and RANK[g.user["role"]] < RANK["contributeur"]:  # les membres de commission joignent leurs pièces quel que soit leur rôle
        raise ApiError("Droits insuffisants", 403)
    if m not in MODULES:
        raise ApiError("Module inconnu", 404)
    if not allowed(m, g.user["role"]) or (m == "finances" and not can_write_finances(g.user["role"])):
        raise ApiError("Droits insuffisants", 403)
    if not f or not f.filename:
        raise ApiError("Aucun fichier")
    name = os.path.basename(f.filename.replace("\\", "/"))
    if "." in name:
        stem, ext = name.rsplit(".", 1)
        name = stem[:max(1, 149 - len(ext))] + "." + ext[:20]  # 150 caractères au plus, extension conservée
    if "." not in name or name.rsplit(".", 1)[-1].lower() not in FILE_EXT:
        raise ApiError("Type non autorisé (PDF, Word, Excel, PowerPoint, images, CSV, TXT, ZIP).")
    data = f.read(MAX_UP + 1)
    if not data:
        raise ApiError("Fichier vide")
    if len(data) > MAX_UP:
        raise ApiError(f"Fichier trop volumineux (max {MAX_UP // 1048576} Mo).", 413)
    if not content_ok(name.rsplit(".", 1)[-1].lower(), data):
        raise ApiError("Le contenu du fichier ne correspond pas à son extension.")
    if store.files_total() + len(data) > FILES_QUOTA:
        raise ApiError("Espace de stockage des documents plein : contactez l'administrateur.", 507)
    if m == "validations":  # justificatif : seul le trésorier, sur son brouillon
        v = store.val_get(ref)
        if g.user["role"] != "tresorier" or not v or v["requested_by"] != g.user["username"]:
            raise ApiError("Droits insuffisants", 403)
        if v["status"] != "brouillon":
            raise ApiError("Une demande soumise ne peut plus être modifiée.", 409)
    elif m == "commissions":  # pièce d'un bilan ou d'une requête : membres de la commission, tant que l'élément est modifiable
        if com_file_ref(ref) is None:
            raise ApiError("Élément introuvable", 404)
        if not com_file_edit(ref):
            raise ApiError("Droits insuffisants, ou élément déjà envoyé : il ne peut plus recevoir de pièces.", 403)
    elif ref and m != "general" and store.get(m, ref) is None:
        raise ApiError("Élément introuvable", 404)
    meta = {"id": uuid.uuid4().hex[:16], "module": m, "ref_id": ref, "name": name, "size": len(data),
            "mime": mimetypes.guess_type(name)[0] or "application/octet-stream",
            "mandat": current_mandat(), "note": request.form.get("note", "")[:300], "by": g.user["username"]}
    store.file_add(meta, data)
    audit("Document ajouté", m, name)
    return jsonify(id=meta["id"], name=name), 201


@app.get("/api/files")
@need("lecteur")
def list_files():
    out = []
    mod, ref = request.args.get("module"), request.args.get("ref")
    if mod == "validations":
        v = store.val_get(ref or "")
        if not v or not val_access(v):
            raise ApiError("Demande introuvable", 404)
    if mod == "commissions" and not com_file_view(ref or ""):
        raise ApiError("Élément introuvable", 404)
    for r in store.files(mod, ref):
        if r["module"] == "commissions":
            ok = com_file_view(r["ref_id"])
        else:
            ok = (r["module"] == "validations" and mod == "validations") or allowed(r["module"], g.user["role"])
        if ok:
            r["uploaded_at"] = str(r["uploaded_at"])[:16]
            out.append(r)
    return jsonify(out)


@app.get("/api/files/<fid>")
@need("lecteur")
def download(fid):
    f = store.file_get(fid)
    if f and f["module"] == "validations":
        v = store.val_get(f["ref_id"])
        ok = bool(v and val_access(v))
    elif f and f["module"] == "commissions":
        ok = com_file_view(f["ref_id"])
    else:
        ok = bool(f and allowed(f["module"], g.user["role"]))
    if not f or f["removed"] or not ok:
        raise ApiError("Document introuvable", 404)
    ext = f["name"].rsplit(".", 1)[-1].lower()
    inline = request.args.get("inline") == "1" and ext in ("pdf", "png", "jpg", "jpeg", "webp")
    r = Response(bytes(f["data"]), mimetype=f["mime"] or "application/octet-stream")
    r.headers["Content-Disposition"] = ("inline" if inline else "attachment") + "; filename*=UTF-8''" + quote(f["name"])
    r.headers["Content-Security-Policy"] = "sandbox"
    r.headers["Cache-Control"] = "private, no-store"
    return r


@app.delete("/api/files/<fid>")
@need("lecteur")
def remove_file(fid):
    f = store.file_get(fid)
    if f is None:
        raise ApiError("Document introuvable", 404)
    if f["module"] == "validations":  # les justificatifs d'une demande soumise sont intouchables
        v = store.val_get(f["ref_id"])
        if g.user["role"] != "tresorier" or not v or v["requested_by"] != g.user["username"] or v["status"] != "brouillon":
            raise ApiError("Droits insuffisants", 403)
    elif f["module"] == "commissions":
        if g.user["role"] != "president" and not com_file_edit(f["ref_id"], f["uploaded_by"]):
            raise ApiError("Droits insuffisants", 403)
    elif g.user["role"] != "president":
        raise ApiError("Droits insuffisants", 403)
    store.file_remove(fid, g.user["username"])  # suppression « douce » : le fichier reste en base
    audit("Document supprimé", f["module"], f["name"])
    return jsonify(ok=True)


@app.get("/api/users")
@need("president")
def list_users():
    return jsonify(users=[{**u, "twofa": twofa_enabled(u["username"]), **pwreset_state(u["username"])} for u in store.users()])


@app.post("/api/users")
@need("president")
def create_user():
    d = body()
    name, role = str(d.get("username", "")).strip().lower(), d.get("role")
    if not USER_RE.match(name):
        raise ApiError("Identifiant : 3 à 32 caractères (lettres minuscules, chiffres, . _ -).")
    if role not in RANK:
        raise ApiError("Rôle invalide")
    if role == "tresorier" and store.users_by_role("tresorier"):
        raise ApiError("Un trésorier est déjà en fonction. Changez de bureau via « Mandat et gouvernance ».", 409)
    check_pw(d.get("password"), name)
    display = str(d.get("display_name", "")).strip()[:60]
    if not store.add_user(name, generate_password_hash(d["password"]), role, display):
        raise ApiError("Cet identifiant existe déjà.", 409)
    audit("Compte créé", name, f"rôle : {role}" + (f" · nom affiché : {display}" if display else ""))
    return jsonify(ok=True), 201


@app.put("/api/users/<name>")
@need("president")
def edit_user(name):
    d = body()
    if "display_name" not in d and "password" not in d:
        raise ApiError("Rien à modifier")
    if "display_name" in d:
        dn = str(d["display_name"] or "").strip()[:60]
        if not store.set_display(name, dn):
            raise ApiError("Utilisateur introuvable", 404)
        audit("Nom affiché modifié", name, dn or "(aucun)")
    if "password" in d:
        check_pw(d.get("password"), name)
        if not store.set_password(name, generate_password_hash(d["password"])):
            raise ApiError("Utilisateur introuvable", 404)
        store.sessions_revoke(name)  # déconnecte le compte partout
        store.delete("config", pwreset_key(name))  # une demande « mot de passe oublié » est réglée
        audit("Mot de passe réinitialisé", name)
    return jsonify(ok=True)


@app.delete("/api/users/<name>")
@need("president")
def delete_user(name):
    if name == g.user["username"]:
        raise ApiError("Vous ne pouvez pas supprimer votre propre compte.")
    if not store.user(name):
        raise ApiError("Utilisateur introuvable", 404)
    m = store.mandate_active()
    if m and name in (m["president"], m["treasurer"]):
        raise ApiError("Ce compte occupe une fonction du mandat en cours : procédez d'abord au renouvellement du bureau.", 409)
    store.del_user(name)
    store.delete("config", twofa_key(name))
    store.delete("config", "push:" + name)
    store.delete("config", pwreset_key(name))
    store.com_remove_user(name)
    store.sessions_revoke(name)
    audit("Compte supprimé", name)
    return jsonify(ok=True)


# ================================================================== commissions : bureau complet, bilans d'activité, requêtes à la trésorerie
CM_ROLES = ("responsable", "membre")
RQ_OPEN = ("en_attente", "a_preciser", "en_validation")
RQ_EDIT = ("brouillon", "a_preciser")


def txt(v, n, min_=0, what=""):
    s = str(v if v is not None else "").replace("\r", "").strip()[:n]
    if what and len(s) < min_:
        raise ApiError(f"{what} : {min_} caractères minimum.")
    return s


def money(v, what, positive=False):
    try:
        x = float(v or 0)
        if x != x or x in (float("inf"), float("-inf")):
            raise ValueError
        x = int(round(x))
    except (TypeError, ValueError, OverflowError):
        raise ApiError(f"{what} : un nombre est attendu.")
    if x < 0 or x > 10 ** 12:
        raise ApiError(f"{what} : montant invalide.")
    if positive and x <= 0:
        raise ApiError(f"{what} : le montant doit être supérieur à zéro.")
    return x


def opt_date(v, what):
    s = str(v or "").strip()
    return parse_date(s, what).isoformat() if s else ""


def dbint(x):
    try:
        return int(round(float(x or 0)))
    except (TypeError, ValueError):
        return 0


def com_role_of(cid):
    me_ = g.user["username"]
    return next((m["role"] for m in store.com_members(cid) if m["username"] == me_), None)


def com_staff():
    return g.user["role"] in ("president", "tresorier")


def com_load(cid):
    c = store.com_get(str(cid)[:32])
    if not c:
        raise ApiError("Commission introuvable", 404)
    members, mine = store.com_members(c["id"]), None
    mine = next((m["role"] for m in members if m["username"] == g.user["username"]), None)
    if not (mine or com_staff()):
        raise ApiError("Commission introuvable", 404)
    return c, members, mine


def cr_load(rid):
    r = store.cr_get(str(rid)[:32])
    c = store.com_get(r["commission_id"]) if r else None
    if not c:
        raise ApiError("Bilan introuvable", 404)
    mine = com_role_of(c["id"])
    if not (mine or (com_staff() and r["status"] != "brouillon")):
        raise ApiError("Bilan introuvable", 404)
    return r, c, mine


def cq_load(qid):
    q = store.cq_get(str(qid)[:32])
    c = store.com_get(q["commission_id"]) if q else None
    if not c:
        raise ApiError("Requête introuvable", 404)
    mine = com_role_of(c["id"])
    if not (mine or (com_staff() and q["status"] != "brouillon")):
        raise ApiError("Requête introuvable", 404)
    return cq_sync(q), c, mine


def com_responsables(c, q=None):
    r = [m["username"] for m in store.com_members(c["id"]) if m["role"] == "responsable"]
    if q and q["created_by"] not in r:
        r.append(q["created_by"])
    return [u for u in r if store.user(u)]


def treasury_users():
    return store.users_by_role("tresorier") or store.users_by_role("president")


def com_budget(c, requests):
    """Enveloppe budgétaire : ce qui est déjà accordé (ou en validation chez le président) vient en déduction. Sans budget : pas de plafond."""
    b = dbint(c.get("budget"))
    used = sum(dbint(q["granted"]) for q in requests if q["status"] in ("accordee", "en_validation"))
    return {"budget": b, "committed": used, "remaining": max(0, b - used) if b else None}


def com_out(c, members, names, mine=None, extra=None):
    return {"id": c["id"], "name": c["name"], "mission": c["mission"] or "", "status": c["status"], "created_at": c["created_at"], "closed_at": c["closed_at"],
            "members": [{"username": m["username"], "name": names.get(m["username"], m["username"]), "role": m["role"]} for m in members],
            "my_role": mine, **(extra or {})}


def cr_out(r, names):
    return {"id": r["id"], "commission_id": r["commission_id"], "title": r["title"], "activity_id": r["activity_id"] or "",
            "period_start": r["period_start"] or "", "period_end": r["period_end"] or "", "summary": r["summary"] or "", "results": r["results"] or "",
            "participants": dbint(r["participants"]), "spent": dbint(r["spent"]), "difficulties": r["difficulties"] or "", "next_steps": r["next_steps"] or "",
            "status": r["status"], "created_by": r["created_by"], "author": names.get(r["created_by"], r["created_by"]), "created_at": r["created_at"],
            "submitted_at": r["submitted_at"], "reviewed_by": names.get(r["reviewed_by"], r["reviewed_by"] or ""), "reviewed_at": r["reviewed_at"],
            "review_note": r["review_note"] or ""}


def cq_out(q, names):
    return {"id": q["id"], "commission_id": q["commission_id"], "title": q["title"], "motif": q["motif"] or "", "amount": dbint(q["amount"]),
            "needed_date": q["needed_date"] or "", "activity_id": q["activity_id"] or "", "status": q["status"], "created_by": q["created_by"],
            "author": names.get(q["created_by"], q["created_by"]), "created_at": q["created_at"], "submitted_at": q["submitted_at"],
            "decided_by": names.get(q["decided_by"], q["decided_by"] or ""), "decided_at": q["decided_at"], "decision_note": q["decision_note"] or "",
            "granted": dbint(q["granted"]), "finance_id": q["finance_id"] or "", "validation_id": q["validation_id"] or ""}


def cq_sync(q):
    """Une requête « en validation » suit la décision du président (approuvée, refusée) ou revient chez le trésorier si le brouillon a disparu."""
    if q["status"] != "en_validation":
        return q
    v, now = store.val_get(q["validation_id"] or ""), int(time.time())
    if not v or v["status"] == "annulee":
        f = {"status": "en_attente", "validation_id": None, "updated_at": now}
    elif v["status"] == "approuvee":
        f = {"status": "accordee", "finance_id": v.get("target_id") or "", "decided_by": v["decided_by"], "decided_at": v["decided_at"], "updated_at": now}
    elif v["status"] == "refusee":
        f = {"status": "refusee", "decision_note": v.get("reason") or "Refusée par le président.", "decided_by": v["decided_by"], "decided_at": v["decided_at"], "updated_at": now}
    else:
        return q
    if store.cq_move(q["id"], ("en_validation",), f, q["commission_id"], [], now):
        return {**q, **f}
    return store.cq_get(q["id"]) or q


def commission_after_validation(v):
    """Après la décision du président sur un financement de commission : la requête est mise à jour et les responsables sont informés."""
    try:
        q = store.cq_by_validation(v["id"])
        if not q:
            return
        q = cq_sync(q)
        c = store.com_get(q["commission_id"])
        ok = q["status"] == "accordee"
        store.notify(com_responsables(c, q), "commission_requete", "Financement validé par le président" if ok else "Financement refusé par le président",
                     f"{c['name']} — {q['title']} · {fcfa(q['granted'] or q['amount'])}" + ("" if ok else f" · {q['decision_note']}"), "commission", c["id"])
    except Exception:
        app.logger.exception("commission : suivi de la décision impossible")


def parse_members(raw):
    if raw is None:
        return {}
    if not isinstance(raw, list) or len(raw) > 60:
        raise ApiError("Liste de membres invalide.")
    out = {}
    for it in raw:
        if not isinstance(it, dict):
            raise ApiError("Liste de membres invalide.")
        u, r = str(it.get("username", "")).strip().lower(), it.get("role") or "membre"
        if r not in CM_ROLES:
            raise ApiError("Fonction invalide dans la commission (responsable ou membre).")
        if not USER_RE.match(u) or not store.user(u):
            raise ApiError(f"Compte introuvable : {u[:32]}", 404)
        out[u] = r
    return out


def com_notes(name, old, new, first_title="Commission"):
    notes = []
    for u, r in new.items():
        if old.get(u) != r:
            notes.append(([u], "commission", first_title, f"Vous êtes désigné(e) {'responsable' if r == 'responsable' else 'membre'} de la commission « {name} »."))
    for u in old:
        if u not in new:
            notes.append(([u], "commission", "Commission", f"Vous ne faites plus partie de la commission « {name} »."))
    return notes


@app.get("/api/commissions")
@need("lecteur")
def list_commissions():
    names, role = names_map(), g.user["role"]
    by = {}
    for m in store.com_members():
        by.setdefault(m["commission_id"], []).append(m)
    reqs = [cq_sync(q) for q in store.cq_list()]
    reps = store.cr_list()
    out, seen = [], {}
    for c in store.com_list():
        ms = by.get(c["id"], [])
        mine = next((m["role"] for m in ms if m["username"] == g.user["username"]), None)
        if not (mine or com_staff()):
            continue
        seen[c["id"]] = c["name"]
        rq, rp = [q for q in reqs if q["commission_id"] == c["id"]], [r for r in reps if r["commission_id"] == c["id"]]
        vis = (lambda x: True) if mine else (lambda x: x["status"] != "brouillon")
        out.append(com_out(c, ms, names, mine, {
            "n_reports": len([r for r in rp if vis(r)]), "n_requests": len([q for q in rq if vis(q)]),
            "open_requests": len([q for q in rq if q["status"] in RQ_OPEN]),
            "granted_total": sum(dbint(q["granted"]) for q in rq if q["status"] == "accordee"), **com_budget(c, rq)}))
    inbox = {"requests": [], "reports": []}
    if can_write_finances(role):
        inbox["requests"] = [{**cq_out(q, names), "commission": seen.get(q["commission_id"], "")} for q in reqs if q["status"] == "en_attente" and q["commission_id"] in seen]
    if role == "president":
        inbox["reports"] = [{**cr_out(r, names), "commission": seen.get(r["commission_id"], "")} for r in reps if r["status"] == "soumis" and r["commission_id"] in seen]
    return jsonify(commissions=out, inbox=inbox, can_manage=role == "president", treasury=can_write_finances(role))


@app.get("/api/commissions/<cid>")
@need("lecteur")
def get_commission(cid):
    c, members, mine = com_load(cid)
    names = names_map()
    vis = (lambda x: True) if mine else (lambda x: x["status"] != "brouillon")
    role = g.user["role"]
    allq = [cq_sync(q) for q in store.cq_list(c["id"])]
    return jsonify(commission=com_out(c, members, names, mine, com_budget(c, allq)),
                   reports=[cr_out(r, names) for r in store.cr_list(c["id"]) if vis(r)],
                   requests=[cq_out(q, names) for q in allq if vis(q)],
                   perms={"manage": role == "president", "write": bool(mine) and c["status"] == "active",
                          "responsable": mine == "responsable" and c["status"] == "active", "review": role == "president",
                          "treasury": can_write_finances(role)})


@app.post("/api/commissions")
@need("president")
def create_commission():
    d = body()
    name, mission, members = txt(d.get("name"), 80, 3, "Nom de la commission"), txt(d.get("mission"), 1000), parse_members(d.get("members"))
    budget = money(d.get("budget"), "Budget") or None
    if store.com_name_taken(name):
        raise ApiError("Une commission active porte déjà ce nom.", 409)
    cid, now, m = uuid.uuid4().hex[:12], int(time.time()), store.mandate_active()
    store.com_save(cid, name, mission, members, g.user["username"], now, com_notes(name, {}, members, "Nouvelle commission"), m["id"] if m else None, budget)
    audit("Commission créée", name, f"{len(members)} membre(s)")
    return jsonify(id=cid), 201


@app.put("/api/commissions/<cid>")
@need("president")
def edit_commission(cid):
    c = store.com_get(str(cid)[:32])
    if not c:
        raise ApiError("Commission introuvable", 404)
    if c["status"] != "active":
        raise ApiError("Cette commission est dissoute : rouvrez-la pour la modifier.", 409)
    d = body()
    name, mission = txt(d.get("name", c["name"]), 80, 3, "Nom de la commission"), txt(d.get("mission", c["mission"]), 1000)
    old = {m["username"]: m["role"] for m in store.com_members(c["id"])}
    members = parse_members(d["members"]) if "members" in d else old
    budget = (money(d["budget"], "Budget") or None) if "budget" in d else (c.get("budget") or None)
    if store.com_name_taken(name, c["id"]):
        raise ApiError("Une commission active porte déjà ce nom.", 409)
    store.com_save(c["id"], name, mission, members, g.user["username"], int(time.time()), com_notes(name, old, members), None, budget)
    audit("Commission modifiée", name, f"{len(members)} membre(s)" + (f" · budget {fcfa(budget)}" if budget else ""))
    return jsonify(ok=True)


@app.post("/api/commissions/<cid>/status")
@need("president")
def set_commission_status(cid):
    """Dissoudre (fin de mission) ou rouvrir une commission. Rien n'est supprimé : bilans et requêtes restent consultables."""
    c = store.com_get(str(cid)[:32])
    if not c:
        raise ApiError("Commission introuvable", 404)
    status = body().get("status")
    if status not in ("active", "dissoute"):
        raise ApiError("État invalide.")
    if status == c["status"]:
        return jsonify(ok=True)
    if status == "dissoute" and any(q["status"] in RQ_OPEN for q in store.cq_list(c["id"])):
        raise ApiError("Des requêtes de financement sont encore en cours : attendez leur décision ou faites-les retirer.", 409)
    if status == "active" and store.com_name_taken(c["name"], c["id"]):
        raise ApiError("Une commission active porte déjà ce nom.", 409)
    users = [m["username"] for m in store.com_members(c["id"])]
    store.com_set_status(c["id"], status, g.user["username"], int(time.time()),
                         [(users, "commission", "Commission dissoute" if status == "dissoute" else "Commission rouverte", f"« {c['name']} »")] if users else [])
    audit("Commission dissoute" if status == "dissoute" else "Commission rouverte", c["name"])
    return jsonify(ok=True)


# ---------------------------------------------------------------- bilans d'activité
def report_fields(d):
    out = {"title": txt(d.get("title"), 120, 3, "Titre"), "summary": txt(d.get("summary"), 4000), "results": txt(d.get("results"), 4000),
           "difficulties": txt(d.get("difficulties"), 3000), "next_steps": txt(d.get("next_steps"), 3000),
           "participants": money(d.get("participants"), "Participants"), "spent": money(d.get("spent"), "Dépenses engagées"),
           "period_start": opt_date(d.get("period_start"), "Début de période"), "period_end": opt_date(d.get("period_end"), "Fin de période"),
           "activity_id": ""}
    if out["period_start"] and out["period_end"] and out["period_start"] > out["period_end"]:
        raise ApiError("La fin de période est avant son début.")
    aid = str(d.get("activity_id") or "").strip()[:40]
    if aid:
        if store.get("activites", aid) is None:
            raise ApiError("Activité introuvable.", 404)
        out["activity_id"] = aid
    return out


def com_writer(c, mine):
    if not mine:
        raise ApiError("Seuls les membres de la commission peuvent faire cela.", 403)
    if c["status"] != "active":
        raise ApiError("Cette commission est dissoute.", 409)


@app.post("/api/commissions/<cid>/reports")
@need("lecteur")
def create_commission_report(cid):
    c, _, mine = com_load(cid)
    com_writer(c, mine)
    f, rid, now = report_fields(body()), uuid.uuid4().hex[:12], int(time.time())
    store.cr_save(rid, {**f, "commission_id": c["id"], "status": "brouillon", "created_by": g.user["username"], "created_at": now, "updated_at": now}, c["id"], (), now)
    audit("Bilan d'activité créé (brouillon)", c["name"], f["title"])
    return jsonify(id=rid), 201


def report_author(r, mine):
    if r["created_by"] != g.user["username"] and mine != "responsable":
        raise ApiError("Seuls l'auteur du bilan et le responsable de la commission peuvent faire cela.", 403)


@app.put("/api/commission-reports/<rid>")
@need("lecteur")
def edit_commission_report(rid):
    r, c, mine = cr_load(rid)
    com_writer(c, mine)
    report_author(r, mine)
    if r["status"] not in ("brouillon", "a_corriger"):
        raise ApiError("Un bilan envoyé ne se modifie plus.", 409)
    f, now = report_fields(body()), int(time.time())
    if not store.cr_move(r["id"], ("brouillon", "a_corriger"), {**f, "updated_at": now}, c["id"], [], now):
        raise ApiError("Un bilan envoyé ne se modifie plus.", 409)
    return jsonify(ok=True)


@app.post("/api/commission-reports/<rid>/submit")
@need("lecteur")
def submit_commission_report(rid):
    r, c, mine = cr_load(rid)
    com_writer(c, mine)
    report_author(r, mine)
    if len(r["summary"] or "") < 10 or len(r["results"] or "") < 10:
        raise ApiError("Renseignez au moins le résumé et les résultats (10 caractères minimum chacun) avant d'envoyer le bilan.")
    now = int(time.time())
    if not store.cr_move(r["id"], ("brouillon", "a_corriger"), {"status": "soumis", "submitted_at": now, "updated_at": now}, c["id"],
                         [(store.users_by_role("president"), "commission_bilan", "Nouveau bilan d'activité", f"{c['name']} — {r['title']}")], now):
        raise ApiError("Ce bilan a déjà été envoyé.", 409)
    audit("Bilan d'activité envoyé", c["name"], r["title"])
    return jsonify(ok=True)


@app.delete("/api/commission-reports/<rid>")
@need("lecteur")
def delete_commission_report(rid):
    r, c, mine = cr_load(rid)
    com_writer(c, mine)
    report_author(r, mine)
    if not store.cr_delete(r["id"]):
        raise ApiError("Seul un brouillon peut être supprimé.", 409)
    audit("Bilan d'activité supprimé (brouillon)", c["name"], r["title"])
    return jsonify(ok=True)


@app.post("/api/commission-reports/<rid>/review")
@need("president")
def review_commission_report(rid):
    r = store.cr_get(str(rid)[:32])
    c = store.com_get(r["commission_id"]) if r else None
    if not c:
        raise ApiError("Bilan introuvable", 404)
    note, now = txt(body().get("note"), 500), int(time.time())
    users = [m["username"] for m in store.com_members(c["id"])]
    if not store.cr_move(r["id"], ("soumis",), {"status": "pris_en_compte", "reviewed_by": g.user["username"], "reviewed_at": now, "review_note": note, "updated_at": now},
                         c["id"], [(users, "commission_bilan", "Bilan pris en compte", f"{c['name']} — {r['title']}" + (f" · {note}" if note else ""))] if users else [], now):
        raise ApiError("Ce bilan n'est pas en attente de lecture.", 409)
    audit("Bilan d'activité pris en compte", c["name"], r["title"])
    return jsonify(ok=True)


@app.get("/api/commission-reports/<rid>/pdf")
@need("lecteur")
def commission_report_pdf(rid):
    """Bilan d'activité en PDF : mêmes règles de lecture que le bilan lui-même (membres, ou président et trésorier une fois envoyé)."""
    r, c, _ = cr_load(rid)
    lib, names = reports_lib(), names_map()
    out = cr_out(r, names)
    out["submitted_txt"] = datetime.fromtimestamp(r["submitted_at"], timezone.utc).strftime("%d/%m/%Y") if r["submitted_at"] else ""
    out["reviewed_txt"] = datetime.fromtimestamp(r["reviewed_at"], timezone.utc).strftime("%d/%m/%Y") if r["reviewed_at"] else ""
    act = store.get("activites", out["activity_id"]) if out["activity_id"] else None
    resp = [names.get(u, u) for u in com_responsables(c)]
    doc = lib.bilan(c["name"], out, (act or {}).get("nom", ""), resp, report_meta())
    return send_report(lib, doc, "pdf", "Bilan d'activité", f"{c['name']} — {r['title']}")


@app.post("/api/commission-reports/<rid>/correction")
@need("president")
def correct_commission_report(rid):
    """Le président renvoie un bilan à la commission avec un message : elle le corrige puis le renvoie."""
    r = store.cr_get(str(rid)[:32])
    c = store.com_get(r["commission_id"]) if r else None
    if not c:
        raise ApiError("Bilan introuvable", 404)
    note, now = txt(body().get("note"), 500, 5, "Message"), int(time.time())
    users = [m["username"] for m in store.com_members(c["id"])]
    if not store.cr_move(r["id"], ("soumis",), {"status": "a_corriger", "reviewed_by": g.user["username"], "reviewed_at": now, "review_note": note, "updated_at": now},
                         c["id"], [(users, "commission_bilan", "Correction demandée sur un bilan", f"{c['name']} — {r['title']} : {note}")] if users else [], now):
        raise ApiError("Ce bilan n'est pas en attente de lecture.", 409)
    audit("Bilan d'activité renvoyé pour correction", c["name"], f"{r['title']} · {note}")
    return jsonify(ok=True)


# ---------------------------------------------------------------- requêtes de financement à la trésorerie
def request_fields(d):
    out = {"title": txt(d.get("title"), 120, 3, "Objet"), "motif": txt(d.get("motif"), 2000, 10, "Justification"),
           "amount": money(d.get("amount"), "Montant demandé", positive=True), "needed_date": opt_date(d.get("needed_date"), "Date souhaitée"), "activity_id": ""}
    aid = str(d.get("activity_id") or "").strip()[:40]
    if aid:
        if store.get("activites", aid) is None:
            raise ApiError("Activité introuvable.", 404)
        out["activity_id"] = aid
    return out


def com_responsable(c, mine):
    com_writer(c, mine)
    if mine != "responsable":
        raise ApiError("Seul le responsable de la commission adresse les requêtes à la trésorerie.", 403)


@app.post("/api/commissions/<cid>/requests")
@need("lecteur")
def create_commission_request(cid):
    c, _, mine = com_load(cid)
    com_responsable(c, mine)
    f, qid, now = request_fields(body()), uuid.uuid4().hex[:12], int(time.time())
    store.cq_save(qid, {**f, "commission_id": c["id"], "status": "brouillon", "created_by": g.user["username"], "created_at": now, "updated_at": now, "granted": 0}, c["id"], (), now)
    audit("Requête de financement créée (brouillon)", c["name"], f"{f['title']} · {fcfa(f['amount'])}")
    return jsonify(id=qid), 201


@app.put("/api/commission-requests/<qid>")
@need("lecteur")
def edit_commission_request(qid):
    q, c, mine = cq_load(qid)
    com_responsable(c, mine)
    f, now = request_fields(body()), int(time.time())
    if not store.cq_move(q["id"], RQ_EDIT, {**f, "updated_at": now}, c["id"], [], now):
        raise ApiError("Cette requête ne peut plus être modifiée (déjà envoyée ou traitée).", 409)
    return jsonify(ok=True)


@app.post("/api/commission-requests/<qid>/submit")
@need("lecteur")
def submit_commission_request(qid):
    q, c, mine = cq_load(qid)
    com_responsable(c, mine)
    now = int(time.time())
    if not store.cq_move(q["id"], RQ_EDIT, {"status": "en_attente", "submitted_at": now, "updated_at": now}, c["id"],
                         [(treasury_users(), "commission_requete", "Nouvelle requête de financement", f"{c['name']} — {q['title']} · {fcfa(q['amount'])}")], now):
        raise ApiError("Cette requête a déjà été envoyée.", 409)
    audit("Requête de financement envoyée à la trésorerie", c["name"], f"{q['title']} · {fcfa(q['amount'])}")
    return jsonify(ok=True)


@app.post("/api/commission-requests/<qid>/withdraw")
@need("lecteur")
def withdraw_commission_request(qid):
    """Retirer une requête (brouillon, en attente ou à préciser). Une requête en validation chez le président ne se retire plus."""
    q, c, mine = cq_load(qid)
    com_responsable(c, mine)
    now = int(time.time())
    if not store.cq_move(q["id"], ("brouillon", "en_attente", "a_preciser"), {"status": "annulee", "updated_at": now}, c["id"],
                         [(treasury_users(), "commission_requete", "Requête retirée", f"{c['name']} — {q['title']}")] if q["status"] == "en_attente" else [], now):
        raise ApiError("Cette requête ne peut plus être retirée (décision prise ou validation en cours).", 409)
    audit("Requête de financement retirée", c["name"], q["title"])
    return jsonify(ok=True)


@app.delete("/api/commission-requests/<qid>")
@need("lecteur")
def delete_commission_request(qid):
    q, c, mine = cq_load(qid)
    com_responsable(c, mine)
    if not store.cq_delete(q["id"]):
        raise ApiError("Seul un brouillon peut être supprimé ; sinon retirez la requête.", 409)
    return jsonify(ok=True)


@app.get("/api/commission-requests/<qid>/pdf")
@need("lecteur")
def commission_request_pdf(qid):
    """Fiche de la requête (objet, montant, justification, décision de la trésorerie) à signer et à classer."""
    q, c, _ = cq_load(qid)
    lib, names = reports_lib(), names_map()
    out = cq_out(q, names)
    out["submitted_txt"] = datetime.fromtimestamp(q["submitted_at"], timezone.utc).strftime("%d/%m/%Y") if q["submitted_at"] else ""
    out["decided_txt"] = datetime.fromtimestamp(q["decided_at"], timezone.utc).strftime("%d/%m/%Y") if q["decided_at"] else ""
    act = store.get("activites", out["activity_id"]) if out["activity_id"] else None
    doc = lib.requete(c["name"], out, (act or {}).get("nom", ""), [names.get(u, u) for u in com_responsables(c)], report_meta())
    return send_report(lib, doc, "pdf", "Requête de financement", f"{c['name']} — {q['title']}")


@app.post("/api/commission-requests/<qid>/decision")
@need("lecteur")
def decide_commission_request(qid):
    """La trésorerie accorde (en tout ou partie), demande des précisions ou refuse. Au-delà du seuil, le financement passe par la validation du président."""
    require_finance_writer()
    q, c, _ = cq_load(qid)
    d, now, me_ = body(), int(time.time()), g.user["username"]
    decision, note = d.get("decision"), txt(d.get("note"), 500)
    if q["status"] != "en_attente":
        raise ApiError("Cette requête n'est plus en attente de décision.", 409)
    resp, label_ = com_responsables(c, q), f"{c['name']} — {q['title']}"
    if decision in ("preciser", "refuser"):
        if len(note) < 5:
            raise ApiError("Un message est obligatoire (5 caractères minimum).")
        status, title = ("a_preciser", "Précisions demandées par la trésorerie") if decision == "preciser" else ("refusee", "Requête refusée par la trésorerie")
        notes = [(resp, "commission_requete", title, f"{label_} : {note}")]
        if decision == "refuser":
            notes.append((store.users_by_role("president"), "commission_requete", "Requête de commission refusée", f"{label_} · {fcfa(q['amount'])} : {note}"))
        if not store.cq_move(q["id"], ("en_attente",), {"status": status, "decision_note": note, "decided_by": me_, "decided_at": now, "updated_at": now}, c["id"], notes, now):
            raise ApiError("Cette requête a déjà été traitée.", 409)
        audit("Requête de financement : " + ("précisions demandées" if decision == "preciser" else "refusée"), c["name"], f"{q['title']} · {note}")
        return jsonify(ok=True, status=status)
    if decision != "accorder":
        raise ApiError("Décision invalide.")
    granted = money(d.get("amount", q["amount"]), "Montant accordé", positive=True)
    if granted > dbint(q["amount"]):
        raise ApiError(f"Le montant accordé ne peut pas dépasser le montant demandé ({fcfa(q['amount'])}).")
    bud = com_budget(c, [cq_sync(x) for x in store.cq_list(c["id"])])
    if bud["budget"] and granted > bud["remaining"]:
        raise ApiError(f"Cette commission n'a plus que {fcfa(bud['remaining'])} d'enveloppe budgétaire (budget {fcfa(bud['budget'])}, déjà engagé {fcfa(bud['committed'])}). "
                       "Accordez un montant plus faible, ou demandez au président de revaloriser l'enveloppe.", 409)
    data = clean("finances", {"date": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "type": "Dépense", "categorie": "Financement commission", "montant": granted,
                              "libelle": f"{c['name']} — {q['title']}"[:200], "mode": txt(d.get("mode"), 30) or "Espèces", "reference": "COM-" + q["id"][:8].upper(), "projet": ""}, strict=True)
    check_finance_links(data)
    st = gov()
    if g.user["role"] == "tresorier" and st["rule_depense"] and granted > st["seuil"]:
        vid, m = uuid.uuid4().hex[:12], store.mandate_active()
        motif = f"Requête de la commission « {c['name']} » : {q['title']}" + (f" ({note})" if note else "")
        store.val_create({"id": vid, "kind": "depense", "title": f"Financement de commission — {label_}"[:200], "amount": granted, "category": data["categorie"],
                          "payload": {"op": "create", "data": data, "motif": motif[:500], "commission_request": q["id"]}, "by": me_, "now": now, "mandate_id": m["id"] if m else None})
        f = {"status": "en_validation", "granted": granted, "validation_id": vid, "decision_note": note, "decided_by": me_, "decided_at": now, "updated_at": now}
        notes = [(resp, "commission_requete", "Financement accordé, validation du président en cours", f"{label_} · {fcfa(granted)} : le montant dépasse le seuil de {fcfa(st['seuil'])}.")]
        if not store.cq_move(q["id"], ("en_attente",), f, c["id"], notes, now):
            store.val_draft_delete(vid, me_)
            raise ApiError("Cette requête a déjà été traitée.", 409)
        audit("Requête de financement accordée (validation du président requise)", c["name"], f"{q['title']} · {fcfa(granted)}")
        return jsonify(ok=True, status="en_validation", validation_id=vid)
    rid = uuid.uuid4().hex[:12]
    store.add("finances", rid, {**data, "_cmr": q["id"]}, me_)
    f = {"status": "accordee", "granted": granted, "finance_id": rid, "decision_note": note, "decided_by": me_, "decided_at": now, "updated_at": now}
    notes = [(resp, "commission_requete", "Financement accordé", f"{label_} · {fcfa(granted)}" + (f" : {note}" if note else ""))]
    pres = [p for p in store.users_by_role("president") if p not in resp]
    if pres:
        notes.append((pres, "commission_requete", "Financement accordé à une commission", f"{label_} · {fcfa(granted)}"))
    if not store.cq_move(q["id"], ("en_attente",), f, c["id"], notes, now):
        store.delete("finances", rid)  # décision simultanée : on annule l'écriture comptable créée
        raise ApiError("Cette requête a déjà été traitée.", 409)
    audit("Requête de financement accordée", c["name"], f"{q['title']} · {fcfa(granted)}")
    try:
        treasury_alert(data, rid)
    except Exception:
        app.logger.exception("alerte de seuil")
    return jsonify(ok=True, status="accordee", finance_id=rid)


# ---------------------------------------------------------------- pièces jointes des commissions (devis, factures proforma, photos, listes de présence…)
def com_file_ref(ref):
    q = store.cq_get(str(ref)[:32])
    if q:
        return store.com_get(q["commission_id"]), q, "requete"
    r = store.cr_get(str(ref)[:32])
    if r:
        return store.com_get(r["commission_id"]), r, "bilan"
    return None


def com_file_view(ref):
    t = com_file_ref(ref)
    if not t or not t[0]:
        return False
    c, item, _ = t
    if com_role_of(c["id"]):
        return True
    return com_staff() and item["status"] != "brouillon"


def com_file_edit(ref, uploader=None):
    """Ajouter ou retirer une pièce : seulement tant que l'élément est modifiable, par son auteur ou le responsable."""
    t = com_file_ref(ref)
    if not t or not t[0] or t[0]["status"] != "active":
        return False
    c, item, kind = t
    mine = com_role_of(c["id"])
    if not mine or item["status"] not in (("brouillon", "a_corriger") if kind == "bilan" else RQ_EDIT):
        return False
    if kind == "requete" and mine != "responsable":
        return False
    return uploader is None or uploader == g.user["username"] or mine == "responsable"


# ================================================================== import des membres depuis Excel ou CSV (reprise de l'existant)
IMPORT_MAX_BYTES, IMPORT_MAX_ROWS = 2 * 1024 * 1024, 2000
IMPORT_HEADS = {
    "nom": {"nom", "nomdefamille", "lastname", "name"},
    "prenoms": {"prenoms", "prenom", "firstname"},
    "promotion": {"promotion", "promo"},
    "telephone": {"telephone", "tel", "phone", "contact", "numerodetelephone"},
    "fonction": {"fonction", "poste", "role"},
    "statut": {"statut", "status", "etat"},
    "date_adhesion": {"dateadhesion", "datedadhesion", "adhesion", "dateinscription", "inscription"},
}


def _plain(s):
    """Minuscules sans accents ni signes : « Date d'adhésion » devient « datedadhesion »."""
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def read_table(f):
    """Lit un fichier .xlsx ou .csv et rend la liste des lignes (listes de cellules)."""
    name, data = (f.filename or "").lower(), f.read(IMPORT_MAX_BYTES + 1)
    if len(data) > IMPORT_MAX_BYTES:
        raise ApiError("Fichier trop volumineux (2 Mo maximum).", 413)
    if name.endswith(".xlsx"):
        import io
        import zipfile
        if not data.startswith(b"PK"):
            raise ApiError("Ce fichier n'est pas un classeur Excel (.xlsx) valide.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > 40 * 1024 * 1024:  # classeur « bombe » : refusé avant lecture
                    raise ApiError("Classeur trop volumineux une fois décompressé.", 413)
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True, max_row=IMPORT_MAX_ROWS + 2)]
            wb.close()
        except ApiError:
            raise
        except Exception:
            raise ApiError("Impossible de lire ce classeur Excel : enregistrez-le de nouveau en .xlsx ou en .csv.")
        return rows
    if name.endswith(".csv") or name.endswith(".txt"):
        import csv
        import io
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")  # export CSV d'Excel en français
        head = text.split("\n", 1)[0]
        delim = max(";,\t", key=head.count) if any(d in head for d in ";,\t") else ";"
        return [r for r in csv.reader(io.StringIO(text), delimiter=delim)][: IMPORT_MAX_ROWS + 2]
    raise ApiError("Format non pris en charge : envoyez un fichier Excel (.xlsx) ou CSV. Un ancien .xls doit être enregistré en .xlsx.")


def _cell(v):
    from datetime import date as _d, datetime as _dt
    if v is None:
        return ""
    if isinstance(v, _dt):
        return v.date().isoformat()
    if isinstance(v, _d):
        return v.isoformat()
    if isinstance(v, float) and v == int(v):
        return str(int(v))  # un numéro de téléphone saisi comme nombre
    return " ".join(str(v).split())


def _import_date(s):
    s = s.strip()
    if not s:
        return ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError("date non reconnue (utilisez JJ/MM/AAAA)")


def parse_member_rows(f):
    """Valide chaque ligne comme la saisie à la main : rend [{line, data, state: ok|doublon|erreur, message}]."""
    rows = read_table(f)
    while rows and not any(_cell(x) for x in rows[0]):
        rows.pop(0)
    if not rows:
        raise ApiError("Le fichier est vide.")
    col = {}
    for i, h in enumerate(rows[0]):
        for k, names in IMPORT_HEADS.items():
            if _plain(h) in names and k not in col:
                col[k] = i
    if "nom" not in col:
        raise ApiError("Colonne « Nom » introuvable sur la première ligne. Téléchargez le modèle pour voir les colonnes attendues.")
    body_rows = rows[1:]
    if len(body_rows) > IMPORT_MAX_ROWS:
        raise ApiError(f"Trop de lignes ({IMPORT_MAX_ROWS} maximum par import).", 413)
    statuts = {_plain(s): s for s in ENUMS[("membres", "statut")][0]}
    key = lambda d: (d["nom"].strip().lower(), d["prenoms"].strip().lower())
    seen = {key(x) for col_, _id, x in store.records() if col_ == "membres"}
    out = []
    for n, r in enumerate(body_rows, start=2):
        vals = {k: _cell(r[i]) if i < len(r) else "" for k, i in col.items()}
        if not any(vals.values()):
            continue
        res = {"line": n, "data": None, "state": "ok", "message": ""}
        try:
            if not vals.get("nom"):
                raise ValueError("nom manquant")
            st = vals.get("statut", "")
            if st:
                if _plain(st) not in statuts:
                    raise ValueError("statut inconnu (" + " / ".join(statuts.values()) + ")")
                st = statuts[_plain(st)]
            vals["statut"] = st or "Actif"
            vals["date_adhesion"] = _import_date(vals.get("date_adhesion", ""))
            if vals.get("telephone") and not re.fullmatch(r"[0-9+()./\- ]{6,30}", vals["telephone"]):
                raise ValueError("téléphone invalide")
            data = clean("membres", {**{k: "" for k in IMPORT_HEADS}, **vals, "attendu": 0, "paye": 0, "exercice": ""}, strict=True)
            res["data"] = data
            k = key(data)
            if k in seen:
                res["state"], res["message"] = "doublon", "Ce membre existe déjà (ou figure deux fois dans le fichier) : ignoré."
            seen.add(k)
        except (ValueError, ApiError) as e:
            res["state"], res["message"] = "erreur", str(getattr(e, "msg", e))
            res["data"] = {k: vals.get(k, "") for k in ("nom", "prenoms")}
        out.append(res)
    if not out:
        raise ApiError("Aucune ligne à importer sous les en-têtes.")
    return out


@app.get("/api/members/import/template")
@need("contributeur")
def members_import_template():
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Membres"
    ws.append(["Nom", "Prénoms", "Promotion", "Téléphone", "Fonction", "Statut", "Date d'adhésion"])
    ws.append(["KOUASSI", "Marie", "2022", "+225 07 00 00 00 00", "", "Actif", "15/09/2022"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for letter, w in zip("ABCDEFG", (22, 22, 12, 22, 20, 16, 18)):
        ws.column_dimensions[letter].width = w
    aide = wb.create_sheet("Aide")
    for line in ("Une ligne par membre. Seul « Nom » est obligatoire.",
                 "Statut : " + ", ".join(ENUMS[("membres", "statut")][0]) + " (« Actif » si la case est vide).",
                 "Date d'adhésion : JJ/MM/AAAA, ou vide.",
                 "Les cotisations ne s'importent pas : elles se saisissent par des reçus, pour que la comptabilité reste exacte.",
                 "Supprimez la ligne d'exemple avant d'envoyer le fichier."):
        aide.append([line])
    aide.column_dimensions["A"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="modele-import-membres.xlsx"'})


@app.post("/api/members/import")
@need("contributeur")
def members_import():
    """Étape 1 (confirm absent) : contrôle et aperçu, rien n'est écrit. Étape 2 (confirm=1, même fichier) : crée les lignes valides, tout ou rien."""
    if not can_write_finances(g.user["role"]):
        raise ApiError("Seule la trésorerie enregistre des membres : le trésorier importe la liste existante.", 403)
    f = request.files.get("file")
    if f is None:
        raise ApiError("Aucun fichier reçu.")
    rows = parse_member_rows(f)
    ok = [r for r in rows if r["state"] == "ok"]
    summary = {"total": len(rows), "ok": len(ok), "doublons": sum(r["state"] == "doublon" for r in rows), "erreurs": sum(r["state"] == "erreur" for r in rows)}
    if request.form.get("confirm") != "1":
        return jsonify(**summary, imported=0, rows=rows[:300], truncated=len(rows) > 300)
    if not ok:
        raise ApiError("Aucune ligne valide à importer.")
    store.bulk_create("membres", [(uuid.uuid4().hex[:12], r["data"]) for r in ok], g.user["username"])
    audit("Import de membres", "membres", f"{len(ok)} ajoutés, {summary['doublons']} doublons et {summary['erreurs']} erreurs ignorés")
    return jsonify(**summary, imported=len(ok), rows=[], truncated=False)


# ================================================================== journal d'audit (administrateur uniquement)
@app.get("/api/audit")
@need("president")
def list_audit():
    rows = store.audit_list()
    for r in rows:
        r["at"] = str(r["at"])[:19]
    return jsonify(rows)


# ================================================================== pages
@app.get("/api/public/projets")
def public_projets():
    """Projets publiés par l'administrateur : visibles sans connexion, champs non sensibles uniquement."""
    out = []
    for rid, d in store.col("projets"):  # seulement les projets : cette page est publique, elle ne doit pas lire toute la base à chaque appel
        if d.get("publie") == "Oui" and d.get("statut") != "Annulée":
            out.append({"id": rid, **{k: d.get(k, "") for k in PUBLIC_FIELDS}})
    out.sort(key=lambda p: p["echeance"] or "9999")
    r = jsonify(out)
    r.headers["Cache-Control"] = "public, max-age=60"
    return r


@app.get("/api/public/activites")
def public_activites():
    """Activités publiées par le président, pour le site vitrine (autre adresse, d'où l'en-tête CORS : données publiques, lecture seule)."""
    today, out = datetime.now(timezone.utc).strftime("%Y-%m-%d"), []
    for rid, d in store.col("activites"):
        if d.get("publie") == "Oui" and d.get("statut") != "Annulée":
            out.append({"id": rid, **{k: d.get(k, "") for k in ACT_PUBLIC_FIELDS}, "a_venir": bool(d.get("date")) and d["date"] >= today})
    # à venir d'abord (la plus proche en premier), puis les activités passées (la plus récente en premier)
    out = sorted((a for a in out if a["a_venir"]), key=lambda a: a["date"]) + sorted((a for a in out if not a["a_venir"]), key=lambda a: a["date"], reverse=True)
    r = jsonify(out)
    r.headers["Cache-Control"] = "public, max-age=60"
    r.headers["Access-Control-Allow-Origin"] = "*"
    return r


def partner_is_public(d):
    return bool(d) and d.get("publie") == "Oui" and d.get("statut") == "Actif"


@app.get("/api/public/partenaires")
def public_partenaires():
    """Partenaires actifs publiés par le président : nom, type, présentation, site et logo. Aucune coordonnée, aucun montant."""
    base, versions, out = request.host_url, store.photo_versions(), []
    for rid, d in store.col("partenaires"):
        if partner_is_public(d):
            logo = f"{base}api/public/partenaires/{rid}/logo?v={versions[rid]}" if rid in versions else ""
            out.append({"id": rid, **{k: d.get(k, "") for k in PART_PUBLIC_FIELDS if k != "statut"}, "logo": logo})
    out.sort(key=lambda x: x["nom"].casefold())
    r = jsonify(out)
    r.headers["Cache-Control"] = "public, max-age=60"
    r.headers["Access-Control-Allow-Origin"] = "*"
    return r


@app.get("/api/public/partenaires/<pid>/logo")
def public_partner_logo(pid):
    if not partner_is_public(store.get("partenaires", pid)):
        raise ApiError("Introuvable", 404)
    rec = store.photo_get(pid)
    if not rec:
        raise ApiError("Introuvable", 404)
    r = Response(base64.b64decode(rec["b64"]), mimetype=rec["mime"])
    r.headers["Cache-Control"] = "public, max-age=3600"
    r.set_etag(rec["v"])
    return r.make_conditional(request)


@app.get("/projets")
def public_page():
    return send_from_directory("static", "public.html")


@app.get("/health")
def health():
    store.ping()
    return "ok"


@app.get("/sw.js")
def service_worker():
    r = send_from_directory("static", "sw.js", mimetype="application/javascript")
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/manifest.webmanifest")
def manifest():
    return send_from_directory("static", "manifest.webmanifest", mimetype="application/manifest+json")


@app.get("/")
def index():
    if not os.path.exists(os.path.join(BASE, "static", "index.html")):
        return ("Interface non construite : lancez « npm install && npm run build » dans le dossier frontend, "
                "puis copiez frontend/dist vers static (le Dockerfile le fait automatiquement).", 503)
    return send_from_directory("static", "index.html")


@lru_cache(maxsize=1)
def csp():
    """Politique de sécurité : scripts de l'application uniquement (les petits scripts intégrés sont autorisés par empreinte)."""
    hashes = set()
    for fn in ("index.html", "public.html"):
        try:
            with open(os.path.join(BASE, "static", fn), encoding="utf-8") as f:
                html = f.read()
        except OSError:
            continue
        for m in re.finditer(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S):
            hashes.add("'sha256-" + base64.b64encode(hashlib.sha256(m.group(1).encode()).digest()).decode() + "'")
    return ("default-src 'self'; script-src 'self' " + " ".join(sorted(hashes)) +
            "; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com"
            "; img-src 'self' data: blob: https:; connect-src 'self'; object-src 'none'; base-uri 'self'"
            "; form-action 'self'; frame-ancestors 'none'")


@app.after_request
def headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    r.headers.setdefault("Content-Security-Policy", csp())  # les téléchargements gardent leur « sandbox »
    if request.is_secure:
        r.headers["Strict-Transport-Security"] = "max-age=15552000"
    if (request.path.startswith("/api/") or request.path == "/") and "Cache-Control" not in r.headers:
        r.headers["Cache-Control"] = "no-store"
    return r


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", "8000")))

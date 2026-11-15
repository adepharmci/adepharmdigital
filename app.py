"""ADEPHARM — serveur de gestion (Flask).

- Mode LOCAL (test sur un ordinateur) : si DATABASE_URL est absent, les données
  sont gardées dans un fichier SQLite (adepharm-local.db).
- Mode PRODUCTION : DATABASE_URL = base PostgreSQL externe partagée par toutes
  les instances (Neon, Supabase, ...). Le serveur ne garde alors aucune donnée.
"""
import base64
import hashlib
import json
import logging
import mimetypes
import os
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from functools import wraps
from urllib.parse import quote

from flask import Flask, Response, g, jsonify, request, send_from_directory, session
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
                "fonction": "t", "statut": "t", "attendu": "n", "paye": "n"},
    "finances": {"date": "t", "type": "t", "categorie": "t", "montant": "n",
                 "libelle": "t", "mode": "t"},
    "activites": {"nom": "t", "date": "t", "lieu": "t", "statut": "t", "presents": "n"},
    "partenaires": {"nom": "t", "type": "t", "contact": "t", "telephone": "t",
                    "email": "t", "statut": "t", "apport": "n"},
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
DATE_FIELDS = {"finances": "date", "activites": "date", "courriers": "date", "reunions": "date",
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
COMMON_PW = {"12345678", "123456789", "1234567890", "azerty123", "azertyuiop1", "qwerty123", "password1",
             "motdepasse1", "admin1234", "admin12345", "adepharm1", "adepharm123", "adepharm2026", "abcd1234"}
MODULES = (set(FIELDS) - {"transactions"}) | {"general", "validations"}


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
    """CREATE TABLE IF NOT EXISTS vault (id TEXT PRIMARY KEY, platform TEXT NOT NULL, label TEXT NOT NULL, login TEXT, url TEXT,
       recovery TEXT, secret_enc TEXT NOT NULL, notes_enc TEXT, created_by TEXT, created_at {BIG}, updated_by TEXT, updated_at {BIG})""",
    """CREATE TABLE IF NOT EXISTS delegations (id TEXT PRIMARY KEY, delegate TEXT NOT NULL, starts_at {BIG}, ends_at {BIG},
       reason TEXT, created_by TEXT, created_at {BIG}, revoked_at {BIG}, revoked_by TEXT)""",
]


class GovMixin:
    """Requêtes de gouvernance, communes à SQLite et PostgreSQL. Les opérations sensibles sont atomiques (une transaction)."""

    def gov_init(self):
        with self._tx() as c:
            for ddl in GOV_DDL:
                c.execute(ddl.format(BIG=self.BIG, NUM=self.NUM))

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

    def val_decide(self, vid, status, by, now, reason, via, ops, target, notes):
        """Décision + exécution de l'opération + notifications : tout ou rien. Une demande ne se traite qu'une fois."""
        with self._tx() as c:
            q = self.Q
            n = c.execute(q("""UPDATE validations SET status=?, decided_by=?, decided_at=?, reason=?, via_delegation=?
                               WHERE id=? AND status='en_attente'"""), (status, by, now, reason, via, vid)).rowcount
            if n != 1:
                return "done"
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

    def audit_delete(self, aid):
        with self._c() as c:
            return c.execute("DELETE FROM audit WHERE id=?", (aid,)).rowcount > 0

    def audit_clear(self):
        with self._c() as c:
            return c.execute("DELETE FROM audit").rowcount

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

    def audit_delete(self, aid):
        with self.pool.connection() as c:
            return c.execute("DELETE FROM audit WHERE id=%s RETURNING id", (aid,)).fetchone() is not None

    def audit_clear(self):
        with self.pool.connection() as c:
            return c.execute("DELETE FROM audit").rowcount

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
            g.sid = session["sid"]
            g.user = {"username": row["username"], "role": row["role"], "display_name": row["display_name"] or ""}
            return f(*a, **k)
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
            "finance_write": can_write_finances(role)}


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
                v = 0
        else:
            v = str(v if v is not None else "")[: 2000 if k in ("description", "ordre") else 500]
        out[k] = v
    if col == "projets":
        out["avancement"] = max(0, min(100, out["avancement"]))
        img = out["image"].strip()
        out["image"] = img if img.lower().startswith("https://") else ""  # https uniquement
        out["publie"] = "Oui" if out["publie"] == "Oui" else "Non"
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
                "proof_required": True, "alert_pct": 50, "delegation_max_days": 30}
KINDS = {"depense": "Dépense au-delà du seuil", "modification": "Modification d'une opération validée",
         "annulation": "Annulation d'une opération", "exceptionnelle": "Opération exceptionnelle"}


def gov():
    s = dict(GOV_DEFAULTS)
    s.update({k: v for k, v in (store.get("config", "gouvernance") or {}).items() if k in GOV_DEFAULTS})
    return s


def fcfa(n):
    return f"{int(n):,}".replace(",", " ") + " FCFA"


def finance_guard(action, data, old=None, rid=""):
    """Contrôle côté serveur : qui peut écrire dans la trésorerie, et quand la validation du président est obligatoire."""
    role = g.user["role"]
    if not can_write_finances(role):
        raise ApiError("La trésorerie est tenue par le trésorier. Le président la supervise : il consulte et valide, sans la modifier.", 403)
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
    data, rid = clean(col, body(), strict=True), uuid.uuid4().hex[:12]
    if col == "transactions" and not data["partenaire"]:
        raise ApiError("Partenaire manquant")
    if col == "projets" and g.user["role"] != "president":
        data["publie"] = "Non"  # seul l'administrateur publie
    if col == "finances":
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
    data = clean(col, body(), strict=True)
    if col == "transactions" and not data["partenaire"]:
        raise ApiError("Partenaire manquant")
    if col == "finances":
        old = store.get(col, rid)
        if not old:
            raise ApiError("Ligne introuvable (supprimée par un autre utilisateur ?)", 404)
        finance_guard("update", data, old, rid)
    if col == "projets" and g.user["role"] != "president":
        old = store.get(col, rid) or {}
        data["publie"] = old.get("publie", "Non")
        if data["publie"] == "Oui" and any(data.get(k) != old.get(k) for k in PUBLIC_FIELDS):
            # un projet publié, modifié par un non-administrateur, repasse hors ligne jusqu'à validation du président
            data["publie"] = "Non"
            audit("Projet retiré du site public (modifié, à revalider)", "projets", label(col, data))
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
    audit("Suppression", col, label(col, store.get(col, rid) or {}))
    store.delete(col, rid)
    if col == "partenaires":  # supprime aussi les transactions du partenaire
        store.delete_partner_tx(rid)
    return jsonify(ok=True)


@app.post("/api/restore")
@need("president")
def restore():
    d = body()
    skip = [] if can_write_finances("president") else ["finances"]  # la trésorerie relève du trésorier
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
    return jsonify(ok=True, lignes=len(rows), collections=cols, ignorees=[k for k in skip if k in d])


@app.post("/api/restore/undo")
@need("president")
def undo_restore():
    snap = store.get("config", "snapshot")
    if not snap:
        raise ApiError("Aucune restauration à annuler.", 404)
    cols = [c for c in FIELDS if c != "finances" or can_write_finances("president")]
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
        return (f"{KINDS[kind]} — {data['libelle'] or data['categorie'] or 'opération'}", data["montant"], data["categorie"],
                {"op": "create", "data": data, "motif": motif}, "")
    target = str(d.get("target", ""))
    old = store.get("finances", target)
    if not old:
        raise ApiError("Opération introuvable.", 404)
    if store.val_target_busy(target):
        raise ApiError("Une demande est déjà en cours pour cette opération.", 409)
    if kind == "modification":
        data = clean("finances", d.get("data"), strict=True)
        if data["montant"] <= 0:
            raise ApiError("Le montant doit être supérieur à zéro.")
        if all(data[k] == old.get(k) for k in data):
            raise ApiError("Aucune modification détectée.")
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
               "delegation_max_days": int(d.get("delegation_max_days", st["delegation_max_days"]))}
    except (TypeError, ValueError):
        raise ApiError("Valeur numérique invalide.")
    if not (0 <= new["seuil"] <= 10**12 and 0 <= new["alert_pct"] <= 100 and 1 <= new["delegation_max_days"] <= 90):
        raise ApiError("Valeur hors limites (seuil ≥ 0, alerte 0–100 %, délégation 1–90 jours).")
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
@need("contributeur")
def upload():
    f, m = request.files.get("file"), request.form.get("module", "")
    ref = request.form.get("ref_id", "")[:64]
    if m not in MODULES:
        raise ApiError("Module inconnu", 404)
    if not allowed(m, g.user["role"]) or (m == "finances" and not can_write_finances(g.user["role"])):
        raise ApiError("Droits insuffisants", 403)
    if not f or not f.filename:
        raise ApiError("Aucun fichier")
    name = os.path.basename(f.filename.replace("\\", "/"))[:150]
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
    for r in store.files(mod, ref):
        if (r["module"] == "validations" and mod == "validations") or allowed(r["module"], g.user["role"]):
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
    if f and f["module"] == "validations":  # les justificatifs d'une demande soumise sont intouchables
        v = store.val_get(f["ref_id"])
        if g.user["role"] != "tresorier" or not v or v["requested_by"] != g.user["username"] or v["status"] != "brouillon":
            raise ApiError("Droits insuffisants", 403)
    elif g.user["role"] != "president":
        raise ApiError("Droits insuffisants", 403)
    store.file_remove(fid, g.user["username"])  # suppression « douce » : le fichier reste en base
    audit("Document supprimé", f["module"] if f else "", f["name"] if f else fid)
    return jsonify(ok=True)


@app.get("/api/users")
@need("president")
def list_users():
    return jsonify(users=store.users())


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
        audit("Mot de passe réinitialisé", name)
    return jsonify(ok=True)


@app.delete("/api/users/<name>")
@need("president")
def delete_user(name):
    if name == g.user["username"]:
        raise ApiError("Vous ne pouvez pas supprimer votre propre compte.")
    m = store.mandate_active()
    if m and name in (m["president"], m["treasurer"]):
        raise ApiError("Ce compte occupe une fonction du mandat en cours : procédez d'abord au renouvellement du bureau.", 409)
    store.del_user(name)
    store.sessions_revoke(name)
    audit("Compte supprimé", name)
    return jsonify(ok=True)


# ================================================================== journal d'audit (administrateur uniquement)
@app.get("/api/audit")
@need("president")
def list_audit():
    rows = store.audit_list()
    for r in rows:
        r["at"] = str(r["at"])[:19]
    return jsonify(rows)


@app.delete("/api/audit/<int:aid>")
@need("president")
def delete_audit(aid):
    if not store.audit_delete(aid):
        raise ApiError("Entrée introuvable", 404)
    return jsonify(ok=True)


@app.delete("/api/audit")
@need("president")
def clear_audit():
    return jsonify(ok=True, supprimees=store.audit_clear())


# ================================================================== pages
@app.get("/api/public/projets")
def public_projets():
    """Projets publiés par l'administrateur : visibles sans connexion, champs non sensibles uniquement."""
    out = []
    for col, rid, d in store.records():
        if col == "projets" and d.get("publie") == "Oui" and d.get("statut") != "Annulée":
            out.append({"id": rid, **{k: d.get(k, "") for k in ("nom", "description", "lieu", "echeance", "statut", "image")}})
    out.sort(key=lambda p: p["echeance"] or "9999")
    r = jsonify(out)
    r.headers["Cache-Control"] = "public, max-age=60"
    return r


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

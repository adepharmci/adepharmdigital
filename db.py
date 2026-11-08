"""Accès à la base : PostgreSQL (production, DATABASE_URL) ou SQLite (tests locaux).

- run(sql, ...)       : une requête, validée tout de suite
- atomic(fn, lock)    : plusieurs requêtes dans UNE transaction (tout ou rien)
- migrate()           : migrations de schéma versionnées (table schema_migrations)
- audit(...)          : journal d'audit chaîné par hachage (voir plus bas)
"""
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone

URL = os.environ.get("DATABASE_URL")
PG = bool(URL)
SQLITE_PATH = os.environ.get("LOCAL_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "adepharm-local.db"))

if PG:
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    from psycopg_pool import ConnectionPool

    pool = ConnectionPool(
        URL,
        min_size=int(os.environ.get("POOL_MIN", "1")),
        max_size=int(os.environ.get("POOL_MAX", "5")),  # Neon gratuit : rester bas
        max_idle=300,        # ferme les connexions inutilisées depuis 5 min
        max_lifetime=1800,   # recycle chaque connexion au bout de 30 min
        timeout=15,          # attente maximale d'une connexion libre
        kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row, "sslmode": "require"},
        check=ConnectionPool.check_connection,  # vérifie la connexion avant usage (Neon s'endort)
        open=False,
    )
    pool.open(wait=True, timeout=30)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def js(d):
    """Valeur JSON à enregistrer."""
    return Jsonb(d) if PG else json.dumps(d, ensure_ascii=False)


def unjs(v):
    return json.loads(v) if isinstance(v, str) else v


def _rows(cur):
    return [dict(r) for r in cur.fetchall()] if cur.description else []


class Tx:
    """Requêtes liées à la même transaction. Toujours des paramètres (?), jamais de texte collé."""

    def __init__(self, c):
        self.c = c

    def __call__(self, sql, *p):
        return _rows(self.c.execute(sql.replace("?", "%s") if PG else sql, p))

    def many(self, sql, rows):
        if PG:
            with self.c.cursor() as cur:
                cur.executemany(sql.replace("?", "%s"), rows)
        else:
            self.c.executemany(sql, rows)


def atomic(fn, lock=False):
    """fn(q) s'exécute dans une seule transaction ; en cas d'erreur tout est annulé.
    lock=True : un seul écrivain à la fois (verrou PostgreSQL de transaction / BEGIN IMMEDIATE)."""
    if PG:
        with pool.connection() as c, c.transaction():
            if lock:
                c.execute("SELECT pg_advisory_xact_lock(727002)")
            return fn(Tx(c))
    c = sqlite3.connect(SQLITE_PATH, timeout=15, isolation_level=None)
    c.row_factory = sqlite3.Row
    try:
        c.execute("BEGIN IMMEDIATE")
        try:
            out = fn(Tx(c))
        except BaseException:
            c.execute("ROLLBACK")
            raise
        c.execute("COMMIT")
        return out
    finally:
        c.close()


def run(sql, *p):
    return atomic(lambda q: q(sql, *p))


# ------------------------------------------------------------------ migrations
AUTOID = "BIGSERIAL PRIMARY KEY" if PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
_BYTES = "BYTEA" if PG else "BLOB"

# (version, nom, {"pg": [...], "sqlite": [...]}, facultative)
# Règle : ne jamais modifier une migration déjà publiée — en ajouter une nouvelle.
MIGRATIONS = [
    (1, "schéma de base", {
        "pg": [
            "CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, role TEXT NOT NULL)",
            "ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check",
            """CREATE TABLE IF NOT EXISTS records (collection TEXT NOT NULL, id TEXT NOT NULL, data JSONB NOT NULL,
               seq BIGSERIAL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by TEXT, PRIMARY KEY (collection, id))""",
            """CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, module TEXT NOT NULL, ref_id TEXT NOT NULL DEFAULT '',
               name TEXT NOT NULL, mime TEXT, size INTEGER, mandat TEXT, note TEXT, uploaded_by TEXT,
               uploaded_at TIMESTAMPTZ DEFAULT now(), removed INTEGER NOT NULL DEFAULT 0, removed_by TEXT, data BYTEA NOT NULL)""",
        ],
        "sqlite": [
            "CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, role TEXT NOT NULL)",
            """CREATE TABLE IF NOT EXISTS records (seq INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT NOT NULL, id TEXT NOT NULL,
               data TEXT NOT NULL, updated_by TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE (collection, id))""",
            """CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, module TEXT NOT NULL, ref_id TEXT NOT NULL DEFAULT '',
               name TEXT NOT NULL, mime TEXT, size INTEGER, mandat TEXT, note TEXT, uploaded_by TEXT,
               uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP, removed INTEGER NOT NULL DEFAULT 0, removed_by TEXT, data BLOB NOT NULL)""",
        ]}, False),
    (2, "index sur les champs filtrés", {
        "pg": ["CREATE INDEX IF NOT EXISTS records_col_idx ON records (collection, seq)",
               "CREATE INDEX IF NOT EXISTS files_ref_idx ON files (module, ref_id, removed)",
               "CREATE INDEX IF NOT EXISTS files_date_idx ON files (uploaded_at)"],
        "sqlite": ["CREATE INDEX IF NOT EXISTS records_col_idx ON records (collection, seq)",
                   "CREATE INDEX IF NOT EXISTS files_ref_idx ON files (module, ref_id, removed)",
                   "CREATE INDEX IF NOT EXISTS files_date_idx ON files (uploaded_at)"]}, False),
    (3, "journal d'audit", {
        "pg": [f"""CREATE TABLE IF NOT EXISTS audit (id {AUTOID}, at TEXT NOT NULL, actor TEXT, action TEXT NOT NULL, module TEXT,
                   record_id TEXT, old_json TEXT, new_json TEXT, ip TEXT, prev_hash TEXT NOT NULL, hash TEXT NOT NULL)""",
               "CREATE INDEX IF NOT EXISTS audit_at_idx ON audit (at)",
               "CREATE INDEX IF NOT EXISTS audit_login_idx ON audit (action, at)",
               "CREATE INDEX IF NOT EXISTS audit_actor_idx ON audit (actor)"],
        "sqlite": [f"""CREATE TABLE IF NOT EXISTS audit (id {AUTOID}, at TEXT NOT NULL, actor TEXT, action TEXT NOT NULL, module TEXT,
                   record_id TEXT, old_json TEXT, new_json TEXT, ip TEXT, prev_hash TEXT NOT NULL, hash TEXT NOT NULL)""",
                   "CREATE INDEX IF NOT EXISTS audit_at_idx ON audit (at)",
                   "CREATE INDEX IF NOT EXISTS audit_login_idx ON audit (action, at)",
                   "CREATE INDEX IF NOT EXISTS audit_actor_idx ON audit (actor)"]}, False),
    (4, "journal d'audit non modifiable (déclencheurs)", {
        "pg": ["""CREATE OR REPLACE FUNCTION audit_immutable() RETURNS trigger AS $$
                  BEGIN RAISE EXCEPTION 'journal immuable'; END; $$ LANGUAGE plpgsql""",
               "DROP TRIGGER IF EXISTS audit_no_change ON audit",
               "CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE ON audit FOR EACH ROW EXECUTE FUNCTION audit_immutable()"],
        "sqlite": ["CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT, 'journal immuable'); END",
                   "CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT, 'journal immuable'); END"]}, True),
]


def migrate():
    def apply(q):
        q("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
        done = {r["version"] for r in q("SELECT version FROM schema_migrations")}
        for version, name, sql, optional in MIGRATIONS:
            if version in done:
                continue
            q("SAVEPOINT mig")
            try:
                for stmt in sql["pg" if PG else "sqlite"]:
                    q(stmt)
            except Exception as e:  # une migration facultative qui échoue ne bloque pas le démarrage
                q("ROLLBACK TO SAVEPOINT mig")
                if not optional:
                    raise
                print(f"[migration {version}] ignorée : {e}")
                continue
            q("RELEASE SAVEPOINT mig")
            q("INSERT INTO schema_migrations (version, name, applied_at) VALUES (?,?,?)", version, name, now())
    atomic(apply, lock=True)


# ------------------------------------------------------------------ journal d'audit
# Chaque ligne contient le hachage de la précédente : modifier ou supprimer une ligne
# casse la chaîne (vérifiable par verify_audit) ; des déclencheurs SQL bloquent aussi UPDATE/DELETE.
def _canon(e):
    return json.dumps(e, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def audit(q, actor, action, module="", rid="", old=None, new=None, ip=""):
    last = q("SELECT hash FROM audit ORDER BY id DESC LIMIT 1")
    prev = last[0]["hash"] if last else "0" * 64
    e = {"at": now(), "actor": actor or "", "action": action, "module": module or "", "record_id": rid or "",
         "old": old, "new": new, "ip": ip or ""}
    q("INSERT INTO audit (at,actor,action,module,record_id,old_json,new_json,ip,prev_hash,hash) VALUES (?,?,?,?,?,?,?,?,?,?)",
      e["at"], e["actor"], action, e["module"], e["record_id"],
      _canon(old) if old is not None else None, _canon(new) if new is not None else None, e["ip"], prev,
      hashlib.sha256((prev + _canon(e)).encode()).hexdigest())


def verify_audit():
    prev, n = "0" * 64, 0
    for r in run("SELECT * FROM audit ORDER BY id"):
        e = {"at": r["at"], "actor": r["actor"] or "", "action": r["action"], "module": r["module"] or "",
             "record_id": r["record_id"] or "", "old": json.loads(r["old_json"]) if r["old_json"] else None,
             "new": json.loads(r["new_json"]) if r["new_json"] else None, "ip": r["ip"] or ""}
        if r["prev_hash"] != prev or r["hash"] != hashlib.sha256((prev + _canon(e)).encode()).hexdigest():
            return {"ok": False, "checked": n, "broken_id": r["id"]}
        prev, n = r["hash"], n + 1
    return {"ok": True, "checked": n, "broken_id": None}

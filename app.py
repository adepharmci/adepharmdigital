"""ADEPHARM — serveur de gestion (Flask).

- Mode LOCAL (test sur un ordinateur) : si DATABASE_URL est absent, les données
  sont gardées dans un fichier SQLite (adepharm-local.db).
- Mode PRODUCTION : DATABASE_URL = base PostgreSQL externe partagée par toutes
  les instances (Neon, Supabase, ...). Le serveur ne garde alors aucune donnée.
"""
import json
import os
import re
import secrets
import sqlite3
import threading
import uuid
import webbrowser
from datetime import timedelta
from functools import wraps

from flask import Flask, g, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = os.environ.get("DATABASE_URL")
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
    "transactions": {"partenaire": "t", "date": "t", "type": "t", "montant": "n",
                     "mode": "t", "libelle": "t"},
    "projets": {"nom": "t", "responsable": "t", "echeance": "t", "statut": "t", "budget": "n",
                "lieu": "t", "description": "t", "image": "t", "publie": "t"},
}
# Onglets réservés à l'administrateur (modifiable avec la variable ADMIN_ONLY, ex. "finances,partenaires")
ADMIN_ONLY = {x.strip() for x in os.environ.get("ADMIN_ONLY", "finances").split(",")} & set(FIELDS)
if "partenaires" in ADMIN_ONLY:  # les transactions suivent leur onglet
    ADMIN_ONLY.add("transactions")
RANK = {"lecteur": 0, "contributeur": 1, "president": 2}
USER_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
DUMMY_HASH = generate_password_hash("dummy")


# ================================================================== stockage
class SqliteStore:
    """Mode local : un simple fichier, aucune installation."""

    def __init__(self, path):
        self.path = path

    def _c(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        return c

    def init(self, admin_name, admin_hash):
        with self._c() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('president','contributeur','lecteur')))""")
            c.execute("""CREATE TABLE IF NOT EXISTS records (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT NOT NULL,
                id TEXT NOT NULL, data TEXT NOT NULL, updated_by TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE (collection, id))""")
            if admin_hash and not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                c.execute("INSERT OR IGNORE INTO users VALUES (?,?, 'president')",
                          (admin_name, admin_hash))

    def user(self, name):
        with self._c() as c:
            r = c.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
        return dict(r) if r else None

    def users(self):
        with self._c() as c:
            return [dict(r) for r in c.execute("SELECT username, role FROM users ORDER BY username")]

    def add_user(self, name, h, role):
        with self._c() as c:
            return c.execute("INSERT OR IGNORE INTO users VALUES (?,?,?)", (name, h, role)).rowcount > 0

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

    def get(self, col, rid):
        with self._c() as c:
            r = c.execute("SELECT data FROM records WHERE collection=? AND id=?", (col, rid)).fetchone()
        return json.loads(r["data"]) if r else None

    def delete_partner_tx(self, pid):
        with self._c() as c:
            c.execute("DELETE FROM records WHERE collection='transactions' AND json_extract(data,'$.partenaire')=?", (pid,))

    def replace_all(self, rows, by):
        with self._c() as c:  # une seule transaction
            c.execute("DELETE FROM records")
            c.executemany("""INSERT INTO records (collection,id,data,updated_by) VALUES (?,?,?,?)
                             ON CONFLICT (collection,id) DO UPDATE SET data=excluded.data""",
                          [(a, b, json.dumps(d, ensure_ascii=False), by) for a, b, d in rows])

    def ping(self):
        with self._c() as c:
            c.execute("SELECT 1")


class PgStore:
    """Production : PostgreSQL externe, partagé par toutes les instances."""

    def __init__(self, url):
        from psycopg.rows import dict_row
        from psycopg.types.json import Jsonb
        from psycopg_pool import ConnectionPool
        self.Jsonb = Jsonb
        self.pool = ConnectionPool(
            url, min_size=1, max_size=int(os.environ.get("DB_POOL_MAX", "5")),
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
                    role TEXT NOT NULL CHECK (role IN ('president','contributeur','lecteur')))""")
                c.execute("""CREATE TABLE IF NOT EXISTS records (
                    collection TEXT NOT NULL, id TEXT NOT NULL, data JSONB NOT NULL,
                    seq BIGSERIAL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_by TEXT, PRIMARY KEY (collection, id))""")
                c.execute("CREATE INDEX IF NOT EXISTS records_seq_idx ON records (seq)")
                if admin_hash and not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                    c.execute("INSERT INTO users VALUES (%s,%s,'president') ON CONFLICT DO NOTHING",
                              (admin_name, admin_hash))
            finally:
                c.execute("SELECT pg_advisory_unlock(727001)")

    def user(self, name):
        with self.pool.connection() as c:
            return c.execute("SELECT * FROM users WHERE username=%s", (name,)).fetchone()

    def users(self):
        with self.pool.connection() as c:
            return c.execute("SELECT username, role FROM users ORDER BY username").fetchall()

    def add_user(self, name, h, role):
        with self.pool.connection() as c:
            return c.execute("INSERT INTO users VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING username",
                             (name, h, role)).fetchone() is not None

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

    def get(self, col, rid):
        with self.pool.connection() as c:
            r = c.execute("SELECT data FROM records WHERE collection=%s AND id=%s", (col, rid)).fetchone()
        return r["data"] if r else None

    def delete_partner_tx(self, pid):
        with self.pool.connection() as c:
            c.execute("DELETE FROM records WHERE collection='transactions' AND data->>'partenaire'=%s", (pid,))

    def replace_all(self, rows, by):
        with self.pool.connection() as c, c.transaction():
            c.execute("DELETE FROM records")
            with c.cursor() as cur:
                cur.executemany("""INSERT INTO records (collection,id,data,updated_by) VALUES (%s,%s,%s,%s)
                                   ON CONFLICT (collection,id) DO UPDATE SET data=EXCLUDED.data""",
                                [(a, b, self.Jsonb(d), by) for a, b, d in rows])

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

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config.update(
    SECRET_KEY=secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,
)


class ApiError(Exception):
    def __init__(self, msg, code=400):
        self.msg, self.code = msg, code


@app.errorhandler(ApiError)
def _api_error(e):
    return jsonify(error=e.msg), e.code


@app.errorhandler(413)
def _too_big(_):
    return jsonify(error="Fichier trop volumineux"), 413


# ================================================================== authentification
def need(role):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **k):
            name = session.get("u")
            row = store.user(name) if name else None  # rôle relu à chaque requête
            if not row:
                raise ApiError("Non connecté", 401)
            if RANK[row["role"]] < RANK[role]:
                raise ApiError("Droits insuffisants", 403)
            g.user = {"username": row["username"], "role": row["role"]}
            return f(*a, **k)
        return wrapper
    return deco


def body():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        raise ApiError("Requête invalide")
    return d


def check_pw(p):
    if not isinstance(p, str) or len(p) < 6:
        raise ApiError("6 caractères minimum.")


@app.post("/api/login")
def login():
    d = body()
    name = str(d.get("username", "")).strip().lower()
    u = store.user(name)
    ok = check_password_hash(u["password_hash"] if u else DUMMY_HASH, str(d.get("password", "")))
    if not (ok and u):
        raise ApiError("Identifiant ou mot de passe incorrect.", 401)
    session.clear()
    session.permanent = True
    session["u"] = u["username"]
    return jsonify(username=u["username"], role=u["role"], admin_only=sorted(ADMIN_ONLY))


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/me")
@need("lecteur")
def me():
    return jsonify({**g.user, "admin_only": sorted(ADMIN_ONLY)})


@app.post("/api/password")
@need("lecteur")
def change_password():
    d = body()
    check_pw(d.get("new"))
    row = store.user(g.user["username"])
    if not check_password_hash(row["password_hash"], str(d.get("old", ""))):
        raise ApiError("Ancien mot de passe incorrect.", 403)
    store.set_password(g.user["username"], generate_password_hash(d["new"]))
    return jsonify(ok=True)


# ================================================================== données
def clean(col, d):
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
            v = str(v if v is not None else "")[: 2000 if k == "description" else 500]
        out[k] = v
    if col == "projets":
        img = out["image"].strip()
        out["image"] = img if img.lower().startswith(("https://", "http://")) else ""
        out["publie"] = "Oui" if out["publie"] == "Oui" else "Non"
    return out


def check_col(col):
    if col not in FIELDS:
        raise ApiError("Collection inconnue", 404)
    if col in ADMIN_ONLY and g.user["role"] != "president":
        raise ApiError("Réservé à l'administrateur", 403)


@app.get("/api/data")
@need("lecteur")
def all_data():
    out = {k: [] for k in FIELDS}
    for col, rid, data in store.records():
        if col in out and (col not in ADMIN_ONLY or g.user["role"] == "president"):
            out[col].append({"id": rid, **data})
    return jsonify(out)


@app.post("/api/c/<col>")
@need("contributeur")
def create(col):
    check_col(col)
    data, rid = clean(col, body()), uuid.uuid4().hex[:12]
    if col == "transactions" and not data["partenaire"]:
        raise ApiError("Partenaire manquant")
    if col == "projets" and g.user["role"] != "president":
        data["publie"] = "Non"  # seul l'administrateur publie
    store.add(col, rid, data, g.user["username"])
    return jsonify({"id": rid, **data}), 201


@app.put("/api/c/<col>/<rid>")
@need("contributeur")
def update(col, rid):
    check_col(col)
    data = clean(col, body())
    if col == "transactions" and not data["partenaire"]:
        raise ApiError("Partenaire manquant")
    if col == "projets" and g.user["role"] != "president":
        data["publie"] = (store.get(col, rid) or {}).get("publie", "Non")
    if not store.update(col, rid, data, g.user["username"]):
        raise ApiError("Ligne introuvable (supprimée par un autre utilisateur ?)", 404)
    return jsonify({"id": rid, **data})


@app.delete("/api/c/<col>/<rid>")
@need("president")
def delete(col, rid):
    check_col(col)
    store.delete(col, rid)
    if col == "partenaires":  # supprime aussi les transactions du partenaire
        store.delete_partner_tx(rid)
    return jsonify(ok=True)


@app.post("/api/restore")
@need("president")
def restore():
    d = body()
    if not any(k in d for k in FIELDS) or not all(isinstance(d[k], list) for k in FIELDS if k in d):
        raise ApiError("Fichier de sauvegarde non valide")
    rows = []
    for col in FIELDS:
        for item in d.get(col, []):
            if not isinstance(item, dict):
                raise ApiError("Fichier de sauvegarde non valide")
            rows.append((col, str(item.get("id") or uuid.uuid4().hex[:12])[:64], clean(col, item)))
    store.replace_all(rows, g.user["username"])
    return jsonify(ok=True, lignes=len(rows))


# ================================================================== utilisateurs (administrateur)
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
    check_pw(d.get("password"))
    if not store.add_user(name, generate_password_hash(d["password"]), role):
        raise ApiError("Cet identifiant existe déjà.", 409)
    return jsonify(ok=True), 201


@app.put("/api/users/<name>")
@need("president")
def edit_user(name):
    d = body()
    check_pw(d.get("password"))
    if not store.set_password(name, generate_password_hash(d["password"])):
        raise ApiError("Utilisateur introuvable", 404)
    return jsonify(ok=True)


@app.delete("/api/users/<name>")
@need("president")
def delete_user(name):
    if name == g.user["username"]:
        raise ApiError("Vous ne pouvez pas supprimer votre propre compte.")
    store.del_user(name)
    return jsonify(ok=True)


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
    return send_from_directory("static", "index.html")


@app.after_request
def headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    if (request.path.startswith("/api/") or request.path == "/") and "Cache-Control" not in r.headers:
        r.headers["Cache-Control"] = "no-store"
    return r


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    if LOCAL:
        url = f"http://127.0.0.1:{port}"
        print("\n" + "=" * 58)
        print(" ADEPHARM — MODE TEST LOCAL (données dans adepharm-local.db)")
        print(f" Adresse      : {url}")
        print(f" Identifiant  : {ADMIN_NAME}")
        print(f" Mot de passe : {ADMIN_PW}   (changez-le dans « Sauvegarde »)")
        print(" Pour arrêter : fermez cette fenêtre ou Ctrl+C")
        print("=" * 58 + "\n")
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
        app.run(host="127.0.0.1", port=port)
    else:
        app.run(host="0.0.0.0", port=port)

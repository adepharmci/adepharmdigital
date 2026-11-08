"""ADEPHARM — serveur de gestion (Flask). Base de données : voir db.py."""
import hmac
import io
import json
import mimetypes
import os
import re
import secrets
import tempfile
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import quote

from flask import Flask, Response, g, jsonify, request, send_file, send_from_directory, session
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import db

PRODUCTION = (os.environ.get("APP_ENV", "").lower() == "production"
              or os.environ.get("RENDER", "").lower() == "true")
if PRODUCTION and not db.PG:
    raise RuntimeError("DATABASE_URL est obligatoire en production : SQLite ne peut pas être utilisé sur Render.")
LOCAL = not db.PG  # SQLite uniquement pour le développement et les tests locaux.
BASE = os.path.dirname(os.path.abspath(__file__))

# ------------------------------------------------------------------ règles métier
FIELDS = {  # champs acceptés par collection : t = texte, n = nombre
    "membres": {"nom": "t", "prenoms": "t", "promotion": "t", "telephone": "t",
                "fonction": "t", "statut": "t", "attendu": "n", "paye": "n"},
    "finances": {"date": "t", "type": "t", "categorie": "t", "montant": "n", "libelle": "t", "mode": "t"},
    "activites": {"nom": "t", "date": "t", "lieu": "t", "statut": "t", "presents": "n"},
    "partenaires": {"nom": "t", "type": "t", "contact": "t", "telephone": "t",
                    "email": "t", "statut": "t", "apport": "n"},
    "courriers": {"objet": "t", "type": "t", "date": "t", "reference": "t", "correspondant": "t", "statut": "t"},
    "reunions": {"titre": "t", "type": "t", "date": "t", "lieu": "t", "ordre": "t", "statut": "t"},
    "ressources": {"titre": "t", "type": "t", "matiere": "t", "niveau": "t", "annee": "t",
                   "auteur": "t", "description": "t"},
    "transactions": {"partenaire": "t", "date": "t", "type": "t", "montant": "n", "mode": "t", "libelle": "t"},
    "projets": {"nom": "t", "responsable": "t", "echeance": "t", "statut": "t", "budget": "n",
                "lieu": "t", "description": "t", "image": "t", "publie": "t"},
}
CHOICES = {("finances", "type"): {"Recette", "Dépense"}, ("transactions", "type"): {"Apport reçu", "Paiement versé"}}
DATE_FIELDS = {"date", "echeance"}
LONG_FIELDS = {"description", "ordre"}
MASK = {"telephone", "email"}  # jamais écrits en clair dans le journal d'audit
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
USER_RE = re.compile(r"^[a-z0-9._-]{3,32}$")

RANK = {"lecteur": 0, "contributeur": 1, "secretaire": 2, "president": 3}
ADMIN_ONLY = {"finances"}            # administrateur uniquement
SG_ONLY = {"courriers", "reunions"}  # secrétaire général + administrateur
MODULES = (set(FIELDS) - {"transactions"}) | {"general"}  # modules qui acceptent des documents
FILE_EXT = {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "txt", "odt", "ods", "odp",
            "png", "jpg", "jpeg", "webp", "zip"}
MAX_UP = 8 * 1024 * 1024
LOGIN_WINDOW = timedelta(minutes=15)


def min_role(col):
    return "president" if col in ADMIN_ONLY else "secretaire" if col in SG_ONLY else "lecteur"


def allowed(col, role):
    return RANK[role] >= RANK[min_role(col)]


# ------------------------------------------------------------------ application
def secret_key():
    configured = os.environ.get("SECRET_KEY", "")
    if configured:
        if PRODUCTION and len(configured) < 32:
            raise RuntimeError("SECRET_KEY doit contenir au moins 32 caractères en production.")
        return configured
    if PRODUCTION:
        raise RuntimeError("SECRET_KEY est obligatoire en production.")
    path = os.path.join(BASE, ".secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config.update(
    SECRET_KEY=secret_key(),
    SESSION_COOKIE_NAME="adepharm" if LOCAL else "__Host-adepharm",  # __Host- : cookie lié au site, jamais envoyé en clair
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=not LOCAL,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
    SEND_FILE_MAX_AGE_DEFAULT=0,
)
if not LOCAL:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)  # vraie adresse IP derrière le proxy de Render

DUMMY_HASH = generate_password_hash("dummy")  # temps de réponse identique si l'identifiant n'existe pas


class ApiError(Exception):
    def __init__(self, msg, code=400):
        self.msg, self.code = msg, code


@app.errorhandler(ApiError)
def _api_error(e):
    return jsonify(error=e.msg), e.code


@app.errorhandler(413)
def _too_big(_):
    return jsonify(error="Fichier trop volumineux"), 413


@app.errorhandler(500)
def _server_error(_):
    return jsonify(error="Erreur interne du serveur"), 500


# ------------------------------------------------------------------ sécurité : CSRF, accès, en-têtes
@app.before_request
def csrf_protect():
    """Toute requête qui modifie des données doit renvoyer le jeton de la session (en-tête X-CSRF-Token)."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path.startswith("/api/") and request.path != "/api/login":
        sent, real = request.headers.get("X-CSRF-Token", ""), session.get("csrf", "")
        if not real or not hmac.compare_digest(sent.encode(), real.encode()):
            raise ApiError("Jeton de sécurité invalide : rechargez la page.", 403)


def need(role):
    """Décorateur obligatoire sur toute route /api/ non publique : connexion + rôle minimum."""
    def deco(f):
        @wraps(f)
        def wrapper(*a, **k):
            name = session.get("u")
            rows = db.run("SELECT username, role FROM users WHERE username=?", name) if name else []
            if not rows:  # le rôle est relu en base à chaque requête : un changement s'applique tout de suite
                raise ApiError("Non connecté", 401)
            if RANK[rows[0]["role"]] < RANK[role]:
                raise ApiError("Droits insuffisants", 403)
            g.user = rows[0]
            return f(*a, **k)
        return wrapper
    return deco


@app.after_request
def secure_headers(r):
    csp = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
           "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
           "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if request.path == "/projets":  # page publique : script intégré + images des projets (https)
        csp = csp.replace("script-src 'self'", "script-src 'self' 'unsafe-inline'").replace("img-src 'self' data:", "img-src 'self' data: https:")
    r.headers.setdefault("Content-Security-Policy", csp)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    if not LOCAL:
        r.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if (request.path.startswith("/api/") or request.path == "/") and "Cache-Control" not in r.headers:
        r.headers["Cache-Control"] = "no-store"
    return r


# ------------------------------------------------------------------ outils
def body():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        raise ApiError("Requête invalide")
    return d


def check_pw(p):
    # Politique renforcée pour tous les nouveaux mots de passe et réinitialisations.
    if not isinstance(p, str) or not 12 <= len(p) <= 200:
        raise ApiError("Mot de passe : 12 caractères minimum (200 maximum).")


def log(q, action, module="", rid="", old=None, new=None):
    """Écrit dans le journal d'audit, dans la MÊME transaction que l'opération."""
    db.audit(q, g.user["username"], action, module, rid, old, new, request.remote_addr)


def log_now(actor, action, **kw):
    db.atomic(lambda q: db.audit(q, actor, action, kw.get("module", ""), kw.get("rid", ""), None, kw.get("new"), request.remote_addr), lock=True)


def changes(old, new):
    """Seulement les champs modifiés ; téléphone/email masqués."""
    o, n = {}, {}
    for k in set(old or {}) | set(new or {}):
        a, b = (old or {}).get(k), (new or {}).get(k)
        if a == b or (a in (None, "") and b in (None, "")):
            continue
        if a not in (None, ""):
            o[k] = "***" if k in MASK else a
        if b not in (None, ""):
            n[k] = "***" if k in MASK else b
    return o or None, n or None


def clean(col, d):
    """Validation stricte des données reçues : types, bornes, dates, email, listes de valeurs."""
    if not isinstance(d, dict):
        raise ApiError("Données invalides")
    out = {}
    for k, ty in FIELDS[col].items():
        v = d.get(k)
        if ty == "n":
            try:
                n = float(v or 0)
            except (TypeError, ValueError):
                raise ApiError(f"Nombre invalide : {k}")
            if not 0 <= n <= 10**12:
                raise ApiError(f"Valeur hors limites : {k}")
            v = int(n) if n == int(n) else round(n, 2)
        else:
            v = CTRL.sub("", str(v if v is not None else "")).strip()[: 2000 if k in LONG_FIELDS else 500]
            if k in DATE_FIELDS and v:
                try:
                    datetime.strptime(v, "%Y-%m-%d")
                except ValueError:
                    raise ApiError("Date invalide (format AAAA-MM-JJ).")
            if k == "email" and v and not EMAIL.match(v):
                raise ApiError("Adresse email invalide.")
            if (col, k) in CHOICES and v not in CHOICES[(col, k)]:
                raise ApiError(f"Valeur non autorisée pour « {k} ».")
        out[k] = v
    if col == "projets":
        img = out["image"]
        out["image"] = img if img.lower().startswith(("https://", "http://")) else ""
        out["publie"] = "Oui" if out["publie"] == "Oui" else "Non"
    return out


def check_col(col):
    if col not in FIELDS:
        raise ApiError("Collection inconnue", 404)
    if not allowed(col, g.user["role"]):
        raise ApiError("Droits insuffisants", 403)


def ensure_partner(q, pid):  # relation transactions -> partenaires
    if not pid or not q("SELECT 1 FROM records WHERE collection='partenaires' AND id=?", pid):
        raise ApiError("Partenaire introuvable.")


# ------------------------------------------------------------------ connexion
def too_many_attempts(name, ip):
    since = (datetime.now(timezone.utc) - LOGIN_WINDOW).strftime("%Y-%m-%dT%H:%M:%S")
    r = db.run("SELECT COUNT(*) AS a, SUM(CASE WHEN actor=? THEN 1 ELSE 0 END) AS b FROM audit "
               "WHERE action='login_failed' AND at>? AND ip=?", name, since, ip or "")[0]
    return (r["b"] or 0) >= 5 or r["a"] >= 30  # 5 échecs par identifiant+adresse, 30 par adresse, sur 15 min


@app.post("/api/login")
def login():
    d = body()
    name, pw, ip = str(d.get("username", "")).strip().lower()[:64], str(d.get("password", ""))[:256], request.remote_addr
    if too_many_attempts(name, ip):
        raise ApiError("Trop de tentatives. Réessayez dans 15 minutes.", 429)
    rows = db.run("SELECT username, password_hash, role FROM users WHERE username=?", name)
    u = rows[0] if rows else None
    if not (check_password_hash(u["password_hash"] if u else DUMMY_HASH, pw) and u):
        log_now(name, "login_failed")
        raise ApiError("Identifiant ou mot de passe incorrect.", 401)
    session.clear()
    session.permanent = True
    session["u"], session["csrf"] = u["username"], secrets.token_urlsafe(24)
    log_now(u["username"], "login")
    return jsonify(username=u["username"], role=u["role"], csrf=session["csrf"])


@app.post("/api/logout")
def logout():
    if session.get("u"):
        log_now(session["u"], "logout")
    session.clear()
    return jsonify(ok=True)


@app.get("/api/me")
@need("lecteur")
def me():
    session.setdefault("csrf", secrets.token_urlsafe(24))  # sessions ouvertes avant la mise à jour
    return jsonify(**g.user, csrf=session["csrf"])


@app.post("/api/password")
@need("lecteur")
def change_password():
    d = body()
    check_pw(d.get("new"))

    def op(q):
        row = q("SELECT password_hash FROM users WHERE username=?", g.user["username"])[0]
        if not check_password_hash(row["password_hash"], str(d.get("old", ""))):
            raise ApiError("Ancien mot de passe incorrect.", 403)
        q("UPDATE users SET password_hash=? WHERE username=?", generate_password_hash(d["new"]), g.user["username"])
        log(q, "password_change", "users", g.user["username"])
    db.atomic(op, lock=True)
    return jsonify(ok=True)


# ------------------------------------------------------------------ données
def current_mandat():
    r = db.run("SELECT data FROM records WHERE collection='config' AND id='mandat'")
    return (db.unjs(r[0]["data"]).get("v") if r else None) or f"Bureau {datetime.now().year}"


@app.get("/api/data")
@need("lecteur")
def all_data():
    out = {k: [] for k in FIELDS}
    for r in db.run("SELECT collection, id, data FROM records ORDER BY seq"):  # une seule requête pour tout
        if r["collection"] in out and allowed(r["collection"], g.user["role"]):
            out[r["collection"]].append({"id": r["id"], **db.unjs(r["data"])})
    counts = db.run("SELECT module, ref_id, COUNT(*) AS n FROM files WHERE removed=0 GROUP BY module, ref_id")
    out["_files"] = {f"{c['module']}:{c['ref_id']}": c["n"] for c in counts if allowed(c["module"], g.user["role"])}
    out["_mandat"] = current_mandat()
    return jsonify(out)


@app.post("/api/c/<col>")
@need("contributeur")
def create(col):
    check_col(col)
    data, rid = clean(col, body()), uuid.uuid4().hex[:12]
    if col == "projets" and g.user["role"] != "president":
        data["publie"] = "Non"  # seul l'administrateur publie

    def op(q):  # opération + journal : tout ou rien
        if col == "transactions":
            ensure_partner(q, data["partenaire"])
        q("INSERT INTO records (collection, id, data, updated_by) VALUES (?,?,?,?)", col, rid, db.js(data), g.user["username"])
        log(q, "create", col, rid, *changes(None, data))
    db.atomic(op, lock=True)
    return jsonify({"id": rid, **data}), 201


@app.put("/api/c/<col>/<rid>")
@need("contributeur")
def update(col, rid):
    check_col(col)
    data = clean(col, body())

    def op(q):
        r = q("SELECT data FROM records WHERE collection=? AND id=?", col, rid)
        if not r:
            raise ApiError("Ligne introuvable (supprimée par un autre utilisateur ?)", 404)
        old = db.unjs(r[0]["data"])
        if col == "projets" and g.user["role"] != "president":
            data["publie"] = old.get("publie", "Non")
        if col == "transactions":
            ensure_partner(q, data["partenaire"])
        q("UPDATE records SET data=?, updated_at=CURRENT_TIMESTAMP, updated_by=? WHERE collection=? AND id=?",
          db.js(data), g.user["username"], col, rid)
        log(q, "update", col, rid, *changes(old, data))
    db.atomic(op, lock=True)
    return jsonify({"id": rid, **data})


@app.delete("/api/c/<col>/<rid>")
@need("president")
def delete(col, rid):
    check_col(col)

    def op(q):
        r = q("SELECT data FROM records WHERE collection=? AND id=?", col, rid)
        if not r:
            return
        q("DELETE FROM records WHERE collection=? AND id=?", col, rid)
        log(q, "delete", col, rid, *changes(db.unjs(r[0]["data"]), None))
        if col == "partenaires":  # supprime aussi ses transactions, dans la même transaction
            ids = [t["id"] for t in q("SELECT id, data FROM records WHERE collection='transactions'")
                   if db.unjs(t["data"]).get("partenaire") == rid]
            if ids:
                q("DELETE FROM records WHERE collection='transactions' AND id IN (%s)" % ",".join("?" * len(ids)), *ids)
                log(q, "delete", "transactions", rid, {"supprimées avec le partenaire": len(ids)}, None)
    db.atomic(op, lock=True)
    return jsonify(ok=True)


@app.post("/api/restore")
@need("president")
def restore():
    d = body()
    if not any(k in d for k in FIELDS) or not all(isinstance(d[k], list) for k in FIELDS if k in d):
        raise ApiError("Fichier de sauvegarde non valide")
    rows = []
    seen = set()
    partner_ids = set()
    transaction_items = []
    total = 0
    for col in FIELDS:
        for item in d.get(col, []):
            total += 1
            if total > 10000 or not isinstance(item, dict):
                raise ApiError("Sauvegarde invalide ou trop volumineuse (10 000 lignes maximum).")
            rid = str(item.get("id") or uuid.uuid4().hex[:12]).strip()
            if not rid or len(rid) > 64 or any(ord(ch) < 32 for ch in rid) or (col, rid) in seen:
                raise ApiError("Identifiant de ligne invalide ou dupliqué dans la sauvegarde.")
            seen.add((col, rid))
            clean_data = clean(col, item)
            if col == "partenaires":
                partner_ids.add(rid)
            elif col == "transactions":
                transaction_items.append(clean_data)
            rows.append((col, rid, db.js(clean_data), g.user["username"]))
    # Les transactions doivent toujours référencer un partenaire restauré.
    for transaction in transaction_items:
        if transaction.get("partenaire") not in partner_ids:
            raise ApiError("Sauvegarde incohérente : une transaction référence un partenaire absent.")

    def op(q):
        q("DELETE FROM records WHERE collection <> 'config'")
        q.many("INSERT INTO records (collection, id, data, updated_by) VALUES (?,?,?,?) "
               "ON CONFLICT (collection, id) DO UPDATE SET data=EXCLUDED.data", rows)
        log(q, "restore", "*", "", None, {"lignes": len(rows)})
    db.atomic(op, lock=True)
    return jsonify(ok=True, lignes=len(rows))


# ------------------------------------------------------------------ documents & archives
def sniff_ok(ext, data):
    """Vérifie que le contenu correspond à l'extension (un .exe renommé en .pdf est refusé)."""
    head = data[:16]
    if ext == "pdf":
        return b"%PDF" in data[:1024]
    if ext in ("docx", "xlsx", "pptx", "odt", "ods", "odp", "zip"):
        return head[:4] == b"PK\x03\x04"
    if ext in ("doc", "xls", "ppt"):
        return head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or head[:4] == b"PK\x03\x04"
    if ext == "png":
        return head[:8] == b"\x89PNG\r\n\x1a\n"
    if ext in ("jpg", "jpeg"):
        return head[:3] == b"\xff\xd8\xff"
    if ext == "webp":
        return head[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return b"\x00" not in data[:4096]  # txt, csv


@app.put("/api/mandat")
@need("president")
def set_mandat():
    v = CTRL.sub("", str(body().get("mandat", ""))).strip()[:60]
    if not v:
        raise ApiError("Mandat vide")

    def op(q):
        q("INSERT INTO records (collection, id, data, updated_by) VALUES ('config','mandat',?,?) "
          "ON CONFLICT (collection, id) DO UPDATE SET data=EXCLUDED.data", db.js({"v": v}), g.user["username"])
        log(q, "mandat_change", "config", "mandat", None, {"v": v})
    db.atomic(op, lock=True)
    return jsonify(mandat=v)


@app.post("/api/files")
@need("contributeur")
def upload():
    f, m, ref = request.files.get("file"), request.form.get("module", ""), request.form.get("ref_id", "")[:64]
    if m not in MODULES:
        raise ApiError("Module inconnu", 404)
    if not allowed(m, g.user["role"]):
        raise ApiError("Droits insuffisants", 403)
    if not f or not f.filename:
        raise ApiError("Aucun fichier")
    name = CTRL.sub("", os.path.basename(f.filename.replace("\\", "/")))[:150]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in FILE_EXT:
        raise ApiError("Type non autorisé (PDF, Word, Excel, PowerPoint, images, CSV, TXT, ZIP).")
    data = f.read(MAX_UP + 1)
    if not data:
        raise ApiError("Fichier vide")
    if len(data) > MAX_UP:
        raise ApiError(f"Fichier trop volumineux (max {MAX_UP // 1048576} Mo).", 413)
    if not sniff_ok(ext, data):
        raise ApiError("Le contenu du fichier ne correspond pas à son extension.")
    fid, note, mandat = uuid.uuid4().hex[:16], CTRL.sub("", request.form.get("note", "")).strip()[:300], current_mandat()

    def op(q):
        if ref and m != "general" and not q("SELECT 1 FROM records WHERE collection=? AND id=?", m, ref):
            raise ApiError("Élément introuvable", 404)
        q("INSERT INTO files (id, module, ref_id, name, mime, size, mandat, note, uploaded_by, data) VALUES (?,?,?,?,?,?,?,?,?,?)",
          fid, m, ref, name, mimetypes.guess_type(name)[0] or "application/octet-stream", len(data),
          mandat, note, g.user["username"], data)
        log(q, "file_upload", m, fid, None, {"nom": name, "taille": len(data), "élément": ref})
    db.atomic(op, lock=True)
    return jsonify(id=fid, name=name), 201


@app.get("/api/files")
@need("lecteur")
def list_files():
    sql, p = "SELECT id, module, ref_id, name, mime, size, mandat, note, uploaded_by, uploaded_at FROM files WHERE removed=0", []
    for col, key in (("module", "module"), ("ref_id", "ref")):
        if request.args.get(key) is not None:
            sql += f" AND {col}=?"  # nom de colonne fixe ; la valeur passe par un paramètre
            p.append(request.args[key])
    rows = db.run(sql + " ORDER BY uploaded_at DESC", *p)
    for r in rows:
        r["uploaded_at"] = str(r["uploaded_at"])[:16]
    return jsonify([r for r in rows if allowed(r["module"], g.user["role"])])


@app.get("/api/files/<fid>")
@need("lecteur")
def download(fid):
    rows = db.run("SELECT * FROM files WHERE id=? AND removed=0", fid)
    if not rows or not allowed(rows[0]["module"], g.user["role"]):
        raise ApiError("Document introuvable", 404)
    f = rows[0]
    inline = request.args.get("inline") == "1" and f["name"].rsplit(".", 1)[-1].lower() in ("pdf", "png", "jpg", "jpeg", "webp")
    r = Response(bytes(f["data"]), mimetype=f["mime"] or "application/octet-stream")
    r.headers["Content-Disposition"] = ("inline" if inline else "attachment") + "; filename*=UTF-8''" + quote(f["name"])
    r.headers["Content-Security-Policy"] = "sandbox"
    r.headers["Cache-Control"] = "private, no-store"
    return r


@app.delete("/api/files/<fid>")
@need("president")
def remove_file(fid):
    def op(q):  # suppression « douce » : le fichier reste en base
        r = q("SELECT module, name FROM files WHERE id=? AND removed=0", fid)
        if r:
            q("UPDATE files SET removed=1, removed_by=? WHERE id=?", g.user["username"], fid)
            log(q, "file_remove", r[0]["module"], fid, {"nom": r[0]["name"]}, None)
    db.atomic(op, lock=True)
    return jsonify(ok=True)


@app.get("/api/backup/files")
@need("president")
def backup_files():
    """Sauvegarde des documents (ZIP), indépendante de celle des données."""
    rows = db.run("SELECT id, module, ref_id, name, mandat, uploaded_by, uploaded_at, data FROM files WHERE removed=0")
    tmp = tempfile.TemporaryFile()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        index = []
        for r in rows:
            z.writestr(f"{r['module']}/{r['id']}_{r['name']}", bytes(r.pop("data")))
            r["uploaded_at"] = str(r["uploaded_at"])
            index.append(r)
        z.writestr("index.json", json.dumps(index, ensure_ascii=False, indent=1))
    tmp.seek(0)
    db.atomic(lambda q: log(q, "backup_files", "files", "", None, {"fichiers": len(rows)}), lock=True)
    return send_file(tmp, mimetype="application/zip", as_attachment=True,
                     download_name=f"documents-adepharm-{datetime.now():%Y-%m-%d}.zip")


# ------------------------------------------------------------------ journal d'audit (lecture seule, administrateur)
@app.get("/api/audit")
@need("president")
def audit_list():
    n = min(max(request.args.get("limit", 200, type=int), 1), 500)
    return jsonify(db.run("SELECT id, at, actor, action, module, record_id, old_json, new_json, ip FROM audit ORDER BY id DESC LIMIT ?", n))


@app.get("/api/audit/verify")
@need("president")
def audit_verify():
    return jsonify(db.verify_audit())


# ------------------------------------------------------------------ utilisateurs (administrateur)
@app.get("/api/users")
@need("president")
def list_users():
    return jsonify(users=db.run("SELECT username, role FROM users ORDER BY username"))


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

    def op(q):
        if q("SELECT 1 FROM users WHERE username=?", name):
            raise ApiError("Cet identifiant existe déjà.", 409)
        q("INSERT INTO users (username, password_hash, role) VALUES (?,?,?)", name, generate_password_hash(d["password"]), role)
        log(q, "user_create", "users", name, None, {"rôle": role})
    db.atomic(op, lock=True)
    return jsonify(ok=True), 201


@app.put("/api/users/<name>")
@need("president")
def edit_user(name):
    d = body()
    check_pw(d.get("password"))

    def op(q):
        if not q("SELECT 1 FROM users WHERE username=?", name):
            raise ApiError("Utilisateur introuvable", 404)
        q("UPDATE users SET password_hash=? WHERE username=?", generate_password_hash(d["password"]), name)
        log(q, "user_password_reset", "users", name)
    db.atomic(op, lock=True)
    return jsonify(ok=True)


@app.delete("/api/users/<name>")
@need("president")
def delete_user(name):
    if name == g.user["username"]:
        raise ApiError("Vous ne pouvez pas supprimer votre propre compte.")

    def op(q):
        r = q("SELECT role FROM users WHERE username=?", name)
        if r:
            q("DELETE FROM users WHERE username=?", name)
            log(q, "user_delete", "users", name, {"rôle": r[0]["role"]}, None)
    db.atomic(op, lock=True)
    return jsonify(ok=True)


# ------------------------------------------------------------------ pages publiques
@app.get("/api/public/projets")
def public_projets():
    """Projets publiés par l'administrateur : visibles sans connexion, champs non sensibles uniquement."""
    out = []
    for r in db.run("SELECT id, data FROM records WHERE collection='projets' ORDER BY seq"):
        d = db.unjs(r["data"])
        if d.get("publie") == "Oui" and d.get("statut") != "Annulée":
            out.append({"id": r["id"], **{k: d.get(k, "") for k in ("nom", "description", "lieu", "echeance", "statut", "image")}})
    out.sort(key=lambda p: p["echeance"] or "9999")
    resp = jsonify(out)
    resp.headers["Cache-Control"] = "public, max-age=60"
    return resp


@app.get("/projets")
def public_page():
    return send_from_directory("static", "public.html")


@app.get("/health")
def health():
    # Endpoint de disponibilité pour Render : aucune information interne n'est exposée.
    db.run("SELECT 1")
    return jsonify(status="ok", database="reachable"), 200


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/sw.js")
def service_worker():
    r = send_from_directory("static", "sw.js", mimetype="application/javascript")
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/manifest.webmanifest")
def manifest():
    return send_from_directory("static", "manifest.webmanifest", mimetype="application/manifest+json")


# ------------------------------------------------------------------ démarrage
ADMIN_NAME = os.environ.get("ADMIN_USERNAME", "admin").strip().lower()
ADMIN_PW = os.environ.get("ADMIN_PASSWORD") or ("LocalDevOnly-ChangeMe-2026" if LOCAL else None)


def bootstrap(q):  # premier compte administrateur (uniquement si aucun utilisateur n'existe)
    if not q("SELECT 1 FROM users LIMIT 1"):
        if PRODUCTION and not ADMIN_PW:
            raise RuntimeError("Base vide : définissez ADMIN_PASSWORD pour créer le premier administrateur.")
        if not USER_RE.match(ADMIN_NAME):
            raise RuntimeError("ADMIN_USERNAME invalide.")
        check_pw(ADMIN_PW)
        q("INSERT INTO users (username, password_hash, role) VALUES (?,?,'president')", ADMIN_NAME, generate_password_hash(ADMIN_PW))
        db.audit(q, "système", "bootstrap_admin", "users", ADMIN_NAME)


db.migrate()
db.atomic(bootstrap, lock=True)

if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", "8000")))

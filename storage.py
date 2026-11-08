"""Fichiers : contrôle du contenu + stockage (base de données par défaut, objet S3/R2 si configuré)."""
import os
from urllib.parse import quote

EXT = {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "txt", "odt", "ods", "odp",
       "png", "jpg", "jpeg", "webp", "zip"}
MAX_UP = int(os.environ.get("MAX_UPLOAD_MB", "8")) * 1024 * 1024
ZIPS = {"docx", "xlsx", "pptx", "odt", "ods", "odp", "zip"}


def check_file(name, data):
    """Retourne un message d'erreur, ou None si le fichier est accepté."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in EXT:
        return "Type non autorisé (PDF, Word, Excel, PowerPoint, images, CSV, TXT, ZIP)."
    if not data:
        return "Fichier vide."
    if len(data) > MAX_UP:
        return f"Fichier trop volumineux (max {MAX_UP // 1048576} Mo)."
    h = data[:12]
    ok = ((ext == "pdf" and h.startswith(b"%PDF-"))
          or (ext in ZIPS and h.startswith(b"PK\x03\x04"))
          or (ext in ("doc", "xls", "ppt") and h.startswith(b"\xd0\xcf\x11\xe0"))
          or (ext == "png" and h.startswith(b"\x89PNG"))
          or (ext in ("jpg", "jpeg") and h.startswith(b"\xff\xd8\xff"))
          or (ext == "webp" and h[:4] == b"RIFF" and h[8:12] == b"WEBP")
          or (ext in ("csv", "txt") and b"\x00" not in data[:4096]))
    return None if ok else "Le contenu du fichier ne correspond pas à son extension."


_s3 = None


def _client():
    global _s3
    if _s3 is None:
        import boto3
        from botocore.config import Config
        _s3 = boto3.client(
            "s3", endpoint_url=os.environ.get("S3_ENDPOINT") or None,
            region_name=os.environ.get("S3_REGION", "auto"),
            aws_access_key_id=os.environ["S3_ACCESS_KEY"], aws_secret_access_key=os.environ["S3_SECRET_KEY"],
            config=Config(signature_version="s3v4", retries={"max_attempts": 3}))
    return _s3


def use_s3():
    return bool(os.environ.get("S3_BUCKET"))


def save(fid, mime, data):
    """Enregistre le contenu. Retourne (storage, storage_key, octets_pour_la_base)."""
    if use_s3():
        key = f"files/{fid}"  # nom aléatoire : jamais le nom donné par l'utilisateur
        _client().put_object(Bucket=os.environ["S3_BUCKET"], Key=key, Body=data, ContentType=mime)
        return "s3", key, None
    return "db", None, data


def read(f):
    if f["storage"] == "s3":
        return _client().get_object(Bucket=os.environ["S3_BUCKET"], Key=f["storage_key"])["Body"].read()
    return bytes(f["data"])


def s3_url(f, inline, ttl):
    """Lien de téléchargement temporaire signé (le bucket reste privé)."""
    disposition = ("inline" if inline else "attachment") + "; filename*=UTF-8''" + quote(f["name"])
    return _client().generate_presigned_url(
        "get_object", ExpiresIn=ttl,
        Params={"Bucket": os.environ["S3_BUCKET"], "Key": f["storage_key"],
                "ResponseContentDisposition": disposition, "ResponseContentType": f["mime"] or "application/octet-stream"})

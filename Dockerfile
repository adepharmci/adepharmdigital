# --- Étape 1 : construction de l'interface (React + Tailwind) ---
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
# npm ci : versions exactement identiques à celles qui ont été testées
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- Étape 2 : serveur Flask ---
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py README.md ./
COPY adepharm/ ./adepharm/
COPY --from=web /web/dist ./static
# Le code appartient à root : le serveur, même compromis, ne peut pas se modifier lui-même
RUN useradd -m app
USER app
EXPOSE 8000
# Vérifie que le serveur répond, sans interroger la base (elle peut ainsi se mettre en veille)
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/manifest.webmanifest', timeout=4)"]
# Journal d'accès sans les paramètres d'adresse (ils peuvent contenir un nom recherché)
CMD ["gunicorn", "-w", "2", "-k", "gthread", "--threads", "4", "-b", "0.0.0.0:8000", "--worker-tmp-dir", "/dev/shm", "--timeout", "60", "--max-requests", "2000", "--max-requests-jitter", "200", "--access-logfile", "-", "--access-logformat", "%(t)s %(h)s %(m)s %(U)s %(s)s %(b)s %(M)sms", "app:app"]

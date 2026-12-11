# --- Étape 1 : construction de l'interface (React + Tailwind) ---
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
# Avec un package-lock.json (recommandé), les versions installées sont exactement celles que vous avez testées
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
COPY frontend/ ./
RUN npm run build

# --- Étape 2 : serveur Flask ---
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py reports.py README.md ./
COPY --from=web /web/dist ./static
RUN useradd -m app && chown -R app /app
USER app
EXPOSE 8000
CMD ["gunicorn", "-w", "2", "-k", "gthread", "--threads", "4", "-b", "0.0.0.0:8000", "app:app"]

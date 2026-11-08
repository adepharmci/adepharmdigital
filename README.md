# ADEPHARM — Gestion associative

## Architecture
- `app.py` : API Flask, authentification, autorisations, validation et sécurité.
- `db.py` : PostgreSQL en production, SQLite uniquement pour le développement/tests, migrations et journal d’audit.
- `static/` : interface web et page publique des projets.
- `tests/` : tests automatisés de sécurité et d’intégrité.

## Déploiement Render + Neon
1. Créer une base PostgreSQL Neon et utiliser son URL de connexion avec TLS.
2. Créer un Web Service Render depuis le dépôt Git.
3. Build command : `pip install -r requirements.txt`.
4. Start command : `gunicorn -w 2 -k gthread --threads 4 -b 0.0.0.0:$PORT app:app`.
5. Définir `APP_ENV=production` et les variables `DATABASE_URL`, `SECRET_KEY`, `ADMIN_USERNAME` et `ADMIN_PASSWORD` dans Render.
6. `SECRET_KEY` doit être aléatoire et comporter au moins 32 caractères. Le premier `ADMIN_PASSWORD` doit comporter au moins 12 caractères.
7. Après la création du premier compte, conserver `ADMIN_PASSWORD` dans un gestionnaire de secrets ; sa modification ne réinitialise pas le compte existant.
8. Vérifier `/health`, puis se connecter, changer le mot de passe initial et créer les autres comptes avec le principe du moindre privilège.

Ne jamais committer un fichier `.env`, une URL de base de données ou un secret.

## Tests
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
node --check static/app.js
```

## Sauvegardes
- Exporter régulièrement les données depuis l’onglet « Sauvegarde et accès ».
- Exporter séparément les documents (ZIP).
- Conserver les deux exports dans un espace privé chiffré, distinct de Render et Neon.
- Effectuer périodiquement un test de restauration sur une base de préproduction.

## Limites à valider avant ouverture officielle
Les tests locaux ne remplacent pas un test de charge sur Render/Neon, un exercice réel de restauration, ni une revue de sécurité indépendante. Le stockage des pièces jointes est encore assuré par PostgreSQL ; pour une volumétrie documentaire importante, prévoir un stockage objet privé compatible S3.

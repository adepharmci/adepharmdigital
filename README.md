# ADEPHARM — gestion associative

- `app.py` : serveur (Flask) + base PostgreSQL (Neon). Variables : voir `.env.example`.
- `frontend/` : l'interface (React + Tailwind CSS + Lucide + Recharts + Framer Motion), thème clair / sombre.
  - `frontend/public/public.html` : page publique `/projets`.
- `Dockerfile` : construit l'interface (Node) puis lance le serveur Flask. Le résultat de la construction est servi depuis `static/`.
- Mise en ligne : pousser les fichiers sur GitHub, Render (en mode **Docker**) reconstruit et redéploie automatiquement.

## Développer en local
```bash
# Terminal 1 — serveur (SQLite local, compte admin / admin1234)
pip install -r requirements.txt && ADEPHARM_LOCAL=1 python app.py
# Terminal 2 — interface avec rechargement automatique
cd frontend && npm install && npm run dev      # http://localhost:5173/static/
```
Sans Docker : `cd frontend && npm install && npm run build`, puis copier le contenu de `frontend/dist` dans un dossier `static/` à côté de `app.py`.

## Sécurité (à connaître)
- En ligne, `DATABASE_URL`, `SECRET_KEY` et `ADMIN_PASSWORD` sont obligatoires ; sans `DATABASE_URL` le serveur refuse de démarrer (le mode test exige `ADEPHARM_LOCAL=1`).
- Après 5 mots de passe faux (même adresse, même compte) ou 30 (même adresse, tous comptes), la connexion est bloquée 15 minutes.
- Mots de passe : 8 caractères minimum, lettres et chiffres. Les sessions sont révoquées à la déconnexion, au changement ou à la réinitialisation du mot de passe.
- Une restauration conserve une copie de sécurité et peut être annulée depuis la page Sauvegarde.
- Pour figer les versions de l'interface : lancez une fois `cd frontend && npm install` et ajoutez le fichier `frontend/package-lock.json` à GitHub.

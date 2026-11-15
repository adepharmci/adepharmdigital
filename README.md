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

## Gouvernance : président, trésorier et validations
- **Rôles** : le *trésorier* tient la trésorerie (module Finances) ; le *président* la consulte et valide les demandes du trésorier, sans la modifier. Tant qu'aucun compte trésorier n'existe, le président garde la saisie (transition).
- **Mandat** (Mandat & gouvernance) : le président et le trésorier sont installés ensemble (même référence, mêmes dates de début et de fin). Le renouvellement clôture le mandat et installe le nouveau bureau en une seule opération ; l'historique est conservé.
- **Validations** : une dépense au-delà du seuil, la modification ou l'annulation d'une opération déjà validée, ou une opération exceptionnelle est bloquée tant que le président n'a pas décidé. Le trésorier prépare la demande, joint les justificatifs et la soumet ; le président l'accepte ou la refuse (motif obligatoire). La décision exécute l'opération et notifie le trésorier.
- **Notifications** : enregistrées en base, retrouvées à la prochaine connexion, actualisées toutes les 10 secondes (cloche et menu).
- **Délégation** : le président peut déléguer la validation pour une durée limitée ; chaque décision déléguée est tracée.
- Le seuil et les règles se règlent dans Mandat & gouvernance, sans toucher au code. Les nouvelles tables (mandats, demandes, notifications, délégations) se créent seules au démarrage.

## Coffre des accès (YouTube, TikTok, WhatsApp, Facebook, Gmail…)
- Page **Accès des chaînes** (Administration), réservée au président. Mots de passe et notes secrètes chiffrés en AES-256-GCM dans la base ; jamais renvoyés dans les listes, ni dans les sauvegardes, ni dans l'audit.
- Pour afficher un mot de passe, le président retape son mot de passe de connexion ; l'affichage se masque après 30 secondes ; chaque consultation est journalisée.
- **Clé de chiffrement** : définissez `VAULT_KEY` (longue phrase aléatoire, différente de `SECRET_KEY`) sur Render. Sans elle, la clé est dérivée de `SECRET_KEY`. **Ne changez jamais cette clé** : les accès enregistrés deviendraient illisibles. Conservez-la dans un endroit sûr.

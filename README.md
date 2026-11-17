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

## Reçus de paiement, adhésions et cotisations
- Menu **Reçus de paiement** (trésorerie ; le président consulte). Éditeur avec aperçu en direct : adhésion d'un nouveau membre, cotisation annuelle, autre paiement. Reçus numérotés sans trou (REC-AAAA-0001…), montant en lettres, impression A5 / « Enregistrer au format PDF » depuis la fenêtre d'impression.
- **Seule la trésorerie** ajoute un membre (frais d'adhésion, 1 500 FCFA par défaut) et enregistre les cotisations annuelles (5 000 FCFA par défaut, paiement partiel possible, jamais au-delà du reste dû). Chaque reçu crée la recette correspondante dans les finances (verrouillée : on corrige en annulant le reçu).
- Un reçu n'est jamais modifié ni supprimé : il s'annule avec un motif (mention « ANNULÉ », numéro conservé, recette retirée, président informé).
- Les tarifs et la ligne de contact imprimée sur les reçus se règlent dans **Mandat & gouvernance**.
- Les autres rôles gardent la modification de l'identité des membres (nom, téléphone…) mais pas des champs de cotisation. La restauration d'une sauvegarde ne touche ni aux finances ni aux membres.

## Partenaires : photos, sollicitations, contributions liées aux finances
- **Photo / logo** de chaque partenaire (PNG, JPG, WebP, 2 Mo) : importée à la création, remplaçable ou supprimable ; elle sert de fond à sa carte et à sa fiche, avec une couleur d'identité tirée de l'image.
- **Sollicitations** : date, motif, montant demandé, réponse (en attente, acceptée, refusée, engagement confirmé), montant promis. « Partiellement payée » et « Entièrement payée » suivent automatiquement les encaissements. Historique complet (envoi, réponses, promesses, paiements, annulations).
- **Contributions** (trésorerie) : chaque montant réellement reçu, en une ou plusieurs tranches, crée automatiquement une recette dans les finances (catégorie « Contributions partenaires ») avec les références du partenaire et de la sollicitation. Les promesses ne sont jamais comptées en recettes.
- Une contribution n'est jamais effacée : elle s'**annule** ou se **corrige** avec un motif (conservée dans l'historique, recette ajustée, président informé). Les recettes liées sont verrouillées dans Finances. Un partenaire ayant des contributions ne peut pas être supprimé.
- L'ancien registre « transactions » des partenaires est en consultation seule (évite la double comptabilisation).

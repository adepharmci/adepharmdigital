# ADEPHARM — gestion associative

Logiciel de gestion de l'association : membres, trésorerie, reçus, cotisations, partenaires, projets, activités, commissions, courriers, réunions, documents, validations et rapports. Version 3.0.

| Je veux… | Document |
|---|---|
| savoir ce que fait chaque module | [docs/GUIDE.md](docs/GUIDE.md) |
| mettre en ligne ou mettre à jour | [docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md) |
| comprendre la sécurité et les corrections | [docs/SECURITE.md](docs/SECURITE.md) |
| réparer après un incident, débloquer le président | [docs/RESTAURATION.md](docs/RESTAURATION.md) |
| savoir quelles clés conserver | [docs/CLES_A_CONSERVER.md](docs/CLES_A_CONSERVER.md) |
| surveiller le site | [docs/SURVEILLANCE.md](docs/SURVEILLANCE.md) |
| modifier le code | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/TESTS.md](docs/TESTS.md) |
| l'application Windows | [desktop/LISEZMOI-BUREAU.md](desktop/LISEZMOI-BUREAU.md) |

## Essayer sur son ordinateur (Windows)
Double-cliquer sur **`Lancer ADEPHARM (essai).bat`** (Python 3.12 ou plus récent est nécessaire). Le navigateur s'ouvre sur `http://localhost:8000`.
- Première connexion : `admin` / `admin1234` ; l'application demande aussitôt un nouveau mot de passe.
- Les données restent dans `adepharm-local.db`, sur cet ordinateur. Rien ne touche le site en ligne.

## Développer
```bash
# Terminal 1 : serveur (SQLite)
pip install -r requirements.txt
ADEPHARM_LOCAL=1 python app.py
# Terminal 2 : interface avec rechargement automatique
cd frontend && npm ci && npm run dev      # http://localhost:5173/static/
```

## Structure
```
app.py            point d'entrée
adepharm/         serveur (configuration, base, règles métier, API, rapports)
frontend/         interface React
desktop/          application Windows
tests/            tests automatiques
docs/             documentation
.github/          tests, sauvegarde nocturne, surveillance
```

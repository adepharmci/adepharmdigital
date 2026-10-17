# ADEPHARM — gestion en ligne (Python + PostgreSQL)

## 0. Tester sur UN ordinateur (sans base externe)
1. Installer Python 3 : https://www.python.org/downloads/ (Windows : cocher « Add Python to PATH »).
2. Décompresser le zip, puis :
   - **Windows** : double-clic sur `lancer-windows.bat`
   - **Mac / Linux** : `./lancer-mac-linux.sh`
3. Le navigateur s'ouvre sur http://127.0.0.1:8000
   Identifiant `admin` — mot de passe `admin1234` (changez-le ensuite).
Les données de test sont dans `adepharm-local.db` (supprimez ce fichier pour repartir de zéro).
Ce mode est réservé au test : pour plusieurs ordinateurs, passez à la base externe ci-dessous.

## 1. Créer la base (une seule fois)
1. Compte gratuit sur https://neon.tech → nouveau projet (région Europe).
2. Copier la « connection string » → c'est `DATABASE_URL`.
Les tables se créent toutes seules au premier démarrage.

## 2. Configurer
```
cp .env.example .env     # puis remplir les 4 valeurs
```
Le fichier `.env` doit être **identique** sur chaque ordinateur.

## 3. Lancer (sur chaque ordinateur)
Avec Docker :
```
docker compose up -d --build
```
Sans Docker :
```
pip install -r requirements.txt
export $(grep -v '^#' .env | xargs)
gunicorn -w 2 -b 0.0.0.0:8000 app:app
```
Ouvrir http://localhost (Docker) ou http://localhost:8000.
Se connecter avec ADMIN_USERNAME / ADMIN_PASSWORD, puis créer les autres comptes
dans l'onglet **Utilisateurs** (Administrateur, Contributeur, Lecteur).
Ensuite, vous pouvez retirer ADMIN_PASSWORD du `.env`.

## 4. Plusieurs ordinateurs derrière une seule adresse
Placez Caddy, Nginx ou Cloudflare devant les instances (répartition de charge + HTTPS),
puis mettez `COOKIE_SECURE=1`.

## Test rapide
`GET /health` renvoie `ok` si le serveur joint la base.

## Onglets réservés à l'administrateur
Par défaut seul l'onglet **Finances** est caché aux autres rôles (et protégé côté serveur).
Pour en cacher d'autres : variable `ADMIN_ONLY=finances,partenaires`.

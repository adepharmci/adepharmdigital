# Surveillance du site et mise en veille de Render

Sur l'offre gratuite, Render **endort** le site après 15 minutes sans visite : le premier chargement suivant peut durer une minute.
Deux solutions, qui peuvent se combiner.

## 1. Surveillance gratuite toutes les 5 minutes (recommandé)
Un service de surveillance appelle votre site à intervalle régulier : cela le garde éveillé **et** vous prévient par e-mail s'il tombe.

1. Créez un compte gratuit sur **uptimerobot.com** (vérifiez sur leur site les conditions du plan gratuit).
2. **Add New Monitor** :
   - Monitor Type : `HTTP(s) - Keyword`
   - Friendly Name : `ADEPHARM`
   - URL : `https://VOTRE-SITE.onrender.com/health`
   - Keyword : `ok` (type « Alert when keyword does not exist »)
   - Monitoring Interval : 5 minutes
   - Alert Contacts : cochez votre e-mail (et celui d'un second membre du bureau).
3. Enregistrez. La page `/health` interroge aussi la base : une panne de Neon est donc détectée.

## 2. Offre payante de Render
L'offre « Starter » de Render supprime la mise en veille. C'est la solution la plus propre si le logiciel devient l'outil quotidien du bureau.

## Contrôle quotidien GitHub (déjà en place)
Le fichier `.github/workflows/surveillance.yml` vérifie chaque matin que le site répond et vous envoie un e-mail GitHub en cas d'échec. Si votre site n'est pas sur `adepharmdigital.onrender.com`, ajoutez une variable de dépôt `SITE_URL` (Settings > Secrets and variables > Actions > Variables).
Remarque : GitHub arrête les tâches planifiées d'un dépôt public sans activité pendant 60 jours ; relancez-la à la main si besoin.

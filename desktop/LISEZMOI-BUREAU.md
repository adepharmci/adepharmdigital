# ADEPHARM pour Windows (Electron)

L'application affiche le site en ligne (adresse dans `app-config.json`). Les données restent sur Neon, derrière le serveur : mêmes comptes, mêmes rôles, rien de secret sur le PC.

## Construire l'installateur (PC Windows avec Node.js 20+)
    cd desktop
    build-windows.bat
Résultat : `desktop\release\ADEPHARM-Setup-1.1.0.exe`.

## Tester sans installateur
    cd desktop && npm install && npm start

## Changer l'adresse du serveur
- Avant la construction : modifier `app-config.json`.
- Sans reconstruire : créer `%APPDATA%\ADEPHARM\config.json` contenant `{ "url": "https://nouvelle-adresse" }`.

## Mises à jour automatiques de l'application
L'application vérifie toute seule les nouvelles versions (8 secondes après le démarrage, puis toutes les 4 heures) et propose de redémarrer pour les installer. Menu **Aide → Rechercher une mise à jour…** pour forcer la vérification.

### Mise en place (une seule fois)
1. Sur GitHub, créez un dépôt **public** nommé `adepharm-desktop` (vide : il ne sert qu'à publier les installateurs, votre code reste ailleurs).
2. Dans `package.json`, section `build.publish`, remplacez `VOTRE-COMPTE-GITHUB` par votre nom d'utilisateur GitHub.
3. Construisez et installez cette version (1.2.0) sur chaque PC : cette première installation reste manuelle.

### Publier une nouvelle version
1. Dans `package.json`, augmentez `version` (par exemple 1.3.0).
2. Lancez `.\build-windows.bat`.
3. Sur GitHub : **Releases → Draft a new release**, tag `v1.3.0`, puis ajoutez les 3 fichiers de `desktop\release\` : `ADEPHARM-Setup-1.3.0.exe`, `ADEPHARM-Setup-1.3.0.exe.blockmap` et `latest.yml`.
4. Cliquez sur **Publish release** (pas « pre-release »).
Les PC installés récupèrent la version au prochain contrôle.

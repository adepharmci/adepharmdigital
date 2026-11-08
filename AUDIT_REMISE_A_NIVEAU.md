# ADEPHARM — rapport de remise à niveau

## Modifications intégrées

1. **Verrouillage de l'environnement de production** : si `APP_ENV=production` ou si l'application tourne sur Render (`RENDER=true`), le démarrage échoue sans `DATABASE_URL`. Cela empêche le basculement silencieux vers SQLite sur une instance de production.
2. **Secrets de production** : `SECRET_KEY` est obligatoire et doit contenir au moins 32 caractères en production.
3. **Premier administrateur** : une base vide en production exige `ADMIN_PASSWORD` et un `ADMIN_USERNAME` valide. Aucun mot de passe administrateur de démonstration n'est créé en production.
4. **Politique de mot de passe** : les nouveaux mots de passe et réinitialisations exigent désormais 12 caractères minimum. Les libellés de l'interface ont été alignés.
5. **Connexion PostgreSQL** : les connexions de production exigent TLS (`sslmode=require`).
6. **Restauration** : limite de 10 000 enregistrements, validation des identifiants et détection des doublons, vérification des références de transactions vers les partenaires avant toute suppression/remplacement. Une sauvegarde incohérente est rejetée avant modification de la base.
7. **Disponibilité** : `/health` renvoie un statut JSON minimal après vérification de la base.
8. **Documentation** : variables Render/Neon, démarrage, tests et procédure de sauvegarde clarifiés.
9. **Tests** : ajout d'un scénario de politique de mot de passe et d'un scénario de restauration incohérente.

## Vérifications réalisées dans cet environnement

- `python -m py_compile app.py db.py tests/test_security.py` : réussi.
- `node --check static/app.js` : réussi.
- Migrations SQLite : 4 migrations exécutées avec succès.
- Transaction atomique et vérification de la chaîne d'audit : réussies.
- Immutabilité SQL du journal d'audit : vérifiée.

## Vérifications non exécutées

La suite Flask complète (`python -m unittest discover -s tests -v`) n'a pas pu être exécutée ici, car Flask n'est pas installé dans l'environnement et l'accès réseau nécessaire à son installation était indisponible. Elle doit être exécutée après installation de `requirements.txt`.

Aucun accès au compte Render/Neon ni à la base réelle n'a été fourni : le déploiement, les migrations en production, les performances, les sauvegardes réelles et les tests de charge ne sont donc pas certifiés par ce paquet.

## Points restant à traiter avant ouverture officielle

- Exécuter la suite complète des tests sur un environnement disposant des dépendances.
- Tester les parcours fonctionnels avec chaque rôle et sur mobile.
- Effectuer un test de charge de 20 puis 50 utilisateurs simultanés.
- Tester une restauration complète des données **et** du ZIP des documents sur une base de préproduction.
- Pour une volumétrie documentaire élevée, migrer les pièces jointes de PostgreSQL vers un stockage objet privé compatible S3/R2. Le stockage actuel en base est conservé pour ne pas casser les fonctionnalités existantes.
- Faire vérifier les procédures financières et les règles de validation par les responsables ADEPHARM avant d'en faire la comptabilité officielle.

**Conclusion :** cette archive est une version renforcée pour préproduction. Elle n'est pas déclarée « prête à l'emploi officiel » tant que les tests d'intégration, de charge, de restauration et la recette métier n'ont pas été réalisés sur l'infrastructure réelle.

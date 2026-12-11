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

## Sauvegardes automatiques (toute la base, chaque nuit)
Le bouton « Télécharger la sauvegarde » ne contient que les modules de gestion (membres, finances, activités, partenaires, projets, courriers, réunions, ressources). Il **ne contient pas** les reçus, contributions, sollicitations, mandats, validations, comptes, coffre ni documents. La vraie protection est la sauvegarde nocturne `.github/workflows/sauvegarde.yml` :
1. copie **toute** la base (`pg_dump`) ;
2. la **restaure dans une base jetable** pour prouver qu'elle est utilisable (si ça échoue, la tâche passe en rouge et GitHub vous écrit) ;
3. la **chiffre** (AES-256) avec votre phrase de passe ;
4. la garde **90 jours** (onglet Actions > lancement > « Artifacts »).

**Mise en route (une seule fois)**
- Le dépôt GitHub doit être **privé**.
- Dans GitHub : Settings > Secrets and variables > Actions > New repository secret :
  - `DATABASE_URL` : l'adresse Neon en connexion **directe** (sans « -pooler » dans le nom du serveur ; la connexion « pooled » peut faire échouer `pg_dump`). Idéalement, créez dans Neon un rôle en lecture seule dédié aux sauvegardes.
  - `BACKUP_PASSPHRASE` : une longue phrase de passe aléatoire. **Conservez-la ailleurs que sur GitHub** (gestionnaire de mots de passe, papier au coffre) : sans elle, les copies sont illisibles.
- Onglet **Actions** > « Sauvegarde nocturne » > **Run workflow** pour un premier essai, puis ouvrez le lancement : le résumé affiche le nombre de lignes par table.
- Conservez aussi la `VAULT_KEY` (voir plus haut) : sans elle, le coffre restauré reste illisible.

**À faire régulièrement** : télécharger une copie par mois et la ranger hors de GitHub (clé USB, Drive du bureau), car GitHub ne garde les copies que 90 jours. La marche à suivre pour restaurer est dans `RESTAURATION.md`.

## Double authentification (2FA)
- **Pour qui** : tous les comptes peuvent l'activer (page *Sauvegarde et accès*, carte « Double authentification »). Elle est conseillée au président et au trésorier, et peut leur être **rendue obligatoire** (voir ci-dessous).
- **Comment** : une application d'authentification sur le téléphone (Google Authenticator, Microsoft Authenticator, Aegis, FreeOTP…) donne un code à 6 chiffres qui change toutes les 30 secondes. À la connexion : identifiant + mot de passe, puis le code. Les codes ne se réutilisent pas.
- **Codes de secours** : 8 codes à usage unique, affichés **une seule fois** à l'activation. À noter sur papier ou dans un gestionnaire de mots de passe. On peut en régénérer depuis la même carte.
- **Sécurité** : le secret est chiffré en base (même clé que le coffre : `VAULT_KEY`, ne jamais la changer) ; les mauvais codes comptent dans la limite de 5 essais / 15 minutes ; l'activation, la désactivation et les codes de secours utilisés sont inscrits au journal d'audit.
- **Rendre obligatoire** : variable `REQUIRE_2FA=1` sur Render. Le président et le trésorier qui ne l'ont pas encore activée voient alors un écran d'activation et n'accèdent à rien d'autre. **Ordre conseillé** : 1) déployer, 2) activer la 2FA sur votre compte et vérifier que la reconnexion fonctionne, 3) seulement ensuite passer `REQUIRE_2FA=1`.
- **Téléphone perdu (autre compte)** : le président va dans *Utilisateurs* et clique sur l'icône « bouclier barré » du compte concerné (il confirme avec son mot de passe). La personne reconfigurera la 2FA à sa prochaine connexion.
- **Téléphone et codes de secours perdus (compte du président)** : voir `RESTAURATION.md`, section « Président bloqué ».
- Tests automatiques : `python -m unittest discover -s tests -v` (mode local, aucune base en ligne touchée).

## Alertes sur le téléphone (notifications push)
Une demande de validation, une délégation, un mandat ou une alerte de seuil s'affichent **sur le téléphone, même application fermée**. Le président n'a plus besoin d'ouvrir l'application pour découvrir qu'une demande l'attend.
- **Activer** : chaque personne ouvre ADEPHARM sur son téléphone > *Sauvegarde et accès* > carte « Alertes sur ce téléphone » > **Activer sur cet appareil**, accepte la demande d'autorisation, puis touche **Envoyer un essai**. À faire sur chaque appareil (5 maximum par compte).
- **iPhone / iPad** : il faut d'abord « Partager > Sur l'écran d'accueil » et ouvrir ADEPHARM depuis cette icône (iOS 16.4 ou plus récent). Sur Android, Chrome suffit.
- **Confidentialité** : seul le **titre** est envoyé (ex. « Délégation de validation »), jamais un montant ni un motif, car un écran verrouillé se lit par-dessus l'épaule. Le message est chiffré pour l'appareil destinataire. Le détail se lit dans l'application, après connexion.
- **Fiabilité** : l'alerte part seulement si l'opération a réussi, après la réponse à l'utilisateur (elle ne ralentit rien). Un téléphone désinscrit est oublié automatiquement. Les notifications de la cloche dans l'application restent identiques.
- **Réglages (Render, facultatifs)** : `VAPID_SUBJECT=mailto:votre-adresse@exemple.org` (adresse de contact transmise aux services de notification, **à renseigner** : un service peut refuser une adresse factice) ; `PUSH_ENABLED=0` pour tout désactiver.
- **Clés** : créées automatiquement au premier usage et conservées chiffrées en base (donc incluses dans les sauvegardes). Si elles devaient être perdues (`VAULT_KEY` changée), chaque personne réactive simplement les alertes sur son appareil.
- **Limite connue** : toucher l'alerte ouvre l'application sur l'écran d'accueil, pas directement sur la demande (cela demandera des adresses par page, amélioration n°10).

## Cotisations par exercice, impayés et relances
Nouvelle page **Cotisations** (président et trésorier) : pour chaque exercice, qui est **à jour**, **partiel** ou **impayé**, avec le taux d'encaissement, la liste filtrable, l'historique année par année de chaque membre et un export Excel (CSV).
- **Aucune nouvelle table** : tout est calculé à partir des fiches et des reçus déjà enregistrés. Rien à migrer.
- **Exercice en cours** : la fiche du membre fait foi (elle contient aussi les paiements saisis à la main, avant l'usage des reçus). **Exercice passé** : somme des reçus valides ; le tarif de l'époque est relu sur les reçus, même annulés.
- **Relancer** : le message est prérempli (modifiable) et part depuis **votre** WhatsApp. Si le numéro du membre est écrit avec l'indicatif du pays (`+225…` ou `00225…`), WhatsApp s'ouvre sur sa conversation ; sinon il vous laisse choisir le contact (l'indicatif n'est pas deviné). **Conseil** : saisissez les téléphones avec l'indicatif. Après envoi, touchez **Noter le rappel** : le compteur et la date s'affichent ensuite sur la fiche, et l'action est inscrite au journal d'audit.
- **Encaisser** ouvre le formulaire de reçu avec le membre et l'exercice déjà choisis.
- **Anciens membres** et membres arrivés après l'exercice regardé ne sont pas comptés comme impayés (sauf s'ils ont payé cet exercice).
- **Correction incluse** : payer une année passée ne peut plus dépasser le reste dû de cette année-là (avant, le contrôle ne regardait que la fiche, qui ne porte qu'un seul exercice). Le bouton « Renouveler » de la fiche membre présélectionne désormais bien le membre.
- **Exports Excel** : les cellules qui commenceraient par `=`, `+`, `-` ou `@` sont neutralisées (protection contre les formules piégées), sauf les numéros de téléphone.

## Page Reçus : plus de limite de 500
Avant, la page ne recevait que les **500 derniers reçus** et calculait ses totaux (« Encaissé en 2026 », adhésions, cotisations) dans le navigateur à partir de cette liste : au-delà, les totaux étaient **sous-évalués sans avertissement**.
- Le serveur calcule maintenant les totaux de l'année et le nombre de reçus par nature sur **tous** les reçus.
- Recherche (n° de reçu, nom, objet), nature, statut et dates sont appliqués **par le serveur** ; la liste se charge par pages de 50 avec un bouton « Afficher … de plus » et le compteur « N reçus affichés sur TOTAL ».
- La recherche traite `%` et `_` comme du texte ; elle ne tient pas compte des majuscules.
- Deux index sont créés automatiquement au démarrage (`rcp_issued_idx`, `rcp_paydate_idx`) pour garder l'affichage rapide quand les reçus s'accumulent. Les données ne sont pas modifiées.
- Limite connue : la recherche ignore les majuscules accentuées en mode local (SQLite) ; en ligne (PostgreSQL) elle les gère.

## Dépenses par projet et référence de transaction
- **Projet** : chaque écriture de trésorerie (recette ou dépense) peut être rattachée à un projet (champ « Projet » du formulaire de finances, de la demande de validation, et visible dans le détail présenté au président). Le rattachement suit la dépense jusqu'à l'approbation.
- **Suivi budgétaire** : la page *Projets* (président et trésorier uniquement) affiche pour chaque projet le **dépensé / budget** avec une barre (orange à partir de 80 %, rouge en cas de dépassement), trois cartes de synthèse (budget total, dépensé sur les projets, **dépenses hors projet**) et, en cliquant sur un projet, la liste de ses écritures. Seules les opérations **enregistrées** comptent : une dépense encore en attente de validation du président n'y figure pas.
- **Référence de transaction** : n° Mobile Money, de chèque ou de virement, saisissable sur une écriture, un reçu et une contribution de partenaire. Une même référence ne peut servir qu'**une seule fois** (sans tenir compte des majuscules ni des espaces) : cela signale un paiement saisi deux fois ; le message propose d'ajouter un suffixe (ex. `OM-123-2`) si l'opération est légitime. Exception voulue : une adhésion payée avec sa première cotisation en un seul versement crée deux écritures qui partagent la même référence. Le renvoi d'une même demande (double clic) reste sans effet, et la correction d'une contribution ne se bloque pas sur sa propre référence.
- **Sécurité** : un projet qui porte des écritures **ne peut plus être supprimé** (passez-le en « Terminée » ou « Annulée »). Le site public n'expose ni budget, ni dépenses, ni références (testé).
- **Données existantes** : aucune migration. Les anciennes écritures n'ont ni projet ni référence ; elles apparaissent dans « dépenses hors projet » jusqu'à ce que le trésorier les rattache (modification d'une écriture, ou demande de modification si elle a déjà été validée).
- **Limites** : le rattachement se fait à un projet, pas encore à une activité ; les reçus de cotisation et d'adhésion ne se rattachent pas à un projet (ce sont des recettes générales).

## Rapports PDF et Excel
Nouvelle page **Rapports** (président et trésorier). Chaque rapport se télécharge en **PDF** (à imprimer, présenter ou signer) ou en **Excel** (à retravailler) :
- **Rapport financier annuel** (assemblée générale) : solde au 1er janvier et au 31 décembre, résultat de l'exercice, recettes et dépenses par catégorie, évolution mensuelle, budget des projets (dépensé dans l'année et cumulé), cotisations, contributions des partenaires, espace de signature du trésorier et du président (noms repris du mandat en cours).
- **État de trésorerie** (mois, année ou dates au choix) : solde d'ouverture, journal des opérations avec solde cumulé, synthèses par catégorie, mode de paiement et projet.
- **Situation d'un partenaire** : sollicitations, promesses, sommes encaissées et liste des contributions.

À savoir :
- Le **logo** de l'association (celui défini dans les réglages) figure en tête des PDF.
- Seules les opérations **enregistrées** comptent : une dépense en attente de validation n'y figure pas. Les écritures **sans date valide** ou de type inconnu sont exclues et **signalées** en note du rapport (elles ne faussent donc pas les totaux sans qu'on le sache).
- Le bloc **Cotisations** n'apparaît que si l'exercice a des paiements enregistrés (sinon il afficherait des « impayés » trompeurs).
- Dans Excel, les nombres sont de vrais nombres (additionnables), les dates de vraies dates (triables) et les textes sont **toujours du texte** : un libellé commençant par `=`, `+`, `-` ou `@` ne s'exécute jamais comme une formule. Dans le PDF, le texte saisi est affiché tel quel (aucune balise interprétée) ; un texte de plus de 400 caractères y est coupé par « … » (Excel le garde en entier).
- **Chaque export est inscrit au journal d'audit** (qui, quoi, quelle période, quel format). Les fichiers ne sont pas conservés sur le serveur.
- **Déploiement** : ces rapports ajoutent deux dépendances (`openpyxl`, `reportlab`, déjà dans `requirements.txt`) et un fichier (`reports.py`, déjà copié par le `Dockerfile`). Un test vérifie ces deux points, car leur oubli ne se verrait qu'en production.
- Les heures affichées sont en **UTC** (heure du serveur).
- Limites : le rapport annuel suit l'**année civile** (pas d'exercice à cheval sur deux années) ; le logo est en en-tête des PDF seulement.

## Tests et intégration continue
**Lancer les tests chez soi** (aucune base en ligne n'est touchée : base SQLite temporaire) :
```bash
pip install -r requirements.txt pypdf
python -m unittest discover -s tests          # tous les tests (environ 2 minutes)
python -m unittest discover -s tests -p "test_cotisations.py" -v   # un seul fichier
python tests/coverage_report.py --min 87      # + couverture, et échec si elle baisse ou si une route n'a plus aucun test
```
**Contre PostgreSQL** (comme en production) : `TEST_DATABASE_URL=postgresql://utilisateur:mdp@localhost/adepharm_test python -m unittest discover -s tests`. La base est **vidée à chaque test** : son nom doit contenir « test », sinon les tests refusent de démarrer (protection contre l'effacement de la vraie base). Sans cette variable, les tests ne touchent jamais à une base réelle, même si `DATABASE_URL` est défini.

**Ce que les tests vérifient** (une douzaine de fichiers de tests, regroupés ainsi) :
| Fichier | Protège |
|---|---|
| `test_securite` | droits de **chaque route** (anonyme → 401, rôle trop faible → 403), aucune route qui plante quoi qu'on lui envoie, sessions (2 h / 12 h), mots de passe, blocage après 5 erreurs, en-têtes de sécurité |
| `test_gouvernance` | seuil de validation, écritures verrouillées, circuit de validation, délégations, réglages, renouvellement de bureau |
| `test_annulations` | annulation de reçus et de contributions, numérotation sans trou ni réutilisation, sollicitations |
| `test_donnees_coffre` | sauvegarde / restauration / annulation, coffre des accès (chiffrement, affichage protégé) |
| `test_modules_publication` | qui peut créer / modifier / supprimer dans chaque module, confidentialité des données par rôle, fiches de membres, **site public**, photos |
| `test_fichiers_logo_pages` | documents (type réel, taille, quota, nom, en-têtes), logo, pages statiques, aucun fichier source servi |
| `test_2fa`, `test_push`, `test_cotisations`, `test_recus`, `test_projets`, `test_rapports` | les fonctionnalités correspondantes |
| `test_hygiene` | modules Python copiés dans l'image Docker, variables d'environnement documentées, dépendances bornées, aucun secret dans le dépôt, importations de l'interface valides |

**Ce que fait GitHub à chaque envoi** (`.github/workflows/tests.yml`, trois tâches indépendantes) :
1. **Tests et couverture** : toute la suite sur SQLite ; échoue sous 87 % de couverture d'`app.py` ou si une route n'a plus de test.
2. **Tests contre PostgreSQL** : la même suite sur un vrai PostgreSQL 17, car c'est la base de production.
3. **Image Docker** : construit l'image (ce qui **compile l'interface**), démarre le conteneur, vérifie la santé, l'interface, les droits, puis télécharge un rapport PDF et un rapport Excel.

**À régler une fois (recommandé)** :
- GitHub > Settings > Branches : exiger que les trois contrôles soient verts avant de fusionner sur la branche principale.
- Render > votre service > Settings > Build & Deploy : choisir un déploiement automatique **après la réussite des contrôles** (« After CI Checks Pass », selon votre offre) pour qu'un envoi rouge ne soit jamais mis en ligne.
- Dependabot (`.github/dependabot.yml`) propose chaque semaine les mises à jour de dépendances : ne fusionnez que si tout est vert.

**Ce que les tests ne couvrent pas** : l'aspect visuel et le comportement dans un vrai navigateur (aucun test d'interface automatisé : seulement la compilation et la cohérence des importations), les notifications sur un vrai téléphone, et les différences de comportement d'un hébergeur à l'autre.

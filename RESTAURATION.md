# Restaurer ADEPHARM après un incident

À utiliser si la base Neon est perdue, corrompue, ou si des données ont été effacées.
Prévoir environ 30 minutes. Ne paniquez pas : ne supprimez rien avant d'avoir une copie lisible.

## Ce qu'il faut avoir
- Une copie `adepharm_AAAA-MM-JJ_HHMM.dump.gpg` (GitHub > Actions > un lancement réussi > Artifacts, ou votre copie mensuelle).
- La phrase de passe `BACKUP_PASSPHRASE`.
- La `VAULT_KEY` (sinon le coffre des accès restera illisible).
- Un ordinateur avec PostgreSQL 17 (outil `pg_restore`) et GnuPG (`gpg`).

## Étapes
1. **Déchiffrer** la copie :
   ```bash
   gpg --output adepharm.dump --decrypt adepharm_2026-11-27_0230.dump.gpg
   ```
   (GitHub fournit un fichier .zip : dézippez-le d'abord.)
2. **Créer une base neuve et vide** dans Neon (nouveau projet ou nouvelle base) et copier son adresse de connexion directe.
3. **Restaurer** dans cette base neuve :
   ```bash
   pg_restore --no-owner --no-acl --dbname "ADRESSE_DE_LA_NOUVELLE_BASE" adepharm.dump
   ```
4. **Contrôler** : se connecter à la nouvelle base (`psql`) et vérifier par exemple `SELECT count(*) FROM receipts;` et `SELECT count(*) FROM users;`.
5. **Brancher l'application** : sur Render, remplacer `DATABASE_URL` par l'adresse de la nouvelle base. Laisser `SECRET_KEY` et surtout `VAULT_KEY` **inchangées**. Render redéploie seul.
6. **Se connecter**, vérifier le dernier reçu, le solde de la trésorerie et le coffre, puis informer le bureau de la date de la copie utilisée : les opérations faites depuis cette date sont à ressaisir.

## À savoir
- Restaurer dans une base **neuve** (et non par-dessus l'ancienne) permet de revenir en arrière si la copie n'est pas la bonne.
- La restauration par la page « Sauvegarde » de l'application ne remplace pas celle-ci : elle ne concerne que les modules de gestion.

---

# Président bloqué (téléphone et codes de secours perdus)

Cette procédure demande l'accès au tableau de bord **Render** : c'est ce qui prouve que vous êtes bien l'administrateur technique. Gardez ce compte Render lui-même protégé (mot de passe fort + double authentification Render/GitHub).

1. Render > votre service > **Environment** > ajouter la variable `RESET_2FA_USER` = l'identifiant du président (ex. `pres`).
2. Enregistrer : Render redémarre l'application. Au démarrage, la 2FA de ce compte est effacée, ses sessions sont fermées et l'événement est inscrit au journal d'audit.
3. Se connecter avec le mot de passe seul. Si `REQUIRE_2FA=1`, l'écran d'activation s'affiche : reconfigurer la 2FA et **noter les nouveaux codes de secours**.
4. **Supprimer immédiatement la variable `RESET_2FA_USER`** sur Render. Tant qu'elle reste, la 2FA de ce compte est effacée à chaque redémarrage.

**Si le mot de passe du président est perdu** : les autres comptes se débloquent depuis la page *Utilisateurs* (code à usage unique), mais le président n'a personne au-dessus de lui. Même principe que ci-dessus, avec le compte Render comme preuve :
1. Render > votre service > **Environment** > ajouter `RESET_PASSWORD_USER` = l'identifiant du président et `RESET_PASSWORD_NEW` = un nouveau mot de passe (8 caractères minimum, lettres et chiffres, sans l'identifiant dedans).
2. Enregistrer : Render redémarre. Au démarrage, le mot de passe est remplacé, les sessions du compte sont fermées et l'événement est inscrit au journal d'audit.
3. Se connecter avec ce mot de passe, puis le changer immédiatement depuis *Sauvegarde et accès*.
4. **Supprimer immédiatement les deux variables.** Tant qu'elles restent, le mot de passe est remplacé à chaque redémarrage.

Si la 2FA est aussi perdue, faire d'abord la procédure `RESET_2FA_USER` ci-dessus.

*Dernier recours* (si Render ne peut pas être utilisé) : remplacer le hachage directement dans la base :
1. Sur un ordinateur avec Python et Werkzeug, générer le hachage du nouveau mot de passe (8 caractères minimum, lettres et chiffres, sans l'identifiant dedans) :
   ```bash
   python -c "from werkzeug.security import generate_password_hash as g; print(g('NouveauMotDePasse2026'))"
   ```
2. Neon > votre base > **SQL Editor**, puis exécuter (en remplaçant le hachage et l'identifiant) :
   ```sql
   UPDATE users SET password_hash = 'LE_HACHAGE_COPIE_A_L_ETAPE_1' WHERE username = 'pres';
   DELETE FROM sessions WHERE username = 'pres';
   ```
3. Se connecter avec le nouveau mot de passe, puis le changer immédiatement depuis *Sauvegarde et accès*. Si la 2FA est aussi perdue, faire d'abord la procédure `RESET_2FA_USER` ci-dessus.

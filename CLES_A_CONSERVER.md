# Clés et mots de passe à conserver (à lire une fois, puis à ranger)

Sans ces éléments, certaines données deviennent **définitivement illisibles**. Ils ne doivent jamais être dans GitHub, dans un message WhatsApp ou dans un e-mail.

| Élément | Où il se trouve | Si on le perd |
|---|---|---|
| `VAULT_KEY` | Render > Environment | **Le coffre des accès (YouTube, TikTok, WhatsApp…) devient illisible, sans remède.** Ne la changez jamais. |
| `BACKUP_PASSPHRASE` | GitHub > Settings > Secrets, et Render si utilisée | **Les sauvegardes nocturnes ne peuvent plus être ouvertes.** |
| `DATABASE_URL` | Render > Environment, et GitHub > Secrets | Récupérable depuis le tableau de bord Neon. |
| `SECRET_KEY` | Render > Environment | Tout le monde est déconnecté, les codes « mot de passe oublié » en cours sont annulés. Rien de perdu. |
| Mot de passe du président | Dans la tête du président | Procédure d'urgence dans `RESTAURATION.md`. |
| Comptes Render, Neon, GitHub | Vos propres comptes | Gardez un second membre du bureau comme propriétaire de secours. |

## Comment les ranger
1. **Deux copies** de `VAULT_KEY` et `BACKUP_PASSPHRASE` : un gestionnaire de mots de passe (Bitwarden, par exemple) et une feuille papier dans un endroit sûr.
2. **Deux personnes de confiance** savent où se trouvent ces copies : le président et un autre membre du bureau (trésorier ou secrétaire général).
3. Dès que la `VAULT_KEY` est définie, **ne la modifiez plus** : définissez-la avant d'enregistrer les premiers accès dans le coffre.

## À faire une fois par an
- Ouvrir une sauvegarde chiffrée et vérifier qu'elle se restaure (méthode dans `RESTAURATION.md`).
- Vérifier que les copies papier existent toujours et correspondent aux valeurs en ligne.
- Relire la liste des comptes dans « Utilisateurs » et supprimer ceux qui ne servent plus.

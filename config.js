// Structure des modules (identique au serveur app.py : FIELDS)
// type : t = texte, n = nombre, d = date, x = texte long, tableau = liste de choix
export const DEF = {
  membres: ['Membres', [['nom', 'Nom', 't'], ['prenoms', 'Prénoms', 't'], ['promotion', 'Promotion', 't'], ['telephone', 'Téléphone', 't'], ['fonction', 'Fonction', 't'], ['statut', 'Statut', ['Actif', 'Inactif', 'Suspendu', 'Ancien membre']], ['attendu', 'Cotisation attendue (FCFA)', 'n'], ['paye', 'Cotisation payée (FCFA)', 'n'], ['date_adhesion', 'Date d’adhésion', 'd'], ['exercice', 'Exercice de la cotisation', 't']]],
  finances: ['Finances', [['date', 'Date', 'd'], ['type', 'Type', ['Recette', 'Dépense']], ['categorie', 'Catégorie', 't'], ['montant', 'Montant (FCFA)', 'n'], ['libelle', 'Libellé', 't'], ['mode', 'Paiement', ['Espèces', 'Orange Money', 'MTN Money', 'Wave', 'Virement', 'Chèque']], ['reference', 'Référence (n° de transaction, chèque…)', 't'], ['projet', 'Projet', 'p']]],
  activites: ['Activités', [['nom', 'Activité', 't'], ['date', 'Date', 'd'], ['heure', 'Heure (ex. 10h00)', 't'], ['lieu', 'Lieu', 't'], ['statut', 'Statut', ['Prévue', 'Confirmée', 'Réalisée', 'Reportée', 'Annulée']], ['presents', 'Présents', 'n'], ['categorie', 'Catégorie (site)', 't'], ['audience', 'Public concerné (site)', 't'], ['lien', 'Lien d’inscription (https, facultatif)', 't'], ['description', 'Description publique', 'x'], ['publie', 'Publié sur le site', ['Non', 'Oui']]]],
  partenaires: ['Partenaires', [['nom', 'Partenaire / organisation', 't'], ['type', 'Type', ['Institution', 'Entreprise', 'ONG / Association', 'Particulier', 'Autre']], ['contact', 'Personne à contacter', 't'], ['telephone', 'Téléphone', 't'], ['email', 'Email', 't'], ['statut', 'Statut', ['Actif', 'En discussion', 'Terminé', 'Inactif']], ['apport', 'Engagement prévu (FCFA)', 'n']]],
  projets: ['Projets', [['nom', 'Projet', 't'], ['responsable', 'Responsable', 't'], ['echeance', 'Échéance', 'd'], ['statut', 'Statut', ['À planifier', 'En cours', 'En attente', 'Terminée', 'Annulée']], ['avancement', 'Avancement (%)', 'n'], ['budget', 'Budget (FCFA)', 'n'], ['lieu', 'Lieu', 't'], ['description', 'Description publique', 'x'], ['image', 'Image (lien https, facultatif)', 't'], ['publie', 'Publié sur le site', ['Non', 'Oui']]]],
  courriers: ['Courrier', [['objet', 'Objet', 't'], ['type', 'Type', ['Arrivée', 'Départ']], ['date', 'Date', 'd'], ['reference', 'N° / référence', 't'], ['correspondant', 'Expéditeur / destinataire', 't'], ['statut', 'Statut', ['À traiter', 'En cours', 'Traité', 'Archivé']]]],
  reunions: ['Réunions & PV', [['titre', 'Réunion', 't'], ['type', 'Type', ['Assemblée générale', 'Bureau exécutif', 'Commission', 'Autre']], ['date', 'Date', 'd'], ['lieu', 'Lieu', 't'], ['ordre', 'Ordre du jour / décisions', 'x'], ['statut', 'Statut du PV', ['À rédiger', 'Rédigé', 'Validé', 'Archivé']]]],
};

export const ROLES = { president: 'Président', tresorier: 'Trésorier', secretaire: 'Secrétaire général', contributeur: 'Contributeur (saisie)', lecteur: 'Lecteur (consultation)' };
export const ROLE_OPTIONS = [['lecteur', 'Lecteur'], ['contributeur', 'Contributeur'], ['secretaire', 'Secrétaire général'], ['tresorier', 'Trésorier'], ['president', 'Président (administrateur)']];

export const EMPTY = { membres: [], finances: [], activites: [], partenaires: [], transactions: [], projets: [], courriers: [], reunions: [], ressources: [] };

export const TX_TYPES = ['Apport reçu', 'Paiement versé'];
export const TX_MODES = ['Espèces', 'Mobile Money', 'Virement', 'Chèque', 'En nature'];
export const RTYPES = ['Cours', 'Annale', 'TD / TP', 'Fiche de révision', 'Offre de stage', 'Mémoire / Thèse', 'Autre'];
export const NIVEAUX = ['1re année', '2e année', '3e année', '4e année', '5e année', '6e année', 'Doctorat', 'Tous niveaux'];
export const ACCEPT = '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.csv,.txt,.odt,.ods,.odp,.png,.jpg,.jpeg,.webp,.zip';

// Modules masqués selon le rôle (même logique que le serveur)
export const hidden = (k, role) =>
  (['finances', 'rec', 'cot', 'rap'].includes(k) && !['president', 'tresorier'].includes(role)) ||
  (['courriers', 'reunions'].includes(k) && !['president', 'secretaire'].includes(role));

// ---------- utilitaires ----------
export const fmt = (n) => (+n || 0).toLocaleString('fr-FR');
export const dfr = (d) => (d || '').split('-').reverse().join('/');
export const todayStr = () => new Date().toISOString().slice(0, 10);
export const sz = (n) => (n > 1048576 ? (n / 1048576).toFixed(1) + ' Mo' : Math.max(1, Math.round(n / 1024)) + ' Ko');

// « yvann.gnacadja » -> « Yvann Gnacadja »
export const displayName = (u) => {
  // `u` peut être un compte {username, display_name} ou un simple identifiant
  if (u && typeof u === 'object') return (u.display_name || '').trim() || displayName(u.username);
  return String(u || '').split(/[._\-\s]+/).filter(Boolean).map((w) => w[0].toUpperCase() + w.slice(1)).join(' ') || 'Utilisateur';
};

// Bonjour en journée, Bonsoir à partir de 18 h (et la nuit)
export const salutation = (d = new Date()) => {
  const h = d.getHours();
  return h >= 5 && h < 18 ? 'Bonjour' : 'Bonsoir';
};

export const when = (iso) => {
  const d = new Date(iso);
  if (isNaN(d)) return '';
  const hm = d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  const day = new Date(); day.setHours(0, 0, 0, 0);
  const diff = Math.round((day - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
  if (diff === 0) return `Aujourd’hui à ${hm}`;
  if (diff === 1) return `Hier à ${hm}`;
  return d.toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit' }) + ` à ${hm}`;
};

// Couleur d'un badge selon sa valeur
const GREEN = ['Actif', 'Réalisée', 'Confirmée', 'Terminée', 'Terminé', 'Traité', 'Validé', 'Recette', 'Arrivée', 'Apport reçu', 'Oui'];
const BLUE = ['En cours', 'Prévue', 'En discussion', 'Rédigé', 'Départ'];
const AMBER = ['À traiter', 'À rédiger', 'À planifier', 'En attente', 'Reportée', 'Suspendu'];
const RED = ['Annulée', 'Inactif', 'Dépense', 'Paiement versé'];
export const tone = (v) =>
  GREEN.includes(v) ? 'green' : BLUE.includes(v) ? 'blue' : AMBER.includes(v) ? 'amber' : RED.includes(v) ? 'red' : 'gray';

export const KINDS = {
  depense: 'Dépense au-delà du seuil',
  modification: 'Modification d’une opération validée',
  annulation: 'Annulation d’une opération',
  exceptionnelle: 'Opération exceptionnelle',
};
export const VSTATUS = {
  brouillon: ['Brouillon', 'gray'], en_attente: ['En attente', 'amber'], approuvee: ['Approuvée', 'green'],
  refusee: ['Refusée', 'red'], annulee: ['Annulée', 'gray'],
};
export const ts = (n) => (n ? new Date(n * 1000).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' }) : '—');
export const FIN_MODES = ['Espèces', 'Orange Money', 'MTN Money', 'Wave', 'Virement', 'Chèque'];

// Commissions : requêtes de financement et bilans d'activité
export const CSTATUS = {
  brouillon: ['Brouillon', 'gray'], en_attente: ['En attente de la trésorerie', 'amber'], a_preciser: ['Précisions demandées', 'purple'],
  en_validation: ['En validation du président', 'blue'], accordee: ['Accordée', 'green'], refusee: ['Refusée', 'red'], annulee: ['Retirée', 'gray'],
};
export const RSTATUS = { brouillon: ['Brouillon', 'gray'], soumis: ['Envoyé au président', 'amber'], a_corriger: ['Correction demandée', 'purple'], pris_en_compte: ['Pris en compte', 'green'] };

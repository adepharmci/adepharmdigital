import {
  Archive, Briefcase, CalendarDays, ClipboardList, Coins, DatabaseBackup, FileText, FolderOpen, Handshake,
  KeyRound, Landmark, LayoutDashboard, Library, Mail, Network, Receipt, ScrollText, Settings, ShieldCheck, UserCog, Users, Wallet,
} from 'lucide-react';

// Icône, libellé et sous-titre de chaque page
export const PAGES = {
  dash: { icon: LayoutDashboard, label: 'Tableau de bord' },
  membres: { icon: Users, label: 'Membres', sub: 'Annuaire des membres et suivi des cotisations.' },
  finances: { icon: Coins, label: 'Finances', sub: 'Recettes, dépenses et mouvements de trésorerie.' },
  activites: { icon: CalendarDays, label: 'Activités', sub: 'Planifiez et suivez les activités de l’association.' },
  partenaires: { icon: Handshake, label: 'Partenaires', sub: 'Photos, sollicitations, engagements et contributions liées aux finances.' },
  projets: { icon: FolderOpen, label: 'Projets', sub: 'Suivi de l’avancement et publication sur le site public.' },
  courriers: { icon: Mail, label: 'Courriers', sub: 'Courriers arrivée et départ du secrétariat général.' },
  reunions: { icon: ClipboardList, label: 'Réunions & PV', sub: 'Réunions, ordres du jour et procès-verbaux.' },
  ressources: { icon: Library, label: 'Ressources', sub: 'Cours, annales, fiches et offres de stage.' },
  arc: { icon: Archive, label: 'Archives', sub: 'Tous les documents, conservés de bureau en bureau.' },
  aud: { icon: ScrollText, label: 'Audit', sub: 'Journal des actions effectuées dans le logiciel.' },
  usr: { icon: UserCog, label: 'Utilisateurs', sub: 'Comptes, rôles et mots de passe.' },
  rec: { icon: Receipt, label: 'Reçus de paiement', sub: 'Adhésions, cotisations annuelles et autres paiements : reçus numérotés à imprimer.' },
  rap: { icon: FileText, label: 'Rapports', sub: 'Rapport financier pour l’assemblée générale, état de trésorerie et situation d’un partenaire, en PDF ou Excel.' },
  cot: { icon: Wallet, label: 'Cotisations', sub: 'Situation de chaque membre par exercice : à jour, partiel ou impayé, avec rappel en un geste.' },
  com: { icon: Network, label: 'Commissions', sub: 'Bureau organisé en commissions : bilans d’activité et requêtes de financement à la trésorerie.' },
  val: { icon: ShieldCheck, label: 'Validations', sub: 'Demandes de la trésorerie à valider, décisions et suivi.' },
  gov: { icon: Landmark, label: 'Mandat & gouvernance', sub: 'Bureau en fonction, règles de validation et délégation.' },
  vault: { icon: KeyRound, label: 'Accès des chaînes', sub: 'Mots de passe de YouTube, TikTok, WhatsApp, Facebook, Gmail… dans un coffre chiffré.' },
  set: { icon: Settings, label: 'Paramètres', sub: 'Personnalisez le logiciel : logo et apparence.' },
  sav: { icon: DatabaseBackup, label: 'Sauvegarde & accès', sub: 'Copie de sécurité des données et mot de passe.' },
  _work: { icon: Briefcase, label: '' },
};

import { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { FileSpreadsheet, FileText, Handshake, Landmark, Scale } from 'lucide-react';
import { download } from '../lib/api';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import { Chips, Field, PageHero, useToast } from '../components/ui';

// Dates au format AAAA-MM-JJ (heure locale)
export const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

// Périodes prédéfinies : [début, fin] — le jour 0 du mois suivant est le dernier jour du mois
export const presets = (now = new Date()) => {
  const y = now.getFullYear(), m = now.getMonth();
  return {
    mois: [iso(new Date(y, m, 1)), iso(new Date(y, m + 1, 0))],
    mois_prec: [iso(new Date(y, m - 1, 1)), iso(new Date(y, m, 0))],
    annee: [`${y}-01-01`, `${y}-12-31`],
    annee_prec: [`${y - 1}-01-01`, `${y - 1}-12-31`],
  };
};

function Formats({ busy, disabled, onPdf, onXlsx }) {
  return (
    <div className="flex flex-wrap gap-2">
      <button className="btn btn-primary" disabled={busy || disabled} onClick={onPdf}><FileText className="size-4" />{busy === 'pdf' ? 'Création…' : 'PDF'}</button>
      <button className="btn btn-ghost" disabled={busy || disabled} onClick={onXlsx}><FileSpreadsheet className="size-4" />{busy === 'xlsx' ? 'Création…' : 'Excel'}</button>
    </div>
  );
}

function Card({ icon: Icon, title, text, children, delay = 0 }) {
  return (
    <motion.section initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay }} className="card space-y-4 p-6">
      <h3 className="flex items-center gap-2 font-bold text-slate-900 dark:text-white"><Icon className="size-5 text-brand-500" />{title}</h3>
      <p className="text-sm text-slate-500">{text}</p>
      {children}
    </motion.section>
  );
}

// Rapports à télécharger : président et trésorier
export default function Reports() {
  const { D } = useData();
  const toast = useToast();
  const [busy, setBusy] = useState('');   // 'annuel-pdf', 'tresorerie-xlsx'…
  const now = new Date();
  const P = useMemo(() => presets(), []);  // eslint-disable-line react-hooks/exhaustive-deps

  const years = useMemo(() => {
    const ys = new Set(D.finances.map((f) => String(f.date || '').slice(0, 4)).filter((y) => /^\d{4}$/.test(y)));
    ys.add(String(now.getFullYear()));
    return [...ys].sort().reverse();
  }, [D.finances]); // eslint-disable-line react-hooks/exhaustive-deps
  const [year, setYear] = useState(String(now.getFullYear()));
  const [preset, setPreset] = useState('annee');
  const [range, setRange] = useState(P.annee);
  const [pid, setPid] = useState('');
  const partners = useMemo(() => [...D.partenaires].sort((a, b) => String(a.nom).localeCompare(String(b.nom), 'fr')), [D.partenaires]);

  const go = async (key, url, fallback) => {
    setBusy(key);
    try { await download(url, fallback); toast('Rapport téléchargé.'); }
    catch (e) { toast(e.message, 'err'); } finally { setBusy(''); }
  };
  const pick = (k) => { setPreset(k); if (P[k]) setRange(P[k]); };
  const rangeOk = range[0] && range[1] && range[0] <= range[1];
  const b = (name) => (busy.startsWith(name) ? busy.slice(name.length + 1) : '');

  return (
    <div className="space-y-6">
      <PageHero icon={PAGES.rap.icon} title={PAGES.rap.label} subtitle={PAGES.rap.sub} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card icon={Scale} title="Rapport financier annuel" text="Pour l’assemblée générale : résultat de l’exercice, recettes et dépenses par catégorie, évolution mensuelle, budget des projets, cotisations, contributions des partenaires et espace de signature." >
          <Field label="Exercice"><select className="input" value={year} onChange={(e) => setYear(e.target.value)}>{years.map((y) => <option key={y}>{y}</option>)}</select></Field>
          <Formats busy={b('annuel')} onPdf={() => go('annuel-pdf', `/api/reports/annuel?annee=${year}&format=pdf`, `rapport-financier-${year}.pdf`)} onXlsx={() => go('annuel-xlsx', `/api/reports/annuel?annee=${year}&format=xlsx`, `rapport-financier-${year}.xlsx`)} />
        </Card>

        <Card delay={0.05} icon={Landmark} title="État de trésorerie" text="Journal des opérations d’une période avec solde d’ouverture, solde cumulé et synthèses par catégorie, mode de paiement et projet." >
          <Chips value={preset} onChange={pick} items={[['mois', 'Ce mois'], ['mois_prec', 'Mois dernier'], ['annee', 'Cette année'], ['annee_prec', 'Année dernière'], ['perso', 'Personnalisée']]} />
          <div className="grid grid-cols-2 gap-3">
            <Field label="Du"><input type="date" className="input" value={range[0]} onChange={(e) => { setPreset('perso'); setRange([e.target.value, range[1]]); }} /></Field>
            <Field label="Au"><input type="date" className="input" value={range[1]} onChange={(e) => { setPreset('perso'); setRange([range[0], e.target.value]); }} /></Field>
          </div>
          {!rangeOk && <p className="text-xs font-medium text-amber-600">La date de fin doit être égale ou postérieure à la date de début.</p>}
          <Formats busy={b('tresorerie')} disabled={!rangeOk} onPdf={() => go('tresorerie-pdf', `/api/reports/tresorerie?from=${range[0]}&to=${range[1]}&format=pdf`, 'tresorerie.pdf')} onXlsx={() => go('tresorerie-xlsx', `/api/reports/tresorerie?from=${range[0]}&to=${range[1]}&format=xlsx`, 'tresorerie.xlsx')} />
        </Card>

        <Card delay={0.1} icon={Handshake} title="Situation d’un partenaire" text="Sollicitations, sommes promises et sommes encaissées pour un partenaire, avec la liste de ses contributions : utile pour lui rendre compte ou justifier un soutien.">
          <Field label="Partenaire"><select className="input" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">— Choisir un partenaire —</option>{partners.map((p) => <option key={p.id} value={p.id}>{p.nom}</option>)}</select></Field>
          <Formats busy={b('partenaire')} disabled={!pid} onPdf={() => go('partenaire-pdf', `/api/reports/partenaire/${encodeURIComponent(pid)}?format=pdf`, 'partenaire.pdf')} onXlsx={() => go('partenaire-xlsx', `/api/reports/partenaire/${encodeURIComponent(pid)}?format=xlsx`, 'partenaire.xlsx')} />
        </Card>
      </div>
      <p className="text-xs text-slate-500">Seules les opérations enregistrées par la trésorerie sont comptées : une dépense encore en attente de validation du président n’y figure pas. Chaque export est inscrit au journal d’audit.</p>
    </div>
  );
}

import { useState } from 'react';
import { motion } from 'framer-motion';
import { DatabaseBackup, Download, KeyRound, RotateCcw, Upload } from 'lucide-react';
import { api } from '../lib/api';
import { todayStr } from '../lib/config';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import { PageHero, useToast } from '../components/ui';
import TwoFactor from '../components/TwoFactor';
import PushToggle from '../components/PushToggle';
const COLS = ['membres', 'finances', 'activites', 'partenaires', 'transactions', 'projets', 'courriers', 'reunions', 'ressources'];

export default function Backup({ me }) {
  const { reload, snapshot } = useData();
  const toast = useToast();
  const [pw, setPw] = useState({ old: '', next: '' });
  const isPres = me.role === 'president';

  const exportAll = async () => {
    try {
      const o = await api('GET', '/api/data');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify(o)], { type: 'application/json' }));
      a.download = `sauvegarde-adepharm-${todayStr()}.json`;
      a.click();
    } catch (x) { toast(x.message, 'err'); }
  };
  const restore = (e) => {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    const r = new FileReader();
    r.onload = async () => {
      let o;
      try { o = JSON.parse(r.result); } catch { toast('Fichier illisible : ce n’est pas une sauvegarde ADEPHARM.', 'err'); return; }
      const found = COLS.filter((c) => Array.isArray(o[c]));
      if (!found.length) { toast('Fichier de sauvegarde non valide.', 'err'); return; }
      const detail = found.map((c) => `• ${c} : ${o[c].length}`).join('\n');
      if (!confirm(`Remplacer ces données par celles du fichier ?\n\n${detail}\n\nLes autres modules ne sont pas touchés. Une copie de sécurité est conservée : vous pourrez annuler.`)) return;
      try { const res = await api('POST', '/api/restore', o); await reload(); toast(`Sauvegarde restaurée (${res.lignes} lignes). Vous pouvez l’annuler ci-dessous.` + (res.ignorees?.length ? ' Les finances et les membres (cotisations) n’ont pas été modifiés : ils relèvent de la trésorerie.' : '') + (res.avertissements?.length ? ' ⚠ ' + res.avertissements.join(' ') : '')); }
      catch (x) { toast('Échec : ' + x.message, 'err'); }
    };
    r.readAsText(file);
  };
  const undo = async () => {
    if (!confirm('Annuler la dernière restauration et revenir aux données d’avant ?')) return;
    try { await api('POST', '/api/restore/undo'); await reload(); toast('Restauration annulée : données d’avant rétablies.'); }
    catch (x) { toast(x.message, 'err'); }
  };
  const change = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/password', { old: pw.old, new: pw.next }); toast('Mot de passe modifié.'); setPw({ old: '', next: '' }); }
    catch (x) { toast(x.message, 'err'); }
  };

  return (
    <div className="space-y-6">
      <PageHero icon={DatabaseBackup} title="Sauvegarde et accès" subtitle={PAGES.sav.sub} />
      <div className="grid gap-6 lg:grid-cols-2">
        {isPres && (
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="card space-y-4 p-6">
            <h3 className="flex items-center gap-2 font-bold text-slate-900 dark:text-white"><DatabaseBackup className="size-5 text-brand-500" />Copie de sécurité</h3>
            <p className="text-sm text-slate-500">Cette copie manuelle contient les modules de gestion (membres, finances, activités, partenaires, projets, courriers, réunions, ressources). Elle ne contient <strong>pas</strong> les reçus, contributions, mandats, validations, comptes, coffre ni documents. La sauvegarde complète se fait automatiquement chaque nuit via GitHub (voir le README) : vérifiez qu’elle est activée.</p>
            <button className="btn btn-primary" onClick={exportAll}><Download className="size-4" />Télécharger la sauvegarde</button>
            <div>
              <label className="label">Restaurer une sauvegarde (remplace les modules contenus dans le fichier)</label>
              <label className="input flex cursor-pointer items-center gap-2 text-slate-500"><Upload className="size-4" />Choisir un fichier .json<input type="file" accept=".json" className="hidden" onChange={restore} /></label>
              {snapshot && (
                <button type="button" className="btn btn-danger mt-3" onClick={undo}>
                  <RotateCcw className="size-4" />Annuler la dernière restauration ({new Date(snapshot.at).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })}, par {snapshot.by})
                </button>
              )}
            </div>
          </motion.div>
        )}
        <motion.form onSubmit={change} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.08 }} className="card space-y-4 p-6">
          <h3 className="flex items-center gap-2 font-bold text-slate-900 dark:text-white"><KeyRound className="size-5 text-brand-500" />Changer mon mot de passe</h3>
          <div><label className="label">Ancien mot de passe</label><input type="password" className="input" autoComplete="current-password" value={pw.old} onChange={(e) => setPw((x) => ({ ...x, old: e.target.value }))} /></div>
          <div><label className="label">Nouveau mot de passe (8 min., lettres et chiffres)</label><input type="password" className="input" autoComplete="new-password" value={pw.next} onChange={(e) => setPw((x) => ({ ...x, next: e.target.value }))} /></div>
          <button className="btn btn-primary" disabled={!pw.old || !pw.next}>Modifier</button>
        </motion.form>
        <TwoFactor />
        <PushToggle />
      </div>
    </div>
  );
}

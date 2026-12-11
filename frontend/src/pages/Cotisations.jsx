import { useCallback, useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Bell, Clock, Coins, Copy, Download, History, MessageCircle, Search, ShieldCheck, Users, Wallet } from 'lucide-react';
import { api } from '../lib/api';
import { dfr, fmt } from '../lib/config';
import { PAGES } from '../components/icons';
import { Badge, Chips, Empty, Modal, PageHero, Progress, StatCard, useToast } from '../components/ui';

const ETAT = { a_jour: ['À jour', 'green'], partiel: ['Partiel', 'amber'], impaye: ['Impayé', 'red'] };
const COLOR = { a_jour: '#10b981', partiel: '#f59e0b', impaye: '#e5484d' };
const ORDRE = { impaye: 0, partiel: 1, a_jour: 2 };

// Numéro utilisable directement par WhatsApp seulement s'il porte l'indicatif du pays (+225… ou 00225…).
// Un numéro local n'est pas deviné : WhatsApp laissera choisir le contact.
const phoneDigits = (p) => {
  const c = String(p || '').replace(/[^0-9+]/g, '');
  if (c.startsWith('+')) return c.slice(1);
  if (c.startsWith('00')) return c.slice(2);
  return '';
};
const waLink = (p, text) => `https://wa.me/${phoneDigits(p)}?text=${encodeURIComponent(text)}`;

const message = (r, ex, contact) => `Bonjour ${r.prenoms || r.nom},\n\nPetit rappel du bureau d’ADEPHARM : votre cotisation ${ex} n’est pas encore à jour. Il vous reste ${fmt(r.reste)} FCFA à régler${r.paye > 0 ? ` (sur ${fmt(r.attendu)} FCFA)` : ''}.\n\nVous pouvez payer en espèces auprès du trésorier ou par Mobile Money.${contact ? `\nContact : ${contact}` : ''}\n\nMerci d’avance !`;

// Cellule CSV sûre : Excel exécuterait une formule commençant par = + - @ ; les numéros de téléphone (+225…) restent intacts
const cell = (v) => {
  let t = String(v ?? '');
  if (/^[=@\t\r]/.test(t) || (/^[+-]/.test(t) && !/^\+?[0-9 .()-]+$/.test(t))) t = "'" + t;
  return '"' + t.split('"').join('""') + '"';
};

// Suivi des cotisations : qui est à jour, qui doit encore, et rappel en un geste
export default function Cotisations({ me, go }) {
  const toast = useToast();
  const [ex, setEx] = useState('');            // '' = exercice courant, choisi par le serveur
  const [d, setD] = useState(null);
  const [f, setF] = useState({ etat: '', q: '' });
  const [rel, setRel] = useState(null);        // { r, text } : rappel en préparation
  const [hist, setHist] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setD(await api('GET', '/api/cotisations' + (ex ? `?exercice=${encodeURIComponent(ex)}` : ''))); }
    catch (e) { toast(e.message, 'err'); setD({ items: [], totals: {}, exercices: [], exercice: ex }); }
  }, [ex, toast]);
  useEffect(() => { load(); }, [load]);

  const t = d?.totals || {};
  const past = !!d && d.exercice !== d.current;
  const rows = useMemo(() => (d?.items || [])
    .filter((r) => (!f.etat || r.etat === f.etat) && (!f.q || `${r.nom} ${r.prenoms} ${r.telephone}`.toLowerCase().includes(f.q.toLowerCase())))
    .sort((a, b) => ORDRE[a.etat] - ORDRE[b.etat] || `${a.nom} ${a.prenoms}`.localeCompare(`${b.nom} ${b.prenoms}`, 'fr')), [d, f]);

  const openRel = (r) => setRel({ r, text: message(r, d.exercice, d.org_contact) });
  const copy = async () => { try { await navigator.clipboard.writeText(rel.text); toast('Message copié : collez-le où vous voulez.'); } catch { toast('Copie impossible : sélectionnez le texte à la main.', 'err'); } };
  const noter = async () => {
    setBusy(true);
    try { const r = await api('POST', '/api/cotisations/relance', { member_id: rel.r.id, exercice: d.exercice }); toast(`Rappel noté (n°${r.count}).`); setRel(null); await load(); }
    catch (e) { toast(e.message, 'err'); } finally { setBusy(false); }
  };

  const exportCsv = () => {
    const head = ['Nom', 'Prénoms', 'Téléphone', 'Statut', 'Exercice', 'Attendu (FCFA)', 'Payé (FCFA)', 'Reste (FCFA)', 'État', 'Dernier paiement', 'Rappels'];
    const lines = rows.map((r) => [r.nom, r.prenoms, r.telephone, r.statut, d.exercice, r.attendu, r.paye, r.reste, ETAT[r.etat][0], r.last_pay, r.relance_count]);
    const csv = '\uFEFF' + [head, ...lines].map((l) => l.map(cell).join(';')).join('\r\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    a.download = `cotisations-${d.exercice}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <div className="space-y-6">
      <PageHero icon={Wallet} title="Cotisations" subtitle={PAGES.cot.sub}>
        {d && d.exercices.length > 0 && (
          <select className="input !w-auto" aria-label="Exercice" value={d.exercice} onChange={(e) => { setF({ etat: '', q: '' }); setEx(e.target.value); }}>
            {d.exercices.map((x) => <option key={x} value={x}>Exercice {x}{x === d.current ? ' (en cours)' : ''}</option>)}
          </select>
        )}
        <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={exportCsv} disabled={!rows.length}><Download className="size-4" />Exporter (Excel)</button>
      </PageHero>

      {past && <p className="flex items-start gap-2 rounded-2xl bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-300"><Clock className="mt-0.5 size-4 shrink-0" />Exercice passé : seuls les paiements enregistrés (reçus ou fiche du membre) sont connus. Un membre « impayé » a pu payer avant l’usage des reçus.</p>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={ShieldCheck} color="green" label="À jour" value={t.a_jour ?? 0} sub={`sur ${t.membres ?? 0} membre(s)`} />
        <StatCard delay={0.05} icon={Clock} color="orange" label="Paiement partiel" value={t.partiel ?? 0} />
        <StatCard delay={0.1} icon={Bell} color="red" label="Impayés" value={t.impaye ?? 0} sub="à relancer" />
        <StatCard delay={0.15} icon={Coins} color="blue" label="Encaissé" value={<>{t.taux ?? 0}<small className="text-sm font-bold text-slate-500"> %</small></>} sub={`reste ${fmt(t.reste)} FCFA sur ${fmt(t.attendu)} FCFA`} />
      </div>

      <Chips value={f.etat} onChange={(etat) => setF({ ...f, etat })} items={[['', 'Tous', t.membres ?? 0], ['impaye', 'Impayés', t.impaye ?? 0], ['partiel', 'Partiels', t.partiel ?? 0], ['a_jour', 'À jour', t.a_jour ?? 0]]} />
      <div className="relative"><Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input className="input pl-10" placeholder="Nom, prénom ou téléphone…" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} /></div>

      {!d ? <p className="text-sm text-slate-500">Chargement…</p> : rows.length === 0 ? (
        <Empty icon={Users}>{d.items.length ? 'Aucun membre ne correspond.' : 'Aucun membre à suivre pour cet exercice.'}</Empty>
      ) : (
        <ul className="grid gap-3 lg:grid-cols-2">
          {rows.map((r) => (
            <motion.li key={r.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="card p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate font-bold text-slate-900 dark:text-white">{r.nom} {r.prenoms}</p>
                  <p className="text-xs text-slate-500">{r.telephone || 'Pas de téléphone'}{r.statut && r.statut !== 'Actif' ? ` · ${r.statut}` : ''}</p>
                </div>
                <Badge value={ETAT[r.etat][0]} t={ETAT[r.etat][1]} />
              </div>
              <div className="mt-3"><Progress value={r.attendu ? (100 * Math.min(r.paye, r.attendu)) / r.attendu : 100} color={COLOR[r.etat]} /></div>
              <p className="mt-1 text-xs text-slate-500">{fmt(r.paye)} / {fmt(r.attendu)} FCFA{r.reste > 0 ? ` · reste ${fmt(r.reste)}` : ''}{r.last_pay ? ` · dernier paiement ${dfr(r.last_pay)}` : ''}</p>
              {r.relance_count > 0 && <p className="mt-1 text-xs font-medium text-amber-600">Rappel envoyé {r.relance_count} fois · le dernier le {dfr(r.relance_last)}</p>}
              <div className="mt-3 flex flex-wrap gap-2">
                {r.reste > 0 && <button className="btn btn-primary btn-sm" onClick={() => openRel(r)}><MessageCircle className="size-4" />Relancer</button>}
                {r.reste > 0 && me.finance_write && <button className="btn btn-ghost btn-sm" onClick={() => go('rec', { kind: 'cotisation', memberId: r.id, period: d.exercice })}><Coins className="size-4" />Encaisser</button>}
                <button className="btn btn-ghost btn-sm" onClick={() => setHist(r)}><History className="size-4" />Historique</button>
              </div>
            </motion.li>
          ))}
        </ul>
      )}

      <Modal open={!!rel} onClose={() => setRel(null)} title={`Relancer — ${rel?.r.nom || ''} ${rel?.r.prenoms || ''}`} icon={MessageCircle}>
        {rel && (
          <div className="space-y-4">
            <p className="text-sm text-slate-500">Le message est prêt : modifiez-le si vous voulez. Il part depuis <strong>votre</strong> téléphone ; l’application note seulement qu’un rappel a été envoyé.</p>
            <textarea className="input min-h-44" aria-label="Message de rappel" value={rel.text} onChange={(e) => setRel({ ...rel, text: e.target.value })} />
            {!phoneDigits(rel.r.telephone) && <p className="text-xs text-amber-600">{rel.r.telephone ? `Le numéro ${rel.r.telephone} n’a pas l’indicatif du pays (+…) : WhatsApp vous laissera choisir le contact.` : 'Aucun numéro enregistré : WhatsApp vous laissera choisir le contact.'}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className="btn btn-ghost" onClick={copy}><Copy className="size-4" />Copier</button>
              <a className="btn btn-primary" href={waLink(rel.r.telephone, rel.text)} target="_blank" rel="noopener noreferrer"><MessageCircle className="size-4" />Ouvrir WhatsApp</a>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 p-3 dark:bg-white/5">
              <span className="text-sm text-slate-600 dark:text-slate-300">Une fois le message envoyé :</span>
              <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={noter}>Noter le rappel</button>
            </div>
          </div>
        )}
      </Modal>

      <Modal open={!!hist} onClose={() => setHist(null)} title={`Historique — ${hist?.nom || ''} ${hist?.prenoms || ''}`} icon={History}>
        {hist && (
          <div className="space-y-3">
            <div className="scroll-thin overflow-x-auto">
              <table className="w-full min-w-max">
                <thead><tr><th className="th">Exercice</th><th className="th">Payé (FCFA)</th><th className="th">Attendu (FCFA)</th><th className="th">État</th></tr></thead>
                <tbody>{hist.hist.map((h) => (
                  <tr key={h.exercice}><td className="td font-semibold">{h.exercice}</td><td className="td">{fmt(h.paye)}</td><td className="td">{fmt(h.attendu)}</td><td className="td"><Badge value={ETAT[h.etat][0]} t={ETAT[h.etat][1]} /></td></tr>
                ))}</tbody>
              </table>
            </div>
            <p className="text-xs text-slate-500">Les années d’avant l’usage des reçus ne sont connues que si elles ont été saisies sur la fiche du membre.</p>
          </div>
        )}
      </Modal>
    </div>
  );
}

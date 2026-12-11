import { useCallback, useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Ban, Coins, Eye, FileText, Plus, Printer, Receipt, Search, ShieldCheck, UserPlus, Users } from 'lucide-react';
import { api } from '../lib/api';
import { dfr, fmt, ts } from '../lib/config';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import ReceiptEditor from '../components/ReceiptEditor';
import ReceiptSheet from '../components/ReceiptSheet';
import { usePrint } from '../components/PrintPortal';
import { Badge, Chips, Empty, Field, Modal, PageHero, StatCard, useToast } from '../components/ui';

const KIND = { adhesion: 'Adhésion', cotisation: 'Cotisation', autre: 'Autre paiement' };
const PAGE = 50; // reçus chargés à chaque fois

// Reçus de paiement : émis par la trésorerie, consultables par le président
export default function Receipts({ me, kind: openKind, memberId: openMember, period: openPeriod }) {
  const { logo, notif } = useData();
  const toast = useToast();
  const print = usePrint();
  const [d, setD] = useState(null);
  const [f, setF] = useState({ q: '', kind: '', status: '', from: '', to: '' });
  const [editor, setEditor] = useState(openKind ? { kind: openKind, memberId: openMember || '', period: openPeriod || '' } : null);
  const [view, setView] = useState(null);
  const [cancel, setCancel] = useState(null);
  const [items, setItems] = useState([]);   // reçus affichés, chargés page par page
  const [fq, setFq] = useState('');             // recherche texte, envoyée au serveur après une courte pause
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  const itemsRef = useRef([]);
  itemsRef.current = items;
  useEffect(() => { const t = setTimeout(() => setFq(f.q.trim()), 300); return () => clearTimeout(t); }, [f.q]);

  // more = false : première page avec les filtres actuels ; more = true : la page suivante
  const load = useCallback(async (more = false) => {
    const my = ++seq.current;
    setBusy(true);
    const qs = new URLSearchParams({ limit: String(PAGE), offset: String(more ? itemsRef.current.length : 0) });
    for (const [k, v] of [['kind', f.kind], ['status', f.status], ['from', f.from], ['to', f.to], ['q', fq]]) if (v) qs.set(k, v);
    try {
      const r = await api('GET', '/api/receipts?' + qs.toString());
      if (my !== seq.current) return; // une demande plus récente est partie entre-temps : on ignore celle-ci
      setD(r);
      setItems((cur) => (more ? [...cur, ...r.items.filter((x) => !cur.some((y) => y.id === x.id))] : r.items));
    } catch (e) {
      if (my === seq.current) { toast(e.message, 'err'); setD((x) => x || { fees: {}, org: {}, can_issue: false, counts: {}, stats: {}, total: 0 }); }
    } finally { if (my === seq.current) setBusy(false); }
  }, [f.kind, f.status, f.from, f.to, fq, toast]);
  useEffect(() => { load(); }, [load, notif.unread]);

  const org = d?.org || {};
  const s = d?.stats || {};   // totaux calculés par le serveur sur TOUS les reçus
  const cnt = d?.counts || {};
  const year = s.year || String(new Date().getFullYear());
  const can = !!d?.can_issue && me.finance_write;

  const doCancel = async (e) => {
    e.preventDefault();
    try { await api('POST', `/api/receipts/${cancel.r.id}/cancel`, { reason: cancel.reason }); toast('Reçu annulé : la recette liée a été retirée des finances.'); setCancel(null); setView(null); load(); }
    catch (x) { toast(x.message, 'err'); }
  };

  return (
    <div className="space-y-6">
      <PageHero icon={Receipt} title="Reçus de paiement" subtitle={PAGES.rec.sub}>
        {can && (
          <>
            <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => setEditor({ kind: 'adhesion' })}><UserPlus className="size-4" />Nouvelle adhésion</button>
            <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={() => setEditor({ kind: 'cotisation' })}><Users className="size-4" />Cotisation annuelle</button>
            <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={() => setEditor({ kind: 'autre' })}><Plus className="size-4" />Autre paiement</button>
          </>
        )}
      </PageHero>
      {d && !can && <p className="flex items-center gap-2 rounded-2xl bg-brand-50 p-3 text-sm text-brand-700 dark:bg-brand-500/10 dark:text-brand-300"><ShieldCheck className="size-4 shrink-0" />Supervision : seule la trésorerie émet les reçus et enregistre les adhésions et cotisations.</p>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={FileText} color="blue" label={`Reçus émis en ${year}`} value={s.emis ?? 0} sub={`${cnt.annule ?? 0} annulé(s)`} />
        <StatCard delay={0.05} icon={Coins} color="green" label={`Encaissé en ${year}`} value={<>{fmt(s.encaisse)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} />
        <StatCard delay={0.1} icon={UserPlus} color="purple" label="Adhésions" value={<>{fmt(s.adhesion)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub={`${fmt(d?.fees?.adhesion || 0)} FCFA / adhésion`} />
        <StatCard delay={0.15} icon={Users} color="orange" label="Cotisations" value={<>{fmt(s.cotisation)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub={`${fmt(d?.fees?.cotisation || 0)} FCFA / an`} />
      </div>

      <Chips value={f.kind} onChange={(kind) => setF({ ...f, kind })} items={[['', 'Tous', cnt.total ?? 0], ...Object.entries(KIND).map(([k, l]) => [k, l, cnt[k] ?? 0])]} />
      <div className="card grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="relative lg:col-span-2"><Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input className="input pl-10" placeholder="N° de reçu, nom, objet…" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} /></div>
        <input type="date" className="input" aria-label="Du" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} />
        <input type="date" className="input" aria-label="Au" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} />
        <select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}><option value="">Tous statuts</option><option value="valide">Valides</option><option value="annule">Annulés</option></select>
      </div>

      <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="card scroll-thin overflow-x-auto">
        <table className="w-full min-w-max">
          <thead><tr><th className="th">N° reçu</th><th className="th">Date</th><th className="th">Reçu de</th><th className="th">Objet</th><th className="th">Montant (FCFA)</th><th className="th">Mode</th><th className="th">Statut</th><th className="th sticky-act" /></tr></thead>
          <tbody>
            {items.map((r) => (
              <tr key={r.id} className="tr">
                <td className="td font-bold">{r.number}</td><td className="td whitespace-nowrap">{dfr(r.pay_date)}</td><td className="td">{r.payer}</td>
                <td className="td"><span className="block max-w-64 truncate">{r.label}</span></td>
                <td className="td font-bold">{fmt(r.amount)}</td><td className="td">{r.mode}</td>
                <td className="td">{r.status === 'annule' ? <Badge value="Annulé" t="red" /> : <Badge value="Valide" t="green" />}</td>
                <td className="td sticky-act"><div className="flex justify-end gap-1">
                  <button className="icon-btn" title="Voir le reçu" onClick={() => setView(r)}><Eye className="size-4" /></button>
                  <button className="icon-btn" title="Imprimer / PDF" onClick={() => print([r], org, logo)}><Printer className="size-4" /></button>
                  {can && r.status === 'valide' && <button className="icon-btn hover:!text-red-600" title="Annuler le reçu" onClick={() => setCancel({ r, reason: '' })}><Ban className="size-4" /></button>}
                </div></td>
              </tr>
            ))}
          </tbody>
        </table>
        {d && !items.length && !busy && <Empty icon={Receipt}>Aucun reçu{cnt.total ? ' pour ces critères' : ' pour le moment'}.</Empty>}
      </motion.div>

      {d && items.length > 0 && (
        <div className="flex flex-col items-center gap-2">
          <p className="text-sm text-slate-500">{items.length} reçu(s) affiché(s) sur {d.total}</p>
          {items.length < d.total && <button className="btn btn-ghost" disabled={busy} onClick={() => load(true)}>{busy ? 'Chargement…' : `Afficher ${Math.min(PAGE, d.total - items.length)} de plus`}</button>}
        </div>
      )}

      {editor && <ReceiptEditor me={me} preset={editor} org={org} onClose={() => { setEditor(null); load(); }} onIssued={() => load()} />}
      {view && (
        <Modal open onClose={() => setView(null)} title={`Reçu ${view.number}`} icon={Receipt} huge>
          <div className="space-y-4">
            <ReceiptSheet r={view} org={org} logoV={logo} />
            {view.status === 'annule' && <p className="rounded-2xl bg-red-50 p-3 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300">Annulé par {view.cancelled_by} le {ts(view.cancelled_at)}. Motif : {view.cancel_reason}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              {can && view.status === 'valide' && <button className="btn btn-danger" onClick={() => setCancel({ r: view, reason: '' })}><Ban className="size-4" />Annuler ce reçu</button>}
              <button className="btn btn-primary" onClick={() => print([view], org, logo)}><Printer className="size-4" />Imprimer / Enregistrer en PDF</button>
            </div>
          </div>
        </Modal>
      )}
      <Modal open={!!cancel} onClose={() => setCancel(null)} title={`Annuler le reçu ${cancel?.r.number || ''}`} icon={Ban}>
        {cancel && (
          <form onSubmit={doCancel} className="space-y-4">
            <p className="text-sm text-slate-500">Le reçu reste archivé avec la mention « ANNULÉ » (la numérotation n’est jamais réutilisée). La recette liée est retirée des finances et le président est informé.</p>
            <Field label="Motif de l’annulation *"><textarea className="input" rows={3} autoFocus value={cancel.reason} onChange={(e) => setCancel({ ...cancel, reason: e.target.value })} /></Field>
            <div className="flex justify-end gap-2"><button type="button" className="btn btn-ghost" onClick={() => setCancel(null)}>Retour</button><button className="btn btn-danger" disabled={cancel.reason.trim().length < 5}>Confirmer l’annulation</button></div>
          </form>
        )}
      </Modal>
    </div>
  );
}

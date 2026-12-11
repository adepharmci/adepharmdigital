import { useCallback, useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Check, ExternalLink, FileUp, Gavel, Plus, Search, Send, ShieldCheck, Trash2, X } from 'lucide-react';
import { api, upload } from '../lib/api';
import { ACCEPT, DEF, KINDS, VSTATUS, dfr, fmt, ts } from '../lib/config';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import { FileRow } from '../components/DocsModal';
import ValidationForm from '../components/ValidationForm';
import { Badge, Chips, Empty, Modal, PageHero, StatCard, cx, useToast } from '../components/ui';

const FLABEL = Object.fromEntries(DEF.finances[1].map(([k, l]) => [k, l]));
const FKEYS = DEF.finances[1].map((f) => f[0]);
const when_ = (v) => v.submitted_at || v.created_at;

function OpTable({ p }) {
  const { D } = useData();
  const show = (k, v) => (k === 'projet' ? (v ? D.projets.find((x) => x.id === v)?.nom || '(projet supprimé)' : '') : v);
  if (p.op === 'update') {
    return (
      <table className="w-full text-sm"><thead><tr><th className="th">Champ</th><th className="th">Avant</th><th className="th">Après</th></tr></thead>
        <tbody>{FKEYS.map((k) => { const a = p.before?.[k], b = p.data[k], ch = String(a ?? '') !== String(b ?? ''); return (
          <tr key={k} className={cx('tr', ch && 'bg-amber-50/70 dark:bg-amber-500/10')}><td className="td text-slate-500">{FLABEL[k]}</td><td className="td">{show(k, a) || '—'}</td><td className={cx('td', ch && 'font-bold')}>{show(k, b) || '—'}</td></tr>); })}</tbody></table>
    );
  }
  const src = p.op === 'delete' ? p.before : p.data;
  return <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">{FKEYS.map((k) => <div key={k}><dt className="text-xs text-slate-500">{FLABEL[k]}</dt><dd className="font-semibold">{k === 'montant' ? `${fmt(src[k])} FCFA` : k === 'date' ? dfr(src[k]) : show(k, src[k]) || '—'}</dd></div>)}</dl>;
}

function Detail({ v, me, go, onClose, onChanged }) {
  const { D, reload, reloadNotif } = useData();
  const toast = useToast();
  const [files, setFiles] = useState(null);
  const [refuse, setRefuse] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const mine = me.role === 'tresorier';
  const draft = v.status === 'brouillon';
  const loadFiles = useCallback(async () => { try { setFiles(await api('GET', `/api/files?module=validations&ref=${v.id}`)); } catch { setFiles([]); } }, [v.id]);
  useEffect(() => { loadFiles(); }, [loadFiles]);
  const [st, tone] = VSTATUS[v.status] || [v.status, 'gray'];
  const target = v.payload.target && D.finances.find((x) => x.id === v.payload.target);

  const decide = async (decision) => {
    if (decision === 'refuser' && reason.trim().length < 5) { toast('Un motif de refus est obligatoire (5 caractères minimum).', 'err'); return; }
    if (decision === 'approuver' && !confirm('Approuver cette demande ? L’opération sera exécutée immédiatement et la décision enregistrée à votre nom.')) return;
    setBusy(true);
    try { await api('POST', `/api/validations/${v.id}/decision`, { decision, reason }); toast(decision === 'approuver' ? 'Demande approuvée et exécutée.' : 'Demande refusée : le trésorier est notifié.'); reload().catch(() => {}); reloadNotif(); onChanged(); onClose(); }
    catch (x) { toast(x.message, 'err'); onChanged(); }
    setBusy(false);
  };
  const send = async () => {
    setBusy(true);
    try { await api('POST', `/api/validations/${v.id}/submit`); toast('Demande soumise au président.'); reloadNotif(); onChanged(); onClose(); } catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  const addFile = async (e) => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    try { await upload(f, 'validations', v.id, ''); await loadFiles(); } catch (x) { toast(x.message, 'err'); }
  };
  const rmFile = async (f) => { try { await api('DELETE', '/api/files/' + f.id); await loadFiles(); } catch (x) { toast(x.message, 'err'); } };
  const dropDraft = async () => {
    if (!confirm('Supprimer ce brouillon ?')) return;
    try { await api('DELETE', '/api/validations/' + v.id); onChanged(); onClose(); } catch (x) { toast(x.message, 'err'); }
  };

  return (
    <Modal open onClose={onClose} title={v.title} icon={ShieldCheck} wide>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center gap-2"><Badge value={st} t={tone} /><Badge value={KINDS[v.kind]} t="blue" /><span className="text-xl font-extrabold">{fmt(v.amount)} FCFA</span></div>
        <div className="grid gap-3 text-sm sm:grid-cols-3">
          <div><p className="text-xs text-slate-500">Demandeur</p><b>{v.requested_by}</b></div>
          <div><p className="text-xs text-slate-500">Soumise le</p><b>{ts(v.submitted_at || v.created_at)}</b></div>
          <div><p className="text-xs text-slate-500">Catégorie</p><b>{v.category || '—'}</b></div>
        </div>
        <div><p className="label">Détail de l’opération</p><div className="scroll-thin overflow-x-auto rounded-2xl border border-slate-100 p-4 dark:border-night-700"><OpTable p={v.payload} /></div></div>
        {v.payload.motif && <div><p className="label">Motif du demandeur</p><p className="rounded-2xl bg-slate-50 p-3 text-sm dark:bg-night-900">{v.payload.motif}</p></div>}
        <div>
          <p className="label">Justificatifs</p>
          <div className="space-y-2">
            {files === null && <p className="text-sm text-slate-400">Chargement…</p>}
            {files && !files.length && <p className="text-sm text-slate-400">Aucun justificatif joint.</p>}
            {files && files.map((f) => <FileRow key={f.id} f={f} canDelete={mine && draft} onRemove={rmFile} />)}
          </div>
          {mine && draft && <label className="btn btn-ghost mt-3 cursor-pointer"><FileUp className="size-4" />Joindre un justificatif<input type="file" accept={ACCEPT} className="hidden" onChange={addFile} /></label>}
        </div>
        {(v.decided_at || v.status === 'annulee') && (
          <div className={cx('rounded-2xl p-4 text-sm', v.status === 'approuvee' ? 'bg-emerald-50 dark:bg-emerald-500/10' : 'bg-red-50 dark:bg-red-500/10')}>
            <p className="font-bold">{v.status === 'approuvee' ? 'Approuvée' : v.status === 'refusee' ? 'Refusée' : 'Annulée'}{v.decided_by && <> par {v.decided_by}</>} · {ts(v.decided_at)}</p>
            {v.via_delegation && <p className="text-xs text-slate-500">Décision prise par délégation du président.</p>}
            {v.reason && <p className="mt-1">{v.status === 'refusee' ? 'Motif du refus : ' : 'Commentaire : '}{v.reason}</p>}
          </div>
        )}
        {target && <button className="btn btn-ghost btn-sm" onClick={() => go('finances', { q: target.libelle || target.categorie })}><ExternalLink className="size-3.5" />Voir l’opération dans les finances</button>}

        {me.decider && v.status === 'en_attente' && (
          <div className="space-y-3 border-t border-slate-100 pt-4 dark:border-night-700">
            {refuse && <textarea className="input" rows={3} autoFocus placeholder="Motif du refus (obligatoire)…" value={reason} onChange={(e) => setReason(e.target.value)} />}
            <div className="flex flex-wrap justify-end gap-2">
              {!refuse ? <button className="btn btn-danger" onClick={() => setRefuse(true)}><X className="size-4" />Refuser</button>
                : <button className="btn btn-danger" disabled={busy} onClick={() => decide('refuser')}><X className="size-4" />Confirmer le refus</button>}
              <button className="btn btn-primary bg-emerald-600 hover:bg-emerald-700" disabled={busy} onClick={() => decide('approuver')}><Check className="size-4" />Accepter</button>
            </div>
          </div>
        )}
        {mine && draft && (
          <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-4 dark:border-night-700">
            <button className="btn btn-danger" onClick={dropDraft}><Trash2 className="size-4" />Supprimer le brouillon</button>
            <button className="btn btn-primary" disabled={busy} onClick={send}><Send className="size-4" />Soumettre pour validation</button>
          </div>
        )}
      </div>
    </Modal>
  );
}

export default function Validations({ me, go, vid }) {
  const { notif, gov, mandate, reload, reloadNotif } = useData();
  const toast = useToast();
  const mine = me.role === 'tresorier';
  const [list, setList] = useState(null);
  const [tab, setTab] = useState(mine ? 'all' : 'en_attente');
  const [f, setF] = useState({ q: '', from: '', to: '', cat: '', min: '', max: '', status: '' });
  const [open, setOpen] = useState(vid || null);
  const [form, setForm] = useState(null);
  const load = useCallback(async () => { try { setList(await api('GET', '/api/validations')); } catch (e) { toast(e.message, 'err'); setList([]); } }, [toast]);
  useEffect(() => { load(); }, [load, notif.unread, notif.pending]); // se rafraîchit quand une demande ou une décision arrive

  const all = list || [];
  const cats = useMemo(() => [...new Set(all.map((v) => v.category).filter(Boolean))].sort(), [all]);
  const count = (s) => all.filter((v) => v.status === s).length;
  const fromTs = f.from ? new Date(f.from + 'T00:00:00').getTime() / 1000 : 0, toTs = f.to ? new Date(f.to + 'T23:59:59').getTime() / 1000 : Infinity;
  const base = all.filter((v) => (!f.cat || v.category === f.cat) && when_(v) >= fromTs && when_(v) <= toTs && (!f.min || v.amount >= +f.min) && (!f.max || v.amount <= +f.max)
    && (!f.q || (v.title + v.requested_by + (v.category || '') + (v.decided_by || '')).toLowerCase().includes(f.q.toLowerCase())));
  let rows;
  if (tab === 'hist') rows = base.filter((v) => ['approuvee', 'refusee'].includes(v.status) && (!f.status || v.status === f.status)).sort((a, b) => b.decided_at - a.decided_at);
  else if (tab === 'all') rows = base.filter((v) => !f.status || v.status === f.status);
  else rows = base.filter((v) => v.status === tab);
  const fin = notif.items.filter((n) => n.kind === 'financiere');
  const cur = all.find((v) => v.id === open);

  const tabs = mine
    ? [['all', 'Toutes', all.length], ['brouillon', 'Brouillons', count('brouillon')], ['en_attente', 'En attente', count('en_attente')], ['approuvee', 'Approuvées', count('approuvee')], ['refusee', 'Refusées', count('refusee')]]
    : [['en_attente', 'Demandes en attente', count('en_attente')], ['approuvee', 'Approuvées', count('approuvee')], ['refusee', 'Refusées', count('refusee')], ['fin', 'Notifications financières', fin.length], ['hist', 'Historique des décisions', count('approuvee') + count('refusee')]];

  return (
    <div className="space-y-6">
      <PageHero icon={mine ? ShieldCheck : Gavel} title={mine ? 'Suivi des validations' : 'Notifications et validations'} subtitle={mine ? 'Vos demandes au président, leur statut, les motifs de refus et les décisions.' : PAGES.val.sub}>
        {mine && <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => setForm({})}><Plus className="size-4" />Nouvelle demande</button>}
      </PageHero>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Gavel} color="orange" label="En attente" value={count('en_attente')} sub={mine ? 'en attente du président' : 'à traiter'} />
        <StatCard delay={0.05} icon={Check} color="green" label="Approuvées" value={count('approuvee')} />
        <StatCard delay={0.1} icon={X} color="red" label="Refusées" value={count('refusee')} />
        <StatCard delay={0.15} icon={ShieldCheck} color="blue" label="Seuil de validation" value={<>{fmt(gov?.seuil || 0)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub={mandate ? `Mandat ${mandate.reference}` : 'aucun mandat défini'} />
      </div>

      <Chips value={tab} onChange={(t) => { setTab(t); setF((x) => ({ ...x, status: '' })); }} items={tabs.map(([v, l, n]) => [v, l, n])} />

      {tab !== 'fin' && (
        <div className="card grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-6">
          <div className="relative sm:col-span-2"><Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input className="input pl-10" placeholder="Rechercher…" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} /></div>
          <input type="date" className="input" aria-label="Du" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} />
          <input type="date" className="input" aria-label="Au" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} />
          <select className="input" value={f.cat} onChange={(e) => setF({ ...f, cat: e.target.value })}><option value="">Toutes catégories</option>{cats.map((c) => <option key={c}>{c}</option>)}</select>
          {(tab === 'hist' || tab === 'all') ? <select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}><option value="">Tous statuts</option>{Object.entries(VSTATUS).filter(([k]) => tab === 'all' || ['approuvee', 'refusee'].includes(k)).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
            : <div className="flex gap-2"><input type="number" min="0" className="input" placeholder="Min" value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} /><input type="number" min="0" className="input" placeholder="Max" value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} /></div>}
        </div>
      )}

      {tab === 'fin' ? (
        <div className="card divide-y divide-slate-100 dark:divide-night-700">
          {fin.map((n) => <button key={n.id} onClick={() => go('finances')} className="flex w-full cursor-pointer items-center gap-3 p-4 text-left hover:bg-brand-50/60 dark:hover:bg-night-700/40"><span className="size-2 rounded-full bg-violet-500" /><span className="min-w-0 flex-1"><b className="block">{n.title}</b><span className="block truncate text-sm text-slate-500">{n.body}</span></span><span className="text-xs text-slate-400">{ts(n.created_at)}</span></button>)}
          {!fin.length && <Empty icon={ShieldCheck}>Aucune notification financière.</Empty>}
        </div>
      ) : (
        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="card scroll-thin overflow-x-auto">
          <table className="w-full min-w-max">
            <thead><tr><th className="th">Date</th><th className="th">Demande</th><th className="th">Montant (FCFA)</th><th className="th">Catégorie</th>{!mine && <th className="th">Demandeur</th>}<th className="th">Statut</th><th className="th">Décision</th></tr></thead>
            <tbody>
              {rows.map((v) => { const [st, tone] = VSTATUS[v.status] || [v.status, 'gray']; return (
                <tr key={v.id} className="tr cursor-pointer" onClick={() => setOpen(v.id)}>
                  <td className="td whitespace-nowrap">{ts(when_(v))}</td>
                  <td className="td"><b className="block max-w-72 truncate">{v.title}</b><span className="text-xs text-slate-500">{KINDS[v.kind]}</span></td>
                  <td className="td font-bold">{fmt(v.amount)}</td><td className="td">{v.category || '—'}</td>
                  {!mine && <td className="td">{v.requested_by}</td>}
                  <td className="td"><Badge value={st} t={tone} /></td>
                  <td className="td text-xs text-slate-500">{v.decided_at ? <>{v.decided_by} · {ts(v.decided_at)}{v.status === 'refusee' && <span className="block max-w-56 truncate text-red-600">{v.reason}</span>}</> : '—'}</td>
                </tr>); })}
            </tbody>
          </table>
          {list && !rows.length && <Empty icon={ShieldCheck}>{tab === 'en_attente' ? 'Aucune demande en attente.' : 'Aucune demande dans cette vue.'}</Empty>}
        </motion.div>
      )}

      {cur && <Detail v={cur} me={me} go={go} onClose={() => setOpen(null)} onChanged={() => { load(); reloadNotif(); }} />}
      {form && <ValidationForm preset={form} onClose={() => setForm(null)} onDone={(id) => { load(); reloadNotif(); setOpen(id); }} />}
    </div>
  );
}

import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Check, Coins, FileText, Paperclip, Pencil, Plus, Printer, Send, ShieldCheck, Trash2, Users } from 'lucide-react';
import { api, download } from '../lib/api';
import { CSTATUS, FIN_MODES, RSTATUS, dfr, fmt, ts } from '../lib/config';
import { useData } from '../lib/data';
import CommissionForm from '../components/CommissionForm';
import DocsModal from '../components/DocsModal';
import { Badge, Chips, Empty, Field, Modal, PageHero, useToast } from '../components/ui';

const ta = 'input min-h-20';

// ---------- formulaire d'un bilan d'activité ----------
function ReportForm({ c, r, onClose, onSaved }) {
  const { D } = useData();
  const toast = useToast();
  const [id, setId] = useState(r?.id || null);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({
    title: r?.title || '', activity_id: r?.activity_id || '', period_start: r?.period_start || '', period_end: r?.period_end || '',
    participants: r?.participants ?? '', spent: r?.spent ?? '', summary: r?.summary || '', results: r?.results || '',
    difficulties: r?.difficulties || '', next_steps: r?.next_steps || '',
  });
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const save = async (send) => {
    setBusy(true);
    try {
      let rid = id;
      if (rid) await api('PUT', `/api/commission-reports/${rid}`, f);
      else { rid = (await api('POST', `/api/commissions/${c.id}/reports`, f)).id; setId(rid); }
      if (send) await api('POST', `/api/commission-reports/${rid}/submit`);
      toast(send ? 'Bilan envoyé au président.' : 'Brouillon enregistré.');
      onSaved();
    } catch (x) { toast(x.message, 'err'); onSaved(false); }
    setBusy(false);
  };
  const acts = [...D.activites].sort((a, b) => (b.date || '').localeCompare(a.date || ''));
  return (
    <Modal open onClose={onClose} title={r ? 'Modifier le bilan' : 'Nouveau bilan d’activité'} icon={FileText} wide>
      <form onSubmit={(e) => { e.preventDefault(); save(false); }} className="grid gap-4 sm:grid-cols-2">
        <Field label="Titre du bilan" full><input className="input" autoFocus value={f.title} onChange={set('title')} placeholder="ex. Campagne de sensibilisation de décembre" /></Field>
        <Field label="Activité concernée (facultatif)" full>
          <select className="input" value={f.activity_id} onChange={set('activity_id')}>
            <option value="">— Aucune —</option>
            {acts.map((a) => <option key={a.id} value={a.id}>{a.nom}{a.date ? ` (${dfr(a.date)})` : ''}</option>)}
          </select>
        </Field>
        <Field label="Début de la période"><input type="date" className="input" value={f.period_start} onChange={set('period_start')} /></Field>
        <Field label="Fin de la période"><input type="date" className="input" value={f.period_end} onChange={set('period_end')} /></Field>
        <Field label="Nombre de participants"><input type="number" min="0" className="input" value={f.participants} onChange={set('participants')} /></Field>
        <Field label="Dépenses engagées (FCFA)"><input type="number" min="0" className="input" value={f.spent} onChange={set('spent')} /></Field>
        <Field label="Résumé de l’activité" full><textarea className={ta} rows={3} value={f.summary} onChange={set('summary')} placeholder="Ce qui a été fait, où, avec qui…" /></Field>
        <Field label="Résultats obtenus" full><textarea className={ta} rows={3} value={f.results} onChange={set('results')} placeholder="Objectifs atteints, chiffres, retours…" /></Field>
        <Field label="Difficultés rencontrées" full><textarea className={ta} rows={2} value={f.difficulties} onChange={set('difficulties')} /></Field>
        <Field label="Suite à donner" full><textarea className={ta} rows={2} value={f.next_steps} onChange={set('next_steps')} /></Field>
        <p className="text-xs text-slate-400 sm:col-span-2">Après l’enregistrement, vous pourrez joindre des pièces (photos, liste de présence, factures) avec le bouton « Pièces jointes ». Un bilan envoyé ne se modifie plus.</p>
        <div className="flex flex-wrap justify-end gap-2 sm:col-span-2">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn-ghost" disabled={busy || f.title.trim().length < 3}>Enregistrer le brouillon</button>
          <button type="button" className="btn btn-primary" disabled={busy || f.title.trim().length < 3} onClick={() => save(true)}><Send className="size-4" />Enregistrer et envoyer</button>
        </div>
      </form>
    </Modal>
  );
}

// ---------- formulaire d'une requête à la trésorerie ----------
function RequestForm({ c, q, onClose, onSaved }) {
  const { D } = useData();
  const toast = useToast();
  const [id, setId] = useState(q?.id || null);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({ title: q?.title || '', motif: q?.motif || '', amount: q?.amount ?? '', needed_date: q?.needed_date || '', activity_id: q?.activity_id || '' });
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const save = async (send) => {
    setBusy(true);
    try {
      let qid = id;
      if (qid) await api('PUT', `/api/commission-requests/${qid}`, f);
      else { qid = (await api('POST', `/api/commissions/${c.id}/requests`, f)).id; setId(qid); }
      if (send) await api('POST', `/api/commission-requests/${qid}/submit`);
      toast(send ? 'Requête envoyée à la trésorerie.' : 'Brouillon enregistré.');
      onSaved();
    } catch (x) { toast(x.message, 'err'); onSaved(false); }
    setBusy(false);
  };
  const acts = [...D.activites].sort((a, b) => (b.date || '').localeCompare(a.date || ''));
  const ok = f.title.trim().length >= 3 && +f.amount > 0;
  return (
    <Modal open onClose={onClose} title={q ? 'Modifier la requête' : 'Requête de financement'} icon={Coins} wide>
      <form onSubmit={(e) => { e.preventDefault(); save(false); }} className="grid gap-4 sm:grid-cols-2">
        <Field label="Objet de la requête" full><input className="input" autoFocus value={f.title} onChange={set('title')} placeholder="ex. Impression d’affiches pour la campagne" /></Field>
        <Field label="Montant demandé (FCFA)"><input type="number" min="0" className="input" value={f.amount} onChange={set('amount')} /></Field>
        <Field label="Date à laquelle les fonds sont nécessaires"><input type="date" className="input" value={f.needed_date} onChange={set('needed_date')} /></Field>
        <Field label="Activité concernée (facultatif)" full>
          <select className="input" value={f.activity_id} onChange={set('activity_id')}>
            <option value="">— Aucune —</option>
            {acts.map((a) => <option key={a.id} value={a.id}>{a.nom}{a.date ? ` (${dfr(a.date)})` : ''}</option>)}
          </select>
        </Field>
        <Field label="Justification (à quoi servira l’argent ?)" full><textarea className={ta} rows={4} value={f.motif} onChange={set('motif')} placeholder="Détaillez les dépenses prévues. Joignez ensuite les devis ou factures proforma." /></Field>
        <p className="text-xs text-slate-400 sm:col-span-2">Joignez vos devis avec le bouton « Pièces jointes » avant d’envoyer : la trésorerie les consulte pour décider. Une requête envoyée ne se modifie plus, sauf si on vous demande des précisions.</p>
        <div className="flex flex-wrap justify-end gap-2 sm:col-span-2">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn-ghost" disabled={busy || !ok}>Enregistrer le brouillon</button>
          <button type="button" className="btn btn-primary" disabled={busy || !ok} onClick={() => save(true)}><Send className="size-4" />Enregistrer et envoyer</button>
        </div>
      </form>
    </Modal>
  );
}

// ---------- décision de la trésorerie ----------
function DecisionModal({ q, rest, onClose, onDone }) {
  const toast = useToast();
  const [mode, setMode] = useState('accorder');
  const cap = rest == null ? q.amount : Math.min(q.amount, rest);
  const [amount, setAmount] = useState(cap);
  const [pay, setPay] = useState('Espèces');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const send = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await api('POST', `/api/commission-requests/${q.id}/decision`, { decision: mode, amount: +amount, mode: pay, note });
      onDone(r);
    } catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  return (
    <Modal open onClose={onClose} title={`Décision : ${q.title}`} icon={Coins}>
      <form onSubmit={send} className="space-y-4">
        <p className="text-sm text-slate-500">Montant demandé : <strong>{fmt(q.amount)} FCFA</strong>{rest != null && <> · enveloppe restante de la commission : <strong>{fmt(rest)} FCFA</strong></>}</p>
        {rest != null && q.amount > rest && <p className="rounded-xl bg-amber-50 p-3 text-sm font-medium text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">La demande dépasse l’enveloppe restante : vous ne pouvez accorder que {fmt(rest)} FCFA au maximum, sauf revalorisation par le président.</p>}
        <p className="rounded-xl bg-slate-50 p-3 text-sm whitespace-pre-line dark:bg-night-900">{q.motif}</p>
        <Chips items={[['accorder', 'Accorder'], ['preciser', 'Demander des précisions'], ['refuser', 'Refuser']]} value={mode} onChange={setMode} />
        {mode === 'accorder' && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Montant accordé (FCFA)"><input type="number" min="1" max={cap} className="input" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
            <Field label="Mode de paiement"><select className="input" value={pay} onChange={(e) => setPay(e.target.value)}>{FIN_MODES.map((m) => <option key={m}>{m}</option>)}</select></Field>
            <p className="text-xs text-slate-400 sm:col-span-2">La dépense est enregistrée dans Finances. Au-delà du seuil de validation, elle est préparée comme demande à soumettre au président.</p>
          </div>
        )}
        <Field label={mode === 'accorder' ? 'Message à la commission (facultatif)' : 'Message à la commission (obligatoire)'}><textarea className={ta} rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button>
          <button className={mode === 'refuser' ? 'btn btn-danger' : 'btn btn-primary'} disabled={busy || (mode !== 'accorder' && note.trim().length < 5) || (mode === 'accorder' && !(+amount > 0))}>
            {mode === 'accorder' ? 'Accorder' : mode === 'preciser' ? 'Demander des précisions' : 'Refuser'}
          </button>
        </div>
      </form>
    </Modal>
  );
}

const Row = ({ label, children }) => (children ? <div><dt className="text-xs text-slate-500">{label}</dt><dd className="text-sm font-medium whitespace-pre-line">{children}</dd></div> : null);

export default function CommissionDetail({ me, go, cid }) {
  const { D, reload } = useData();
  const toast = useToast();
  const [d, setD] = useState(null);
  const [tab, setTab] = useState('bil');
  const [edit, setEdit] = useState(false);
  const [rf, setRf] = useState(null);
  const [qf, setQf] = useState(null);
  const [docs, setDocs] = useState(null);
  const [dec, setDec] = useState(null);
  const [rev, setRev] = useState(null);
  const [note, setNote] = useState('');
  const [open, setOpen] = useState({});
  const load = useCallback(async () => {
    try { setD(await api('GET', `/api/commissions/${cid}`)); }
    catch (x) { toast(x.message, 'err'); go('com'); }
  }, [cid, toast, go]);
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, 15000);
    return () => clearInterval(t);
  }, [load]);

  if (!d) return <div className="grid place-items-center py-24"><div className="size-8 animate-spin rounded-full border-4 border-brand-500/20 border-t-brand-500" /></div>;
  const { commission: c, reports, requests, perms: P } = d;
  const act = async (fn, okMsg) => {
    try { await fn(); if (okMsg) toast(okMsg); } catch (x) { toast(x.message, 'err'); }
    load(); reload().catch(() => {});
  };
  const activity = (id) => D.activites.find((a) => a.id === id)?.nom || '';
  const post = (url, body) => () => api('POST', url, body);

  return (
    <div className="space-y-6">
      <PageHero icon={Users} title={c.name} subtitle={c.mission || 'Commission du bureau.'}>
        <button className="btn bg-white/15 text-white hover:bg-white/25" onClick={() => go('com')}><ArrowLeft className="size-4" />Commissions</button>
        {P.manage && c.status === 'active' && <button className="btn bg-white text-navy-900 hover:bg-blue-50" onClick={() => setEdit(true)}><Pencil className="size-4" />Modifier</button>}
        {P.manage && <button className="btn bg-white/15 text-white hover:bg-white/25" onClick={() => {
          const off = c.status === 'active';
          if (confirm(off ? 'Dissoudre cette commission ? Les bilans et requêtes restent consultables, et vous pourrez la rouvrir.' : 'Rouvrir cette commission ?')) act(post(`/api/commissions/${c.id}/status`, { status: off ? 'dissoute' : 'active' }), off ? 'Commission dissoute.' : 'Commission rouverte.');
        }}>{c.status === 'active' ? 'Dissoudre' : 'Rouvrir'}</button>}
      </PageHero>
      {c.status !== 'active' && <p className="rounded-2xl bg-slate-100 p-4 text-sm font-medium text-slate-600 dark:bg-night-800 dark:text-slate-300">Cette commission est dissoute : l’historique reste consultable, mais plus rien ne peut être ajouté.</p>}

      <Chips value={tab} onChange={setTab} items={[['bil', 'Bilans d’activité', reports.length], ['req', 'Requêtes de financement', requests.length], ['mem', 'Membres', c.members.length]]} />

      {tab === 'bil' && (
        <div className="space-y-3">
          {P.write && <div className="flex justify-end"><button className="btn btn-primary" onClick={() => setRf({})}><Plus className="size-4" />Nouveau bilan</button></div>}
          {!reports.length && <div className="card"><Empty icon={FileText}>Aucun bilan d’activité pour le moment.</Empty></div>}
          {reports.map((r) => {
            const [st, tn] = RSTATUS[r.status] || [r.status, 'gray'];
            const mayEdit = P.write && ['brouillon', 'a_corriger'].includes(r.status) && (r.created_by === me.username || P.responsable);
            const on = open[r.id];
            return (
              <div key={r.id} className="card p-5">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-base font-extrabold text-slate-900 dark:text-white">{r.title}</p>
                    <p className="text-xs text-slate-500">{r.author} · {ts(r.submitted_at || r.created_at)}{r.period_start || r.period_end ? ` · période ${dfr(r.period_start) || '…'} – ${dfr(r.period_end) || '…'}` : ''}{activity(r.activity_id) ? ` · ${activity(r.activity_id)}` : ''}</p>
                  </div>
                  <Badge value={st} t={tn} />
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button className="btn btn-ghost btn-sm" onClick={() => setOpen({ ...open, [r.id]: !on })}>{on ? 'Masquer le détail' : 'Lire le bilan'}</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => setDocs({ module: 'commissions', refId: r.id, title: `Pièces jointes — ${r.title}`, edit: mayEdit })}><Paperclip className="size-3.5" />Pièces jointes</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => download(`/api/commission-reports/${r.id}/pdf`, 'bilan.pdf').then(() => toast('Bilan téléchargé en PDF.')).catch((x) => toast(x.message, 'err'))}><Printer className="size-3.5" />Imprimer / PDF</button>
                  {mayEdit && <button className="btn btn-ghost btn-sm" onClick={() => setRf(r)}><Pencil className="size-3.5" />Modifier</button>}
                  {mayEdit && <button className="btn btn-primary btn-sm" onClick={() => act(post(`/api/commission-reports/${r.id}/submit`), 'Bilan envoyé au président.')}><Send className="size-3.5" />{r.status === 'a_corriger' ? 'Renvoyer au président' : 'Envoyer au président'}</button>}
                  {mayEdit && r.status === 'brouillon' && <button className="icon-btn hover:!text-red-600" title="Supprimer le brouillon" onClick={() => confirm('Supprimer ce brouillon ?') && act(() => api('DELETE', `/api/commission-reports/${r.id}`), 'Brouillon supprimé.')}><Trash2 className="size-4" /></button>}
                  {P.review && r.status === 'soumis' && <button className="btn btn-primary btn-sm" onClick={() => { setRev(r); setNote(''); }}><Check className="size-3.5" />Lire et décider</button>}
                </div>
                {r.status === 'a_corriger' && <p className="mt-3 rounded-xl bg-violet-50 p-3 text-sm text-violet-900 dark:bg-violet-500/10 dark:text-violet-200"><strong>{r.reviewed_by} demande une correction :</strong> {r.review_note}</p>}
                {on && (
                  <dl className="mt-4 grid gap-3 border-t border-slate-100 pt-4 sm:grid-cols-2 dark:border-night-700">
                    <Row label="Résumé">{r.summary}</Row><Row label="Résultats obtenus">{r.results}</Row>
                    <Row label="Participants">{r.participants ? String(r.participants) : ''}</Row><Row label="Dépenses engagées">{r.spent ? `${fmt(r.spent)} FCFA` : ''}</Row>
                    <Row label="Difficultés rencontrées">{r.difficulties}</Row><Row label="Suite à donner">{r.next_steps}</Row>
                    {r.status === 'pris_en_compte' && <Row label={`Pris en compte par ${r.reviewed_by}`}>{r.review_note || ts(r.reviewed_at)}</Row>}
                  </dl>
                )}
              </div>
            );
          })}
        </div>
      )}

      {tab === 'req' && (
        <div className="space-y-3">
          {P.responsable && <div className="flex justify-end"><button className="btn btn-primary" onClick={() => setQf({})}><Plus className="size-4" />Nouvelle requête</button></div>}
          {c.budget > 0 && (
            <div className="card p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm"><span className="font-bold">Enveloppe budgétaire : {fmt(c.budget)} FCFA</span><span className={c.remaining === 0 ? 'font-bold text-red-600' : 'text-slate-500'}>Reste {fmt(c.remaining)} FCFA</span></div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-night-700"><div className={`h-full rounded-full ${c.remaining === 0 ? 'bg-red-500' : 'bg-brand-500'}`} style={{ width: `${Math.min(100, Math.round((c.committed / c.budget) * 100))}%` }} /></div>
              <p className="mt-1 text-xs text-slate-400">Engagé : {fmt(c.committed)} FCFA (financements accordés ou en validation).</p>
            </div>
          )}
          {!P.responsable && P.write && <p className="text-sm text-slate-500">Seul le responsable de la commission adresse les requêtes à la trésorerie.</p>}
          {!requests.length && <div className="card"><Empty icon={Coins}>Aucune requête de financement.</Empty></div>}
          {requests.map((q) => {
            const [st, tn] = CSTATUS[q.status] || [q.status, 'gray'];
            const mayEdit = P.responsable && ['brouillon', 'a_preciser'].includes(q.status);
            return (
              <div key={q.id} className="card p-5">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-base font-extrabold text-slate-900 dark:text-white">{q.title}</p>
                    <p className="text-xs text-slate-500">{q.author} · {ts(q.submitted_at || q.created_at)}{q.needed_date ? ` · besoin le ${dfr(q.needed_date)}` : ''}{activity(q.activity_id) ? ` · ${activity(q.activity_id)}` : ''}</p>
                  </div>
                  <div className="text-right"><p className="text-lg font-extrabold text-slate-900 dark:text-white">{fmt(q.amount)} FCFA</p><Badge value={st} t={tn} /></div>
                </div>
                <p className="mt-3 text-sm whitespace-pre-line text-slate-600 dark:text-slate-300">{q.motif}</p>
                {q.decision_note && <p className="mt-2 rounded-xl bg-slate-50 p-3 text-sm dark:bg-night-900"><strong>{q.decided_by || 'Trésorerie'} :</strong> {q.decision_note}</p>}
                {q.status === 'accordee' && <p className="mt-2 text-sm font-semibold text-emerald-600">Accordé : {fmt(q.granted)} FCFA{q.granted < q.amount ? ' (en partie)' : ''}</p>}
                <div className="mt-3 flex flex-wrap gap-2">
                  <button className="btn btn-ghost btn-sm" onClick={() => setDocs({ module: 'commissions', refId: q.id, title: `Pièces jointes — ${q.title}`, edit: mayEdit })}><Paperclip className="size-3.5" />Pièces jointes</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => download(`/api/commission-requests/${q.id}/pdf`, 'requete.pdf').then(() => toast('Requête téléchargée en PDF.')).catch((x) => toast(x.message, 'err'))}><Printer className="size-3.5" />Imprimer / PDF</button>
                  {mayEdit && <button className="btn btn-ghost btn-sm" onClick={() => setQf(q)}><Pencil className="size-3.5" />Modifier</button>}
                  {mayEdit && <button className="btn btn-primary btn-sm" onClick={() => act(post(`/api/commission-requests/${q.id}/submit`), 'Requête envoyée à la trésorerie.')}><Send className="size-3.5" />Envoyer à la trésorerie</button>}
                  {P.responsable && q.status === 'brouillon' && <button className="icon-btn hover:!text-red-600" title="Supprimer le brouillon" onClick={() => confirm('Supprimer ce brouillon ?') && act(() => api('DELETE', `/api/commission-requests/${q.id}`), 'Brouillon supprimé.')}><Trash2 className="size-4" /></button>}
                  {P.responsable && ['en_attente', 'a_preciser'].includes(q.status) && <button className="btn btn-ghost btn-sm" onClick={() => confirm('Retirer cette requête ?') && act(post(`/api/commission-requests/${q.id}/withdraw`), 'Requête retirée.')}>Retirer</button>}
                  {P.treasury && q.status === 'en_attente' && <button className="btn btn-primary btn-sm" onClick={() => setDec(q)}><Coins className="size-3.5" />Décider</button>}
                  {me.role === 'tresorier' && q.status === 'en_validation' && q.validation_id && <button className="btn btn-primary btn-sm" onClick={() => go('val', { vid: q.validation_id })}><ShieldCheck className="size-3.5" />Ouvrir la demande de validation</button>}
                  {q.status === 'accordee' && q.finance_id && ['president', 'tresorier'].includes(me.role) && <button className="btn btn-ghost btn-sm" onClick={() => go('finances')}>Voir dans Finances</button>}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {tab === 'mem' && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {!c.members.length && <div className="card sm:col-span-2 xl:col-span-3"><Empty icon={Users}>Aucun membre.</Empty></div>}
          {c.members.map((m) => (
            <div key={m.username} className="card flex items-center gap-3 p-4">
              <span className="grid size-11 place-items-center rounded-full bg-gradient-to-br from-brand-500 to-navy-800 text-lg font-bold text-white">{(m.name || '?')[0]}</span>
              <div className="min-w-0 flex-1"><p className="truncate text-sm font-bold">{m.name}</p><p className="truncate text-xs text-slate-400">@{m.username}</p></div>
              <Badge value={m.role === 'responsable' ? 'Responsable' : 'Membre'} t={m.role === 'responsable' ? 'blue' : 'gray'} />
            </div>
          ))}
        </div>
      )}

      {edit && <CommissionForm initial={c} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); load(); }} />}
      {rf && <ReportForm c={c} r={rf.id ? rf : null} onClose={() => setRf(null)} onSaved={(close = true) => { if (close) setRf(null); load(); }} />}
      {qf && <RequestForm c={c} q={qf.id ? qf : null} onClose={() => setQf(null)} onSaved={(close = true) => { if (close) setQf(null); load(); }} />}
      {docs && <DocsModal module={docs.module} refId={docs.refId} title={docs.title} me={me} canUpload={docs.edit} canDelete={docs.edit || me.role === 'president'} onClose={() => { setDocs(null); load(); }} />}
      {dec && <DecisionModal q={dec} rest={c.remaining} onClose={() => setDec(null)} onDone={(r) => {
        setDec(null);
        if (r.validation_id) { toast('Financement accordé. Joignez le justificatif et soumettez la demande au président.'); go('val', { vid: r.validation_id }); }
        else toast(r.status === 'accordee' ? 'Financement accordé : la dépense est enregistrée dans Finances.' : 'Décision enregistrée : la commission est prévenue.');
        load(); reload().catch(() => {});
      }} />}
      <Modal open={!!rev} onClose={() => setRev(null)} title={`Lire le bilan — ${rev?.title || ''}`} icon={Check}>
        <form onSubmit={(e) => { e.preventDefault(); act(post(`/api/commission-reports/${rev.id}/review`, { note }), 'Bilan pris en compte : la commission est prévenue.'); setRev(null); }} className="space-y-4">
          <Field label="Message à la commission (obligatoire pour demander une correction)"><textarea className={ta} rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="ex. Merci, bon travail. Ou : précisez les dépenses engagées." /></Field>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn btn-ghost" onClick={() => setRev(null)}>Annuler</button>
            <button type="button" className="btn btn-ghost" disabled={note.trim().length < 5} onClick={() => { act(post(`/api/commission-reports/${rev.id}/correction`, { note }), 'Bilan renvoyé pour correction.'); setRev(null); }}>Demander une correction</button>
            <button className="btn btn-primary">Prendre en compte</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

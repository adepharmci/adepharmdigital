import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Printer, Receipt, Search, UserPlus } from 'lucide-react';
import { api } from '../lib/api';
import { FIN_MODES, displayName, fmt, todayStr } from '../lib/config';
import { useData } from '../lib/data';
import ReceiptSheet from './ReceiptSheet';
import { usePrint } from './PrintPortal';
import { Chips, Field, Modal, cx, useToast } from './ui';

const KINDS = [['adhesion', 'Adhésion (nouveau membre)'], ['cotisation', 'Cotisation annuelle'], ['autre', 'Autre paiement']];
const newId = () => (window.crypto?.randomUUID ? window.crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

// Éditeur de reçu : on remplit le formulaire, le reçu se met à jour en direct ; « Émettre » enregistre le paiement, la recette et le numéro.
export default function ReceiptEditor({ me, preset, org, onClose, onIssued }) {
  const { D, gov, logo, reload } = useData();
  const toast = useToast();
  const print = usePrint();
  const feeA = gov?.adhesion_fee ?? 1500, feeC = gov?.cotisation_fee ?? 5000;
  const exo = String(new Date().getFullYear());
  const [kind, setKind] = useState(preset?.kind || 'adhesion');
  const [mode, setMode] = useState(FIN_MODES[0]);
  const [payDate, setPayDate] = useState(todayStr());
  const [notes, setNotes] = useState('');
  const [reference, setReference] = useState('');
  const [mem, setMem] = useState({ nom: '', prenoms: '', promotion: '', telephone: '', fonction: '' });
  const [withCot, setWithCot] = useState(false);
  const [cotAmt, setCotAmt] = useState(feeC);
  const [period, setPeriod] = useState(preset?.period || exo);
  const [memberId, setMemberId] = useState(preset?.memberId || '');
  const [q, setQ] = useState('');
  const [amount, setAmount] = useState('');
  const [other, setOther] = useState({ payer: '', label: '', categorie: '' });
  const [rid] = useState(newId);
  const [issued, setIssued] = useState(null);
  const [dup, setDup] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState(0);
  const myName = displayName(me);

  const m = D.membres.find((x) => x.id === memberId);
  const paid = m ? ((m.exercice || '') === period || (!m.exercice && period === exo) ? +m.paye || 0 : 0) : 0;
  const due = Math.max(0, feeC - paid);
  useEffect(() => { if (kind === 'cotisation' && m) setAmount(String(due)); }, [kind, memberId, period]); // eslint-disable-line react-hooks/exhaustive-deps
  const results = useMemo(() => {
    const s = q.trim().toLowerCase();
    return D.membres.filter((x) => !s || `${x.nom} ${x.prenoms}`.toLowerCase().includes(s)).slice(0, 40);
  }, [D.membres, q]);

  const base = { mode, pay_date: payDate, status: 'valide', issued_by_name: myName, notes, number: '' };
  const payerA = `${mem.nom} ${mem.prenoms}`.trim();
  const previews = useMemo(() => {
    if (kind === 'adhesion') {
      const a = [{ ...base, kind: 'adhesion', payer: payerA, phone: mem.telephone, amount: feeA, label: 'Frais d’adhésion' }];
      if (withCot) a.push({ ...base, kind: 'cotisation', payer: payerA, phone: mem.telephone, amount: +cotAmt || 0, period, label: `Cotisation annuelle ${period}`, due_after: feeC - (+cotAmt || 0) });
      return a;
    }
    if (kind === 'cotisation') return [{ ...base, kind, payer: m ? `${m.nom} ${m.prenoms}`.trim() : '', phone: m?.telephone || '', amount: +amount || 0, period, label: `Cotisation annuelle ${period}`, due_after: m ? due - (+amount || 0) : null }];
    return [{ ...base, kind: 'autre', payer: other.payer, amount: +amount || 0, label: other.label }];
  }, [kind, mode, payDate, notes, mem, withCot, cotAmt, period, m, amount, other, feeA, feeC, due]); // eslint-disable-line react-hooks/exhaustive-deps
  const shown = previews[Math.min(tab, previews.length - 1)];

  const submit = async (confirmDup = false) => {
    setBusy(true);
    try {
      const body = { kind, mode, pay_date: payDate, notes, reference: reference.trim(), request_id: rid };
      if (kind === 'adhesion') Object.assign(body, { amount: feeA, member: mem, with_cotisation: withCot, cotisation_amount: +cotAmt || 0, period, confirm_duplicate: confirmDup });
      else if (kind === 'cotisation') Object.assign(body, { amount: +amount || 0, member_id: memberId, period });
      else Object.assign(body, { amount: +amount || 0, ...other });
      const res = await api('POST', '/api/receipts', body);
      setIssued(res.items); setDup(false);
      toast(res.items.length > 1 ? `${res.items.length} reçus émis.` : `Reçu ${res.items[0].number} émis.`);
      reload().catch(() => {}); onIssued?.(res.items);
    } catch (x) {
      if (x.data?.duplicate) setDup(true); else toast(x.message, 'err');
    }
    setBusy(false);
  };
  const set = (k) => (e) => setMem((s) => ({ ...s, [k]: e.target.value }));

  if (issued) {
    return (
      <Modal open onClose={onClose} title="Reçu émis" icon={CheckCircle2} huge>
        <div className="space-y-5">
          {issued.map((r) => <ReceiptSheet key={r.id} r={r} org={org} logoV={logo} />)}
          <div className="flex flex-wrap justify-end gap-2">
            <button className="btn btn-ghost" onClick={onClose}>Fermer</button>
            <button className="btn btn-primary" onClick={() => print(issued, org, logo)}><Printer className="size-4" />Imprimer / Enregistrer en PDF</button>
          </div>
        </div>
      </Modal>
    );
  }
  const canSend = kind === 'adhesion' ? !!mem.nom.trim() : kind === 'cotisation' ? !!m && due > 0 && +amount > 0 && +amount <= due : !!other.payer.trim() && !!other.label.trim() && +amount > 0;

  return (
    <Modal open onClose={onClose} title="Éditeur de reçu de paiement" icon={Receipt} huge>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,420px)_1fr]">
        <form onSubmit={(e) => { e.preventDefault(); if (canSend) submit(false); }} className="space-y-4">
          <Chips value={kind} onChange={(k) => { setKind(k); setTab(0); setAmount(''); setDup(false); }} items={KINDS} />

          {kind === 'adhesion' && (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Nom *"><input className="input" autoFocus value={mem.nom} onChange={set('nom')} /></Field>
                <Field label="Prénoms"><input className="input" value={mem.prenoms} onChange={set('prenoms')} /></Field>
                <Field label="Promotion"><input className="input" value={mem.promotion} onChange={set('promotion')} /></Field>
                <Field label="Téléphone"><input className="input" value={mem.telephone} onChange={set('telephone')} /></Field>
                <Field label="Fonction" full><input className="input" value={mem.fonction} onChange={set('fonction')} /></Field>
              </div>
              <div className="rounded-2xl bg-brand-50 p-3 text-sm dark:bg-brand-500/10"><b>Frais d’adhésion : {fmt(feeA)} FCFA</b> (montant fixé, versé une seule fois). Le nouveau membre est créé et enregistré <b>Actif</b>.</div>
              <label className="flex cursor-pointer items-start gap-3 rounded-2xl border border-slate-200 p-3 text-sm dark:border-night-700"><input type="checkbox" className="mt-1 size-4 accent-brand-500" checked={withCot} onChange={(e) => { setWithCot(e.target.checked); setTab(0); }} /><span><b>Payer aussi la cotisation annuelle</b><br /><span className="text-xs text-slate-500">Un second reçu sera émis ({fmt(feeC)} FCFA par an).</span></span></label>
              {withCot && <div className="grid gap-3 sm:grid-cols-2"><Field label="Exercice"><input className="input" value={period} onChange={(e) => setPeriod(e.target.value)} /></Field><Field label={`Montant payé (max ${fmt(feeC)})`}><input type="number" min="1" max={feeC} className="input" value={cotAmt} onChange={(e) => setCotAmt(e.target.value)} /></Field></div>}
            </>
          )}

          {kind === 'cotisation' && (
            <>
              <Field label="Membre *">
                <div className="relative mb-2"><Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input className="input pl-10" placeholder="Rechercher un membre…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
                <select className="input" size={5} value={memberId} onChange={(e) => setMemberId(e.target.value)}>{results.map((x) => <option key={x.id} value={x.id}>{x.nom} {x.prenoms}{x.promotion ? ` · ${x.promotion}` : ''}</option>)}</select>
              </Field>
              <Field label="Exercice (année de cotisation)"><input className="input" value={period} onChange={(e) => setPeriod(e.target.value)} /></Field>
              {m && <div className={cx('rounded-2xl p-3 text-sm', due > 0 ? 'bg-amber-50 dark:bg-amber-500/10' : 'bg-emerald-50 dark:bg-emerald-500/10')}>{due > 0 ? <>Déjà payé : <b>{fmt(paid)}</b> / {fmt(feeC)} FCFA · <b>reste dû : {fmt(due)} FCFA</b></> : <b>Ce membre est à jour pour l’exercice {period}.</b>}</div>}
              <Field label="Montant payé (FCFA) *"><input type="number" min="1" max={due || undefined} className="input" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
            </>
          )}

          {kind === 'autre' && (
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Reçu de (nom du payeur) *" full><input className="input" autoFocus value={other.payer} onChange={(e) => setOther({ ...other, payer: e.target.value })} /></Field>
              <Field label="Objet du paiement *" full><input className="input" placeholder="ex. Don pour la journée de solidarité" value={other.label} onChange={(e) => setOther({ ...other, label: e.target.value })} /></Field>
              <Field label="Montant (FCFA) *"><input type="number" min="1" className="input" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
              <Field label="Catégorie (finances)"><input className="input" placeholder="Dons, Événements…" value={other.categorie} onChange={(e) => setOther({ ...other, categorie: e.target.value })} /></Field>
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Date du paiement"><input type="date" className="input" value={payDate} max={todayStr()} onChange={(e) => setPayDate(e.target.value)} /></Field>
            <Field label="Mode de paiement"><select className="input" value={mode} onChange={(e) => setMode(e.target.value)}>{FIN_MODES.map((x) => <option key={x}>{x}</option>)}</select></Field>
            <Field label="Référence de la transaction (facultatif)" full><input className="input" placeholder="N° Mobile Money, de chèque ou de virement" maxLength={60} value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
            <Field label="Observation (facultatif)" full><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
          </div>

          {dup && (
            <div className="rounded-2xl border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-500/40 dark:bg-amber-500/10">
              Un membre portant ce nom existe déjà. Pour une cotisation, utilisez « Cotisation annuelle ».
              <button type="button" className="btn btn-ghost btn-sm mt-2" onClick={() => submit(true)}><UserPlus className="size-3.5" />C’est une autre personne : continuer</button>
            </div>
          )}
          <p className="text-xs text-slate-500">En émettant, le reçu reçoit son numéro, la recette est enregistrée dans les finances et il ne pourra plus être modifié (seulement annulé avec un motif).</p>
          <div className="flex justify-end gap-2"><button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button><button className="btn btn-primary" disabled={busy || !canSend}><Receipt className="size-4" />{busy ? 'Émission…' : previews.length > 1 ? 'Émettre les 2 reçus' : 'Émettre le reçu'}</button></div>
        </form>

        <div className="space-y-3 lg:sticky lg:top-20 lg:self-start">
          <p className="text-xs font-semibold tracking-wider text-slate-400 uppercase">Aperçu en direct</p>
          {previews.length > 1 && <Chips value={String(tab)} onChange={(v) => setTab(+v)} items={previews.map((p, i) => [String(i), i === 0 ? 'Reçu 1 · Adhésion' : 'Reçu 2 · Cotisation'])} />}
          <ReceiptSheet r={shown} org={org} logoV={logo} />
        </div>
      </div>
    </Modal>
  );
}

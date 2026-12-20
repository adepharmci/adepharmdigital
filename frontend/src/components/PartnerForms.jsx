import { useEffect, useMemo, useState } from 'react';
import { Banknote, Clock, FileEdit, Handshake, HandCoins, ImagePlus, MessageSquareText, Plus, Trash2, Undo2 } from 'lucide-react';
import { api, putPartnerPhoto } from '../lib/api';
import { FIN_MODES, fmt, todayStr, ts } from '../lib/config';
import { useData } from '../lib/data';
import { P_STATUS, P_TYPES, SOL, SOL_MANUAL, initials, photoUrl, usePartnerLook } from '../lib/partners';
import { Empty, Field, Modal, useToast } from './ui';

const newId = () => (window.crypto?.randomUUID ? window.crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

// ---------- Fiche partenaire + photo / logo ----------
export function PartnerForm({ partner, photoV, me, onClose, onSaved }) {
  const { add, set } = useData();
  const toast = useToast();
  const [v, setV] = useState({ nom: partner?.nom || '', type: partner?.type || P_TYPES[0], contact: partner?.contact || '', telephone: partner?.telephone || '', email: partner?.email || '', statut: partner?.statut || P_STATUS[0], description: partner?.description || '', site: partner?.site || '', publie: partner?.publie || 'Non' });
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState('');
  const [removed, setRemoved] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!file) { setPreview(''); return undefined; }
    const u = URL.createObjectURL(file); setPreview(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  const current = preview || (!removed && partner && photoV ? photoUrl(partner.id, photoV) : '');
  const accent = usePartnerLook(current, v.nom);
  const pick = (e) => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    if (!/^image\/(png|jpeg|webp)$/.test(f.type)) { toast('Format non pris en charge : PNG, JPG ou WebP.', 'err'); return; }
    if (f.size > 2 * 1024 * 1024) { toast('Image trop lourde : 2 Mo maximum.', 'err'); return; }
    setFile(f); setRemoved(false);
  };
  const submit = async (e) => {
    e.preventDefault();
    if (!v.nom.trim()) return toast('Le nom du partenaire est obligatoire.', 'err');
    setBusy(true);
    try {
      const saved = partner ? await set('partenaires', partner.id, v) : await add('partenaires', v);
      const id = partner ? partner.id : saved.id;
      if (file) await putPartnerPhoto(id, file);
      else if (removed && partner && photoV) await api('DELETE', `/api/partners/${id}/photo`);
      toast(partner ? 'Partenaire modifié.' : 'Partenaire enregistré.');
      onSaved?.(id); onClose();
    } catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  const up = (k) => (e) => setV((s) => ({ ...s, [k]: e.target.value }));
  return (
    <Modal open onClose={onClose} title={partner ? 'Modifier le partenaire' : 'Nouveau partenaire'} icon={Handshake} wide>
      <form onSubmit={submit} className="grid gap-5 sm:grid-cols-[200px_1fr]">
        <div>
          <p className="label">Photo / logo</p>
          <div className="relative overflow-hidden rounded-3xl border border-slate-200 p-4 text-center dark:border-night-700" style={{ background: `linear-gradient(160deg, color-mix(in srgb, ${accent} 18%, transparent), transparent)` }}>
            {current && <div aria-hidden className="absolute inset-0 scale-125 bg-cover bg-center opacity-30 blur-xl" style={{ backgroundImage: `url(${current})` }} />}
            <span className="relative mx-auto grid size-28 place-items-center overflow-hidden rounded-3xl bg-white shadow-lg ring-4" style={{ '--tw-ring-color': accent }}>
              {current ? <img src={current} alt="" className="size-full object-contain p-1" /> : <span className="text-3xl font-extrabold" style={{ color: accent }}>{initials(v.nom)}</span>}
            </span>
          </div>
          <div className="mt-3 flex flex-col gap-2">
            <label className="btn btn-ghost btn-sm cursor-pointer"><ImagePlus className="size-3.5" />{current ? 'Remplacer' : 'Importer une image'}<input type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={pick} /></label>
            {current && <button type="button" className="btn btn-danger btn-sm" onClick={() => { setFile(null); setRemoved(true); }}><Trash2 className="size-3.5" />Supprimer la photo</button>}
            <p className="text-[11px] text-slate-400">PNG, JPG ou WebP · 2 Mo max. Carré ou logo sur fond transparent de préférence.</p>
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Partenaire / organisation *" full><input className="input" autoFocus value={v.nom} onChange={up('nom')} /></Field>
          <Field label="Type"><select className="input" value={v.type} onChange={up('type')}>{P_TYPES.map((o) => <option key={o}>{o}</option>)}</select></Field>
          <Field label="Statut"><select className="input" value={v.statut} onChange={up('statut')}>{P_STATUS.map((o) => <option key={o}>{o}</option>)}</select></Field>
          <Field label="Personne à contacter"><input className="input" value={v.contact} onChange={up('contact')} /></Field>
          <Field label="Téléphone"><input className="input" value={v.telephone} onChange={up('telephone')} /></Field>
          <Field label="Email" full><input className="input" type="email" value={v.email} onChange={up('email')} /></Field>
          <div className="border-t border-slate-100 pt-3 sm:col-span-2 dark:border-night-700"><p className="label">Affichage sur le site web</p><p className="text-xs text-slate-400">Seuls le nom, le type, la présentation, le site et le logo sont publics, jamais le contact, le téléphone, l’e-mail ni les montants. Le partenaire doit aussi être « Actif ».</p></div>
          <Field label="Présentation publique" full><textarea className="input min-h-20" rows={3} maxLength={1000} placeholder="En une ou deux phrases : qui est ce partenaire et comment il nous aide." value={v.description} onChange={up('description')} /></Field>
          <Field label="Site web (https, facultatif)"><input className="input" placeholder="https://" value={v.site} onChange={up('site')} /></Field>
          {me?.role === 'president'
            ? <Field label="Publié sur le site"><select className="input" value={v.publie} onChange={up('publie')}><option>Non</option><option>Oui</option></select></Field>
            : <p className="self-end pb-2 text-xs text-slate-400">{v.publie === 'Oui' ? 'Publié sur le site. Modifier la présentation ou le logo le retire jusqu’à validation du président.' : 'Seul le président publie un partenaire sur le site.'}</p>}
          <div className="flex justify-end gap-2 pt-1 sm:col-span-2"><button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button><button className="btn btn-primary" disabled={busy}>{partner ? 'Mettre à jour' : 'Enregistrer'}</button></div>
        </div>
      </form>
    </Modal>
  );
}

// ---------- Sollicitation : envoi, réponse, promesse ----------
export function SolicitationForm({ partners, partnerId, sol, onClose, onSaved }) {
  const toast = useToast();
  const [v, setV] = useState({
    partner_id: partnerId || sol?.partner_id || '', sent_date: sol?.sent_date || todayStr(), motif: sol?.motif || '', amount_requested: sol?.amount_requested || '',
    status: sol?.status || 'en_attente', amount_promised: sol?.amount_promised || '', response_note: sol?.response_note || '',
  });
  const [busy, setBusy] = useState(false);
  const auto = sol && ['partielle', 'payee'].includes(sol.status);
  const up = (k) => (e) => setV((s) => ({ ...s, [k]: e.target.value }));
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const body = { ...v, amount_requested: +v.amount_requested || 0, amount_promised: +v.amount_promised || 0 };
      if (auto) delete body.status;
      if (sol) await api('PUT', `/api/solicitations/${sol.id}`, body); else await api('POST', '/api/solicitations', body);
      toast(sol ? 'Sollicitation mise à jour.' : 'Sollicitation enregistrée.'); onSaved?.(); onClose();
    } catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  return (
    <Modal open onClose={onClose} title={sol ? 'Réponse et suivi de la sollicitation' : 'Nouvelle sollicitation'} icon={HandCoins} wide>
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        {!partnerId && !sol && <Field label="Partenaire sollicité *" full><select className="input" value={v.partner_id} onChange={up('partner_id')}><option value="">— Choisir —</option>{partners.map((p) => <option key={p.id} value={p.id}>{p.nom}</option>)}</select></Field>}
        <Field label="Date d’envoi"><input type="date" className="input" max={todayStr()} value={v.sent_date} onChange={up('sent_date')} /></Field>
        <Field label="Montant sollicité (FCFA) *"><input type="number" min="1" className="input" value={v.amount_requested} onChange={up('amount_requested')} /></Field>
        <Field label="Motif de la sollicitation *" full><input className="input" placeholder="ex. Financement de la journée de solidarité" value={v.motif} onChange={up('motif')} /></Field>
        <Field label="Réponse du partenaire">
          {auto ? <input className="input" disabled value={SOL[sol.status][0] + ' (suit les paiements)'} /> : <select className="input" value={v.status} onChange={up('status')}>{SOL_MANUAL.map((k) => <option key={k} value={k}>{SOL[k][0]}</option>)}</select>}
        </Field>
        <Field label="Montant promis (FCFA)"><input type="number" min="0" className="input" value={v.amount_promised} onChange={up('amount_promised')} /></Field>
        <Field label="Remarque / réponse du partenaire" full><textarea className="input" rows={2} value={v.response_note} onChange={up('response_note')} /></Field>
        <p className="rounded-2xl bg-slate-50 p-3 text-xs text-slate-500 sm:col-span-2 dark:bg-night-900">Une promesse n’est <b>jamais</b> comptée comme recette : seules les contributions effectivement encaissées par la trésorerie alimentent les finances.</p>
        <div className="flex justify-end gap-2 sm:col-span-2"><button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button><button className="btn btn-primary" disabled={busy || !v.partner_id}>{sol ? 'Enregistrer' : 'Enregistrer la sollicitation'}</button></div>
      </form>
    </Modal>
  );
}

// ---------- Encaissement d'une contribution (tranche) / correction ----------
export function ContributionForm({ partners, sols, partnerId, sol, contribution, onClose, onSaved }) {
  const { D, reload } = useData();
  const toast = useToast();
  const [rid] = useState(newId);
  const [v, setV] = useState({
    partner_id: partnerId || contribution?.partner_id || sol?.partner_id || '', solicitation_id: contribution?.solicitation_id || sol?.id || '',
    amount: contribution?.amount || '', received_date: contribution?.received_date || todayStr(), mode: contribution?.mode || FIN_MODES[0],
    motif: contribution?.motif || sol?.motif || '', notes: contribution?.notes || '', reason: '',
    reference: contribution ? (D.finances.find((f) => f._contrib === contribution.id)?.reference || '') : '', // en correction : la référence de l’écriture actuelle
  });
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(null);
  const open = useMemo(() => sols.filter((s) => s.partner_id === v.partner_id && s.status !== 'refusee'), [sols, v.partner_id]);
  const cur = sols.find((s) => s.id === v.solicitation_id);
  const remaining = cur ? Math.max(0, (cur.amount_promised || cur.amount_requested) - cur.collected + (contribution && contribution.solicitation_id === cur.id ? contribution.amount : 0)) : null;
  const up = (k) => (e) => setV((s) => ({ ...s, [k]: e.target.value }));
  const pickSol = (e) => {
    const id = e.target.value, s = sols.find((x) => x.id === id);
    setV((x) => ({ ...x, solicitation_id: id, motif: x.motif || s?.motif || '' }));
  };
  const submit = async (confirmOver = false) => {
    setBusy(true);
    try {
      const body = { ...v, amount: +v.amount || 0, solicitation_id: v.solicitation_id || null, request_id: rid, confirm_over: confirmOver };
      if (contribution) await api('PUT', `/api/contributions/${contribution.id}`, body); else await api('POST', '/api/contributions', body);
      toast(contribution ? 'Contribution corrigée (l’ancienne reste dans l’historique).' : 'Contribution encaissée et enregistrée dans les finances.');
      reload().catch(() => {}); onSaved?.(); onClose();
    } catch (x) {
      if (x.data?.over) setOver(x.message); else toast(x.message, 'err');
    }
    setBusy(false);
  };
  const ok = v.partner_id && +v.amount > 0 && v.motif.trim().length >= 3 && (!contribution || v.reason.trim().length >= 5);
  return (
    <Modal open onClose={onClose} title={contribution ? `Corriger la contribution ${contribution.number}` : 'Encaisser une contribution'} icon={Banknote} wide>
      <form onSubmit={(e) => { e.preventDefault(); if (ok) submit(false); }} className="grid gap-4 sm:grid-cols-2">
        {!partnerId && !contribution && !sol && <Field label="Partenaire *" full><select className="input" value={v.partner_id} onChange={(e) => setV({ ...v, partner_id: e.target.value, solicitation_id: '' })}><option value="">— Choisir —</option>{partners.map((p) => <option key={p.id} value={p.id}>{p.nom}</option>)}</select></Field>}
        {!contribution && (
          <Field label="Sollicitation concernée" full>
            <select className="input" value={v.solicitation_id} onChange={pickSol}><option value="">Contribution spontanée (sans sollicitation)</option>{open.map((s) => <option key={s.id} value={s.id}>{s.motif} · {fmt(s.amount_promised || s.amount_requested)} FCFA · {SOL[s.status][0]}</option>)}</select>
            {cur && <p className="mt-1.5 text-xs text-slate-500">Encaissé : <b>{fmt(cur.collected)}</b> / {fmt(cur.amount_promised || cur.amount_requested)} FCFA · reste à encaisser : <b>{fmt(remaining)} FCFA</b></p>}
          </Field>
        )}
        <Field label="Montant réellement reçu (FCFA) *"><input type="number" min="1" className="input" autoFocus value={v.amount} onChange={up('amount')} /></Field>
        <Field label="Date de réception"><input type="date" className="input" max={todayStr()} value={v.received_date} onChange={up('received_date')} /></Field>
        <Field label="Mode de paiement"><select className="input" value={v.mode} onChange={up('mode')}>{FIN_MODES.map((m) => <option key={m}>{m}</option>)}</select></Field>
        <Field label="Motif de la contribution *"><input className="input" value={v.motif} onChange={up('motif')} /></Field>
        <Field label="Référence de la transaction (facultatif)" full><input className="input" placeholder="N° Mobile Money, de chèque ou de virement" maxLength={60} value={v.reference} onChange={up('reference')} /></Field>
        <Field label="Observation" full><input className="input" value={v.notes} onChange={up('notes')} /></Field>
        {contribution && <Field label="Motif de la correction * (conservé dans l’historique)" full><input className="input" value={v.reason} onChange={up('reason')} /></Field>}
        {over && (
          <div className="rounded-2xl border border-amber-300 bg-amber-50 p-3 text-sm sm:col-span-2 dark:border-amber-500/40 dark:bg-amber-500/10">{over}
            <button type="button" className="btn btn-ghost btn-sm mt-2" onClick={() => submit(true)}>Confirmer : contribution supplémentaire</button>
          </div>
        )}
        <p className="rounded-2xl bg-slate-50 p-3 text-xs text-slate-500 sm:col-span-2 dark:bg-night-900">Le montant sera enregistré <b>automatiquement</b> dans les finances (recette, catégorie « Contributions partenaires »), avec la référence du partenaire et de la sollicitation. Une contribution n’est jamais effacée : elle s’annule ou se corrige avec un motif.</p>
        <div className="flex justify-end gap-2 sm:col-span-2"><button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button><button className="btn btn-primary" disabled={busy || !ok}><Banknote className="size-4" />{contribution ? 'Enregistrer la correction' : 'Encaisser'}</button></div>
      </form>
    </Modal>
  );
}

// ---------- Annulation d'une contribution ----------
export function CancelContribution({ c, onClose, onDone }) {
  const { reload } = useData();
  const toast = useToast();
  const [reason, setReason] = useState('');
  const go = async (e) => {
    e.preventDefault();
    try { await api('POST', `/api/contributions/${c.id}/cancel`, { reason }); toast('Contribution annulée : la recette liée est retirée des finances.'); reload().catch(() => {}); onDone?.(); onClose(); }
    catch (x) { toast(x.message, 'err'); }
  };
  return (
    <Modal open onClose={onClose} title={`Annuler la contribution ${c.number}`} icon={Undo2}>
      <form onSubmit={go} className="space-y-4">
        <p className="text-sm text-slate-500">La contribution de <b>{fmt(c.amount)} FCFA</b> reste dans l’historique (statut annulé). La recette correspondante est retirée des finances et le président est informé.</p>
        <Field label="Motif de l’annulation *"><textarea className="input" rows={3} autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <div className="flex justify-end gap-2"><button type="button" className="btn btn-ghost" onClick={onClose}>Retour</button><button className="btn btn-danger" disabled={reason.trim().length < 5}>Confirmer l’annulation</button></div>
      </form>
    </Modal>
  );
}

// ---------- Historique détaillé (sollicitations, réponses, paiements) ----------
const KIND_ICON = { creation: [Plus, 'bg-blue-500'], statut: [Clock, 'bg-amber-500'], reponse: [MessageSquareText, 'bg-violet-500'], promesse: [Handshake, 'bg-violet-500'], modification: [FileEdit, 'bg-slate-500'], paiement: [Banknote, 'bg-emerald-500'], annulation_paiement: [Undo2, 'bg-red-500'] };
export function HistoryModal({ partnerId, solId, title, onClose }) {
  const [ev, setEv] = useState(null);
  useEffect(() => { api('GET', `/api/partners/${partnerId}/history`).then((o) => setEv(o.events)).catch(() => setEv([])); }, [partnerId]);
  const list = (ev || []).filter((e) => !solId || e.solicitation_id === solId);
  return (
    <Modal open onClose={onClose} title={title || 'Historique'} icon={Clock} wide>
      {ev === null && <p className="py-6 text-center text-sm text-slate-400">Chargement…</p>}
      {ev && !list.length && <Empty icon={Clock}>Aucun événement enregistré.</Empty>}
      <ol className="relative space-y-4 before:absolute before:top-2 before:bottom-2 before:left-[17px] before:w-px before:bg-slate-200 dark:before:bg-night-700">
        {list.map((e) => { const [Icon, bg] = KIND_ICON[e.kind] || KIND_ICON.modification; return (
          <li key={e.id} className="relative flex gap-3">
            <span className={`z-10 grid size-9 shrink-0 place-items-center rounded-full text-white ring-4 ring-white dark:ring-night-800 ${bg}`}><Icon className="size-4" /></span>
            <div className="min-w-0 pb-1"><p className="text-sm font-semibold text-slate-900 dark:text-white">{e.detail}</p><p className="text-xs text-slate-500">{ts(e.at)} · {e.by_name}</p></div>
          </li>); })}
      </ol>
    </Modal>
  );
}

// Fenêtres du module, regroupées pour la liste et la fiche : form = { type, ...props }
export function PartnerModals({ form, setForm, partners, sols, photos, me, onChanged }) {
  if (!form) return null;
  const close = () => setForm(null);
  if (form.type === 'partner') return <PartnerForm partner={form.partner} photoV={form.partner && photos[form.partner.id]} me={me} onClose={close} onSaved={onChanged} />;
  if (form.type === 'sol') return <SolicitationForm partners={partners} partnerId={form.partnerId} sol={form.sol} onClose={close} onSaved={onChanged} />;
  if (form.type === 'ctb') return <ContributionForm partners={partners} sols={sols} partnerId={form.partnerId} sol={form.sol} contribution={form.contribution} onClose={close} onSaved={onChanged} />;
  if (form.type === 'cancel') return <CancelContribution c={form.c} onClose={close} onDone={onChanged} />;
  if (form.type === 'hist') return <HistoryModal partnerId={form.partnerId} solId={form.solId} title={form.title} onClose={close} />;
  return null;
}

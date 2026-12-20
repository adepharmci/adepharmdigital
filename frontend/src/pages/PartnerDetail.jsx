import { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { ArrowLeft, Banknote, Clock, Coins, HandCoins, Handshake, Mail, Pencil, Phone, PiggyBank, Plus, Send, Target, Trash2, Undo2, User } from 'lucide-react';
import { dfr, fmt, ts } from '../lib/config';
import { useData } from '../lib/data';
import { SOL, computeStats, initials, photoUrl, usePartnerLook } from '../lib/partners';
import { usePartnerOverview } from '../lib/usePartnerOverview';
import { PartnerModals } from '../components/PartnerForms';
import { Badge, Empty, Progress, StatCard, cx, useToast } from '../components/ui';

// Fiche d'un partenaire : son image sert de décor, sa couleur dominante d'identité
export default function PartnerDetail({ pid, me, go }) {
  const { D, del } = useData();
  const toast = useToast();
  const [o, reload] = usePartnerOverview();
  const [form, setForm] = useState(null);
  const p = D.partenaires.find((x) => x.id === pid);
  const v = o?.photos?.[pid];
  const src = v ? photoUrl(pid, v) : '';
  const accent = usePartnerLook(src, p?.nom || '');
  const sols = useMemo(() => (o?.solicitations || []).filter((s) => s.partner_id === pid), [o, pid]);
  const ctbs = useMemo(() => (o?.contributions || []).filter((c) => c.partner_id === pid), [o, pid]);
  const st = useMemo(() => computeStats(p ? [p] : [], sols, ctbs), [p, sols, ctbs]);
  if (!p) return <div className="card p-8"><Empty icon={Handshake}>Partenaire introuvable (supprimé ?).</Empty><div className="text-center"><button className="btn btn-ghost" onClick={() => go('partenaires')}>← Tous les partenaires</button></div></div>;

  const s = st.per[pid];
  const can = me.role !== 'lecteur', collect = !!o?.can_collect && !!me.finance_write;
  const legacy = D.transactions.filter((t) => t.partenaire === pid);
  const target = s.promised || s.requested;
  const remove = async () => {
    if (!confirm('Supprimer ce partenaire, sa photo et ses sollicitations ?')) return;
    try { await del('partenaires', pid); toast('Partenaire supprimé.'); go('partenaires'); } catch (x) { toast(x.message, 'err'); }
  };

  return (
    <div className="relative isolate space-y-6">
      {src && <div aria-hidden className="pointer-events-none absolute -inset-x-6 -top-28 -z-10 h-[520px] bg-cover bg-center opacity-30 blur-3xl dark:opacity-20" style={{ backgroundImage: `url(${src})`, WebkitMaskImage: 'linear-gradient(to bottom, #000 30%, transparent)', maskImage: 'linear-gradient(to bottom, #000 30%, transparent)' }} />}
      <div aria-hidden className="pointer-events-none absolute -inset-x-6 -top-28 -z-10 h-[520px]" style={{ background: `radial-gradient(60rem 22rem at 20% 0%, color-mix(in srgb, ${accent} 22%, transparent), transparent 70%)` }} />

      <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="relative overflow-hidden rounded-3xl p-6 text-white shadow-xl sm:p-8" style={{ background: `linear-gradient(120deg, color-mix(in srgb, ${accent} 85%, #040e2e), color-mix(in srgb, ${accent} 45%, #071a45))` }}>
        {src && <div aria-hidden className="absolute inset-0 scale-125 bg-cover bg-center opacity-25 blur-2xl" style={{ backgroundImage: `url(${src})` }} />}
        <div className="relative flex flex-wrap items-center gap-5">
          <span className="grid size-24 shrink-0 place-items-center overflow-hidden rounded-3xl bg-white shadow-2xl ring-4 ring-white/40">
            {src ? <img src={src} alt={p.nom} className="size-full object-contain p-1.5" /> : <span className="text-4xl font-extrabold" style={{ color: accent }}>{initials(p.nom)}</span>}
          </span>
          <div className="min-w-0 flex-1">
            <h1 className="text-3xl font-extrabold tracking-tight">{p.nom}</h1>
            <p className="mt-1 text-sm text-white/80">{p.type}</p>
            <div className="mt-2 flex flex-wrap items-center gap-3 text-sm text-white/90">
              <Badge value={p.statut} />
              {p.contact && <span className="flex items-center gap-1.5"><User className="size-4" />{p.contact}</span>}
              {p.telephone && <span className="flex items-center gap-1.5"><Phone className="size-4" />{p.telephone}</span>}
              {p.email && <span className="flex items-center gap-1.5"><Mail className="size-4" />{p.email}</span>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={() => go('partenaires')}><ArrowLeft className="size-4" />Partenaires</button>
            {can && <button className="btn bg-white text-slate-800 shadow-lg hover:bg-slate-50" onClick={() => setForm({ type: 'partner', partner: p })}><Pencil className="size-4" />Modifier / photo</button>}
          </div>
        </div>
      </motion.div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={HandCoins} color="orange" label="Sollicité" value={<>{fmt(s.requested)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub={`${s.n} sollicitation${s.n > 1 ? 's' : ''}`} />
        <StatCard delay={0.05} icon={Coins} color="purple" label="Promis" value={<>{fmt(s.promised)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub="non compté en recettes" />
        <StatCard delay={0.1} icon={PiggyBank} color="green" label="Encaissé" value={<>{fmt(s.collected)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub="versé aux finances" />
        <StatCard delay={0.15} icon={Target} color="blue" label="Reste à encaisser" value={<>{fmt(Math.max(0, target - s.collected))} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub={target ? `${Math.round((s.collected / target) * 100)} % réalisé` : '—'} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {can && <button className="btn btn-primary" onClick={() => setForm({ type: 'sol', partnerId: pid })}><Send className="size-4" />Nouvelle sollicitation</button>}
        {collect && <button className="btn btn-ghost" onClick={() => setForm({ type: 'ctb', partnerId: pid })}><Banknote className="size-4" />Encaisser une contribution</button>}
        <button className="btn btn-ghost" onClick={() => setForm({ type: 'hist', partnerId: pid, title: `Historique — ${p.nom}` })}><Clock className="size-4" />Historique complet</button>
        {me.role === 'president' && !ctbs.length && <button className="btn btn-danger ml-auto" onClick={remove}><Trash2 className="size-4" />Supprimer</button>}
      </div>

      <section>
        <h2 className="mb-3 text-lg font-bold text-slate-900 dark:text-white">Sollicitations et engagements</h2>
        <div className="grid gap-4 lg:grid-cols-2">
          {sols.map((x) => { const [l, tone] = SOL[x.status]; const t = x.amount_promised || x.amount_requested; return (
            <motion.article key={x.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="card relative overflow-hidden p-5">
              <div aria-hidden className="absolute inset-y-0 left-0 w-1.5" style={{ background: accent }} />
              <div className="flex flex-wrap items-start justify-between gap-2"><div className="min-w-0"><h3 className="font-bold text-slate-900 dark:text-white">{x.motif}</h3><p className="text-xs text-slate-500">Envoyée le {dfr(x.sent_date)}{x.response_date ? ` · réponse le ${dfr(x.response_date)}` : ''}</p></div><Badge value={l} t={tone} /></div>
              <dl className="mt-3 grid grid-cols-3 gap-2 text-center text-sm">
                <div className="rounded-2xl bg-slate-50 p-2 dark:bg-night-900"><dt className="text-[10px] font-semibold text-slate-500 uppercase">Sollicité</dt><dd className="font-extrabold">{fmt(x.amount_requested)}</dd></div>
                <div className="rounded-2xl bg-slate-50 p-2 dark:bg-night-900"><dt className="text-[10px] font-semibold text-slate-500 uppercase">Promis</dt><dd className="font-extrabold">{x.amount_promised ? fmt(x.amount_promised) : '—'}</dd></div>
                <div className="rounded-2xl bg-emerald-50 p-2 dark:bg-emerald-500/10"><dt className="text-[10px] font-semibold text-emerald-700 uppercase">Encaissé</dt><dd className="font-extrabold text-emerald-700 dark:text-emerald-300">{fmt(x.collected)}</dd></div>
              </dl>
              <div className="mt-3"><Progress value={(x.collected / t) * 100} color={accent} /></div>
              {x.response_note && <p className="mt-2 rounded-xl bg-slate-50 p-2 text-xs text-slate-600 dark:bg-night-900 dark:text-slate-300">« {x.response_note} »</p>}
              <div className="mt-3 flex flex-wrap justify-end gap-1">
                {can && <button className="btn btn-ghost btn-sm" onClick={() => setForm({ type: 'sol', sol: x, partnerId: pid })}><Pencil className="size-3.5" />Réponse / promesse</button>}
                {collect && x.status !== 'refusee' && <button className="btn btn-primary btn-sm" onClick={() => setForm({ type: 'ctb', sol: x, partnerId: pid })}><Banknote className="size-3.5" />Encaisser une tranche</button>}
                <button className="btn btn-ghost btn-sm" onClick={() => setForm({ type: 'hist', partnerId: pid, solId: x.id, title: x.motif })}><Clock className="size-3.5" />Historique</button>
              </div>
            </motion.article>); })}
        </div>
        {o && !sols.length && <div className="card"><Empty icon={Send}>Aucune sollicitation adressée à ce partenaire.</Empty></div>}
      </section>

      <section className="card scroll-thin overflow-x-auto">
        <h2 className="px-5 pt-5 text-lg font-bold text-slate-900 dark:text-white">Contributions de ce partenaire</h2>
        <table className="mt-2 w-full min-w-max">
          <thead><tr><th className="th">Référence</th><th className="th">Reçue le</th><th className="th">Motif</th><th className="th">Mode</th><th className="th">Montant (FCFA)</th><th className="th">Statut</th><th className="th" /></tr></thead>
          <tbody>
            {ctbs.map((c) => (
              <tr key={c.id} className={cx('tr', c.status === 'annule' && 'opacity-60')}>
                <td className="td font-bold">{c.number}</td><td className="td">{dfr(c.received_date)}</td><td className="td">{c.motif}</td><td className="td">{c.mode}</td>
                <td className="td font-bold text-emerald-600">{c.status === 'annule' ? <s>{fmt(c.amount)}</s> : '+' + fmt(c.amount)}</td>
                <td className="td">{c.status === 'annule' ? <span title={c.cancel_reason}><Badge value="Annulée" t="red" /></span> : <Badge value="Encaissée" t="green" />}<span className="block text-[10px] text-slate-400">{c.recorded_by_name} · {ts(c.recorded_at)}</span></td>
                <td className="td"><div className="flex justify-end gap-1">
                  {collect && c.status === 'valide' && <button className="icon-btn" title="Corriger" onClick={() => setForm({ type: 'ctb', contribution: c, partnerId: pid })}><Pencil className="size-4" /></button>}
                  {collect && c.status === 'valide' && <button className="icon-btn hover:!text-red-600" title="Annuler" onClick={() => setForm({ type: 'cancel', c })}><Undo2 className="size-4" /></button>}
                </div></td>
              </tr>
            ))}
          </tbody>
        </table>
        {o && !ctbs.length && <Empty icon={Banknote}>Aucune contribution encaissée pour le moment.</Empty>}
      </section>

      {legacy.length > 0 && (
        <section className="card scroll-thin overflow-x-auto">
          <h2 className="px-5 pt-5 text-lg font-bold text-slate-900 dark:text-white">Anciens mouvements <span className="text-xs font-normal text-slate-500">(avant la liaison aux finances, consultation seule)</span></h2>
          <table className="mt-2 w-full min-w-max"><thead><tr><th className="th">Date</th><th className="th">Type</th><th className="th">Montant</th><th className="th">Libellé</th></tr></thead>
            <tbody>{legacy.map((t) => <tr key={t.id} className="tr"><td className="td">{dfr(t.date)}</td><td className="td">{t.type}</td><td className="td">{fmt(t.montant)}</td><td className="td">{t.libelle}</td></tr>)}</tbody></table>
        </section>
      )}

      <PartnerModals form={form} setForm={setForm} partners={D.partenaires} sols={o?.solicitations || []} photos={o?.photos || {}} me={me} onChanged={reload} />
    </div>
  );
}

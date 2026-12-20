import { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Banknote, CheckCircle2, Clock, Coins, Globe, HandCoins, Handshake, Pencil, PiggyBank, Plus, Search, Send, Trash2, Undo2, XCircle } from 'lucide-react';
import { api } from '../lib/api';
import { dfr, fmt, ts } from '../lib/config';
import { useData } from '../lib/data';
import { P_STATUS, SOL, computeStats, initials, photoUrl, usePartnerLook } from '../lib/partners';
import { useTheme } from '../lib/theme';
import { usePartnerOverview } from '../lib/usePartnerOverview';
import { PAGES } from '../components/icons';
import { PartnerModals } from '../components/PartnerForms';
import { Badge, Chips, Empty, PageHero, Progress, StatCard, cx, useToast } from '../components/ui';

const PIE = { en_attente: '#94a3b8', acceptee: '#1f6feb', refusee: '#e5484d', engagement: '#7c4dff', partielle: '#f59e0b', payee: '#12c48b' };

export function Avatar({ p, v, size = 'size-14' }) {
  const src = v ? photoUrl(p.id, v) : '';
  const accent = usePartnerLook(src, p.nom);
  return (
    <span className={cx('grid shrink-0 place-items-center overflow-hidden rounded-2xl bg-white shadow-md ring-2', size)} style={{ '--tw-ring-color': accent }}>
      {src ? <img src={src} alt="" className="size-full object-contain p-0.5" /> : <span className="text-lg font-extrabold" style={{ color: accent }}>{initials(p.nom)}</span>}
    </span>
  );
}

// Carte partenaire : sa photo / son logo sert de fond, sa couleur dominante donne son identité
function PartnerCard({ p, v, s, i, onOpen }) {
  const src = v ? photoUrl(p.id, v) : '';
  const accent = usePartnerLook(src, p.nom);
  const target = s.promised || s.requested;
  return (
    <motion.article initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i, 10) * 0.04 }} whileHover={{ y: -4 }} onClick={() => onOpen(p.id)}
      className="card group relative cursor-pointer overflow-hidden">
      {src && <div aria-hidden className="absolute inset-0 scale-125 bg-cover bg-center opacity-30 blur-2xl transition duration-500 group-hover:opacity-45 dark:opacity-20" style={{ backgroundImage: `url(${src})` }} />}
      <div aria-hidden className="absolute inset-0" style={{ background: `linear-gradient(135deg, color-mix(in srgb, ${accent} 20%, transparent), transparent 60%)` }} />
      <div aria-hidden className="absolute inset-x-0 top-0 h-1.5" style={{ background: accent }} />
      <div className="relative p-5 pt-6">
        <div className="flex items-center gap-4">
          <Avatar p={p} v={v} size="size-16" />
          <div className="min-w-0"><h3 className="truncate text-lg font-extrabold text-slate-900 dark:text-white">{p.nom}</h3><p className="truncate text-xs font-semibold text-slate-500">{p.type}{p.contact ? ` · ${p.contact}` : ''}</p><div className="mt-1.5 flex flex-wrap items-center gap-1.5"><Badge value={p.statut} />{p.publie === 'Oui' && <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-bold text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300" title="Affiché sur le site web"><Globe className="size-3" />Sur le site</span>}</div></div>
        </div>
        <dl className="mt-5 grid grid-cols-3 gap-2 text-center">
          {[['Sollicité', s.requested], ['Promis', s.promised], ['Encaissé', s.collected]].map(([l, n], k) => (
            <div key={l} className="rounded-2xl bg-white/70 p-2 backdrop-blur dark:bg-night-900/60"><dt className="text-[10px] font-semibold tracking-wider text-slate-500 uppercase">{l}</dt><dd className="text-sm font-extrabold" style={k === 2 ? { color: accent } : undefined}>{fmt(n)}</dd></div>
          ))}
        </dl>
        <div className="mt-3"><Progress value={target ? (s.collected / target) * 100 : 0} color={accent} /></div>
        <p className="mt-2 text-[11px] text-slate-500">{s.n} sollicitation{s.n > 1 ? 's' : ''}{s.accepted ? ` · ${s.accepted} acceptée${s.accepted > 1 ? 's' : ''}` : ''}{s.refused ? ` · ${s.refused} refusée${s.refused > 1 ? 's' : ''}` : ''}</p>
      </div>
    </motion.article>
  );
}

export default function Partners({ me, go, q: q0 = '' }) {
  const { D } = useData();
  const { dark } = useTheme();
  const toast = useToast();
  const [o, reload] = usePartnerOverview();
  const sols = o?.solicitations || [], ctbs = o?.contributions || [], photos = o?.photos || {};
  const st = useMemo(() => computeStats(D.partenaires, sols, ctbs), [D.partenaires, sols, ctbs]);
  const can = me.role !== 'lecteur', collect = !!o?.can_collect && !!me.finance_write;
  const [tab, setTab] = useState('cards');
  const [q, setQ] = useState(q0);
  const [pf, setPf] = useState('');
  const [sf, setSf] = useState('');
  const [form, setForm] = useState(null);
  const byId = useMemo(() => Object.fromEntries(D.partenaires.map((p) => [p.id, p])), [D.partenaires]);
  const nameOf = (id) => byId[id]?.nom || '—';
  const axis = dark ? '#94a3b8' : '#64748b', grid = dark ? '#1c2a4a' : '#e8eef8';
  const tip = { borderRadius: 14, border: 'none', boxShadow: '0 10px 30px rgba(0,0,0,.18)', background: dark ? '#111c36' : '#fff', color: dark ? '#e2e8f0' : '#0f172a' };

  const cards = D.partenaires.filter((p) => (!pf || p.statut === pf) && (!q || JSON.stringify(p).toLowerCase().includes(q.toLowerCase())));
  const solRows = sols.filter((s) => (!sf || s.status === sf) && (!q || `${nameOf(s.partner_id)} ${s.motif}`.toLowerCase().includes(q.toLowerCase())));
  const ctbRows = ctbs.filter((c) => !q || `${nameOf(c.partner_id)} ${c.motif} ${c.number}`.toLowerCase().includes(q.toLowerCase()));
  const bars = D.partenaires.map((p) => ({ name: p.nom.length > 14 ? p.nom.slice(0, 13) + '…' : p.nom, Sollicité: st.per[p.id].requested, Promis: st.per[p.id].promised, Encaissé: st.per[p.id].collected }))
    .sort((a, b) => b.Encaissé - a.Encaissé || b.Sollicité - a.Sollicité).slice(0, 8);
  const removeSol = async (s) => {
    if (!confirm('Supprimer cette sollicitation ? (impossible si des contributions y sont liées)')) return;
    try { await api('DELETE', '/api/solicitations/' + s.id); toast('Sollicitation supprimée.'); reload(); } catch (x) { toast(x.message, 'err'); }
  };

  return (
    <div className="space-y-6">
      <PageHero icon={Handshake} title="Partenaires" subtitle={PAGES.partenaires.sub}>
        {can && <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => setForm({ type: 'partner' })}><Plus className="size-4" />Nouveau partenaire</button>}
        {can && <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={() => setForm({ type: 'sol' })}><Send className="size-4" />Nouvelle sollicitation</button>}
        {collect && <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={() => setForm({ type: 'ctb' })}><Banknote className="size-4" />Encaisser une contribution</button>}
      </PageHero>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Handshake} color="blue" label="Partenaires enregistrés" value={st.partners} sub={`${D.partenaires.filter((p) => p.statut === 'Actif').length} actifs`} />
        <StatCard delay={0.04} icon={Send} color="purple" label="Partenaires sollicités" value={st.solicited} sub={`${sols.length} sollicitation${sols.length > 1 ? 's' : ''}`} />
        <StatCard delay={0.08} icon={CheckCircle2} color="green" label="Ont accepté" value={st.accepted} sub="au moins une sollicitation acceptée" />
        <StatCard delay={0.12} icon={XCircle} color="red" label="Ont refusé" value={st.refused} sub="au moins une sollicitation refusée" />
        <StatCard delay={0.16} icon={HandCoins} color="orange" label="Montant sollicité" value={<>{fmt(st.requested)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} />
        <StatCard delay={0.2} icon={Coins} color="purple" label="Montant promis" value={<>{fmt(st.promised)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub="promesses : jamais comptées en recettes" />
        <StatCard delay={0.24} icon={PiggyBank} color="green" label="Montant encaissé" value={<>{fmt(st.collected)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub={st.promised ? `${Math.round((st.collected / st.promised) * 100)} % du promis` : 'versé aux finances'} />
      </div>

      <Chips value={tab} onChange={setTab} items={[['cards', 'Partenaires', D.partenaires.length], ['sols', 'Sollicitations', sols.length], ['ctbs', 'Contributions', ctbs.filter((c) => c.status === 'valide').length], ['stats', 'Suivi & statistiques']]} />

      {tab !== 'stats' && (
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
          <div className="min-w-0 flex-1">
            {tab === 'cards' && <Chips value={pf} onChange={setPf} items={[['', 'Tous', D.partenaires.length], ...P_STATUS.map((s) => [s, s, D.partenaires.filter((p) => p.statut === s).length])]} />}
            {tab === 'sols' && <Chips value={sf} onChange={setSf} items={[['', 'Toutes', sols.length], ...Object.keys(SOL).map((k) => [k, SOL[k][0], sols.filter((s) => s.status === k).length])]} />}
          </div>
          <div className="relative lg:w-72"><Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input className="input rounded-full pl-10" placeholder="Rechercher…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        </div>
      )}

      {tab === 'cards' && (
        <>
          <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
            {cards.map((p, i) => <PartnerCard key={p.id} p={p} v={photos[p.id]} s={st.per[p.id]} i={i} onOpen={(id) => go('partenaires', { pid: id })} />)}
          </div>
          {!cards.length && <div className="card"><Empty icon={Handshake}>Aucun partenaire{q || pf ? ' pour cette recherche' : ' pour le moment'}.</Empty></div>}
        </>
      )}

      {tab === 'sols' && (
        <div className="card scroll-thin overflow-x-auto">
          <table className="w-full min-w-max">
            <thead><tr><th className="th">Envoyée</th><th className="th">Partenaire</th><th className="th">Motif</th><th className="th">Sollicité</th><th className="th">Promis</th><th className="th">Encaissé</th><th className="th">Statut</th><th className="th sticky-act" /></tr></thead>
            <tbody>
              {solRows.map((s) => { const [l, tone] = SOL[s.status]; return (
                <tr key={s.id} className="tr">
                  <td className="td whitespace-nowrap">{dfr(s.sent_date)}</td>
                  <td className="td"><button className="flex cursor-pointer items-center gap-2 font-semibold text-brand-500 hover:underline" onClick={() => go('partenaires', { pid: s.partner_id })}><Avatar p={byId[s.partner_id] || { nom: '?' }} v={photos[s.partner_id]} size="size-8" />{nameOf(s.partner_id)}</button></td>
                  <td className="td"><span className="block max-w-64 truncate">{s.motif}</span></td>
                  <td className="td">{fmt(s.amount_requested)}</td><td className="td">{s.amount_promised ? fmt(s.amount_promised) : '—'}</td>
                  <td className="td"><div className="w-36"><Progress value={(s.collected / (s.amount_promised || s.amount_requested)) * 100} /><span className="text-xs text-slate-500">{fmt(s.collected)} FCFA</span></div></td>
                  <td className="td"><Badge value={l} t={tone} /></td>
                  <td className="td sticky-act"><div className="flex justify-end gap-1">
                    {can && <button className="icon-btn" title="Réponse / suivi" onClick={() => setForm({ type: 'sol', sol: s })}><Pencil className="size-4" /></button>}
                    {collect && s.status !== 'refusee' && <button className="icon-btn text-emerald-600" title="Encaisser une tranche" onClick={() => setForm({ type: 'ctb', sol: s })}><Banknote className="size-4" /></button>}
                    <button className="icon-btn" title="Historique" onClick={() => setForm({ type: 'hist', partnerId: s.partner_id, solId: s.id, title: s.motif })}><Clock className="size-4" /></button>
                    {me.role === 'president' && <button className="icon-btn hover:!text-red-600" title="Supprimer" onClick={() => removeSol(s)}><Trash2 className="size-4" /></button>}
                  </div></td>
                </tr>); })}
            </tbody>
          </table>
          {o && !solRows.length && <Empty icon={Send}>Aucune sollicitation{sf || q ? ' pour ces critères' : ' enregistrée'}.</Empty>}
        </div>
      )}

      {tab === 'ctbs' && (
        <div className="card scroll-thin overflow-x-auto">
          <table className="w-full min-w-max">
            <thead><tr><th className="th">Référence</th><th className="th">Reçue le</th><th className="th">Partenaire</th><th className="th">Motif</th><th className="th">Mode</th><th className="th">Montant (FCFA)</th><th className="th">Statut</th><th className="th">Enregistrée par</th><th className="th sticky-act" /></tr></thead>
            <tbody>
              {ctbRows.map((c) => (
                <tr key={c.id} className={cx('tr', c.status === 'annule' && 'opacity-60')}>
                  <td className="td font-bold">{c.number}</td><td className="td whitespace-nowrap">{dfr(c.received_date)}</td>
                  <td className="td"><button className="cursor-pointer font-semibold text-brand-500 hover:underline" onClick={() => go('partenaires', { pid: c.partner_id })}>{nameOf(c.partner_id)}</button></td>
                  <td className="td"><span className="block max-w-56 truncate">{c.motif}</span></td><td className="td">{c.mode}</td>
                  <td className="td font-bold text-emerald-600">{c.status === 'annule' ? <s>{fmt(c.amount)}</s> : '+' + fmt(c.amount)}</td>
                  <td className="td">{c.status === 'annule' ? <Badge value="Annulée" t="red" /> : <Badge value="Encaissée" t="green" />}{c.replaces && <span className="ml-1 text-[10px] text-slate-400">corrige une contribution</span>}</td>
                  <td className="td text-xs text-slate-500">{c.recorded_by_name}<br />{ts(c.recorded_at)}</td>
                  <td className="td sticky-act"><div className="flex justify-end gap-1">
                    {collect && c.status === 'valide' && <button className="icon-btn" title="Corriger" onClick={() => setForm({ type: 'ctb', contribution: c })}><Pencil className="size-4" /></button>}
                    {collect && c.status === 'valide' && <button className="icon-btn hover:!text-red-600" title="Annuler" onClick={() => setForm({ type: 'cancel', c })}><Undo2 className="size-4" /></button>}
                    {c.status === 'annule' && <span className="text-[11px] text-red-600" title={c.cancel_reason}>motif : {c.cancel_reason?.slice(0, 24)}…</span>}
                  </div></td>
                </tr>
              ))}
            </tbody>
          </table>
          {o && !ctbRows.length && <Empty icon={Banknote}>Aucune contribution enregistrée.</Empty>}
        </div>
      )}

      {tab === 'stats' && (
        <div className="space-y-6">
          <div className="grid gap-6 xl:grid-cols-3">
            <div className="card p-5 xl:col-span-2">
              <h3 className="mb-3 font-bold text-slate-900 dark:text-white">Sollicité, promis et encaissé par partenaire</h3>
              <div className="h-72"><ResponsiveContainer width="100%" height="100%"><BarChart data={bars} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}><CartesianGrid stroke={grid} vertical={false} /><XAxis dataKey="name" tick={{ fill: axis, fontSize: 11 }} axisLine={false} tickLine={false} /><YAxis tick={{ fill: axis, fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={(v) => (v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : v >= 1e3 ? Math.round(v / 1e3) + 'k' : v)} /><Tooltip contentStyle={tip} formatter={(v) => `${fmt(v)} FCFA`} /><Bar dataKey="Sollicité" fill="#94a3b8" radius={[6, 6, 0, 0]} /><Bar dataKey="Promis" fill="#7c4dff" radius={[6, 6, 0, 0]} /><Bar dataKey="Encaissé" fill="#12c48b" radius={[6, 6, 0, 0]} /></BarChart></ResponsiveContainer></div>
              <div className="mt-2 flex justify-center gap-5 text-sm text-slate-600 dark:text-slate-300"><span className="flex items-center gap-2"><i className="size-3 rounded-full bg-slate-400" />Sollicité</span><span className="flex items-center gap-2"><i className="size-3 rounded-full bg-violet-500" />Promis</span><span className="flex items-center gap-2"><i className="size-3 rounded-full bg-mint-500" />Encaissé</span></div>
            </div>
            <div className="card p-5">
              <h3 className="mb-3 font-bold text-slate-900 dark:text-white">Sollicitations par statut</h3>
              {sols.length ? (
                <>
                  <div className="h-48"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={st.byStatus.filter((x) => x.value)} dataKey="value" innerRadius={48} outerRadius={78} paddingAngle={2} stroke="none">{st.byStatus.filter((x) => x.value).map((x) => <Cell key={x.key} fill={PIE[x.key]} />)}</Pie></PieChart></ResponsiveContainer></div>
                  <ul className="mt-2 space-y-1.5 text-sm">{st.byStatus.map((x) => <li key={x.key} className="flex items-center gap-2"><i className="size-3 rounded-full" style={{ background: PIE[x.key] }} /><span className="flex-1">{x.name}</span><b>{x.value}</b></li>)}</ul>
                </>
              ) : <Empty icon={Send}>Aucune sollicitation.</Empty>}
            </div>
          </div>
          <div className="card scroll-thin overflow-x-auto">
            <h3 className="px-5 pt-5 font-bold text-slate-900 dark:text-white">Contribution individuelle de chaque partenaire</h3>
            <table className="mt-2 w-full min-w-max">
              <thead><tr><th className="th">Partenaire</th><th className="th">Sollicitations</th><th className="th">Sollicité</th><th className="th">Promis</th><th className="th">Encaissé</th><th className="th">Taux d’encaissement</th></tr></thead>
              <tbody>
                {[...D.partenaires].sort((a, b) => st.per[b.id].collected - st.per[a.id].collected).map((p) => { const s = st.per[p.id], t = s.promised || s.requested; return (
                  <tr key={p.id} className="tr cursor-pointer" onClick={() => go('partenaires', { pid: p.id })}>
                    <td className="td"><span className="flex items-center gap-2 font-semibold"><Avatar p={p} v={photos[p.id]} size="size-9" />{p.nom}</span></td>
                    <td className="td">{s.n}</td><td className="td">{fmt(s.requested)}</td><td className="td">{fmt(s.promised)}</td><td className="td font-bold text-emerald-600">{fmt(s.collected)}</td>
                    <td className="td"><div className="w-44"><Progress value={t ? (s.collected / t) * 100 : 0} /></div></td>
                  </tr>); })}
              </tbody>
            </table>
            {!D.partenaires.length && <Empty icon={Handshake}>Aucun partenaire.</Empty>}
          </div>
        </div>
      )}

      <PartnerModals form={form} setForm={setForm} partners={D.partenaires} sols={sols} photos={photos} me={me} onChanged={reload} />
    </div>
  );
}

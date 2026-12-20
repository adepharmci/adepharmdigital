import { useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import {
  ArrowRight, CalendarDays, CalendarPlus, ChevronRight, ClipboardCheck, Coins, FileUp, FolderOpen, Handshake, Library,
  Landmark, Mail, Megaphone, ShieldCheck, UserPlus, Users, Zap, GraduationCap, Pill, HeartPulse, BarChart3, PieChart as PieIcon, Briefcase,
} from 'lucide-react';
import { DEF, displayName, fmt, hidden, salutation, todayStr, when } from '../lib/config';
import { useData } from '../lib/data';
import { useTheme } from '../lib/theme';
import { Empty, Progress, StatCard, cx } from '../components/ui';

const PORTAL = {
  president: ['Portail exécutif ADEPHARM', 'Une vision claire de vos équipes, finances et projets.'],
  tresorier: ['Espace Trésorerie', 'Recettes, dépenses et demandes de validation au président.'],
  secretaire: ['Portail du Secrétariat Général', 'Courriers, procès-verbaux et archives : la mémoire de l’association.'],
  contributeur: ['Espace de travail', 'Saisissez les données de l’association et déposez vos documents.'],
  lecteur: ['Espace de consultation', 'Consultez les données et les documents de l’association.'],
};
const COL_NAME = { transactions: 'Transaction', ressources: 'Ressource' };
const WD = ['Dim', 'Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam'];
const MONTHS = ['Janv.', 'Févr.', 'Mars', 'Avr.', 'Mai', 'Juin', 'Juil.', 'Août', 'Sept.', 'Oct.', 'Nov.', 'Déc.'];
const REC_ICON = { membres: Users, finances: Coins, activites: CalendarDays, partenaires: Handshake, projets: FolderOpen, courriers: Mail, reunions: ClipboardCheck, ressources: Library };
const REC_COLOR = ['text-brand-500 bg-brand-50 dark:bg-brand-500/15', 'text-emerald-600 bg-emerald-50 dark:bg-emerald-500/15', 'text-violet-600 bg-violet-50 dark:bg-violet-500/15'];

function series(F, days) {
  const day = new Date(); day.setHours(0, 0, 0, 0);
  const step = days === 90 ? 7 : 1;
  const n = Math.ceil(days / step);
  const pts = [...Array(n)].map((_, i) => {
    const end = new Date(day); end.setDate(day.getDate() - (n - 1 - i) * step);
    const start = new Date(end); start.setDate(end.getDate() - step + 1);
    return { start, end, rec: 0, dep: 0 };
  });
  F.forEach((x) => {
    if (!x.date) return;
    const d = new Date(x.date + 'T00:00:00');
    const p = pts.find((q) => d >= q.start && d <= q.end);
    if (!p) return;
    if (x.type === 'Recette') p.rec += +x.montant || 0;
    else if (x.type === 'Dépense') p.dep += +x.montant || 0;
  });
  return pts.map((p) => ({
    label: days === 7 ? WD[p.end.getDay()] : p.end.toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit' }),
    Recettes: p.rec, Dépenses: p.dep,
  }));
}
const short = (v) => (v >= 1e6 ? (v / 1e6).toFixed(1).replace('.0', '') + 'M' : v >= 1e3 ? Math.round(v / 1e3) + 'k' : v);

function CardTitle({ icon: Icon, color = 'text-brand-500', children, action, onAction }) {
  return (
    <div className="mb-4 flex items-center gap-2.5">
      <Icon className={cx('size-5', color)} />
      <h3 className="flex-1 text-base font-bold text-slate-900 dark:text-white">{children}</h3>
      {action && <button onClick={onAction} className="flex cursor-pointer items-center gap-1 text-xs font-semibold text-brand-500 hover:underline">{action}<ArrowRight className="size-3.5" /></button>}
    </div>
  );
}

const rise = (i) => ({ initial: { opacity: 0, y: 18 }, animate: { opacity: 1, y: 0 }, transition: { delay: 0.1 + i * 0.07, duration: 0.45 } });

export default function Dashboard({ me, go }) {
  const { D, recent, notif, mandate, gov } = useData();
  const { dark } = useTheme();
  const role = me.role;
  const noFin = hidden('finances', role);
  const [range, setRange] = useState(7);
  const [now, setNow] = useState(new Date());
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 60000); return () => clearInterval(t); }, []);
  const today = todayStr();
  const axis = dark ? '#94a3b8' : '#64748b';
  const grid = dark ? '#1c2a4a' : '#e8eef8';
  const tip = { borderRadius: 14, border: 'none', boxShadow: '0 10px 30px rgba(0,0,0,.18)', background: dark ? '#111c36' : '#fff', color: dark ? '#e2e8f0' : '#0f172a' };

  const k = useMemo(() => {
    const M = D.membres;
    const actifs = M.filter((x) => x.statut === 'Actif').length;
    // une cotisation payée pour un autre exercice ne compte pas pour l'année en cours
    const cy = String(new Date().getFullYear()), eff = (x) => !x.exercice || x.exercice.includes(cy);
    const P = (x) => (eff(x) ? +x.paye || 0 : 0), Att = (x) => (eff(x) ? +x.attendu || 0 : gov?.cotisation_fee ?? 5000);
    const att = M.reduce((s, x) => s + Att(x), 0);
    const pay = M.reduce((s, x) => s + P(x), 0);
    const enCours = D.projets.filter((x) => x.statut === 'En cours').length;
    const upcoming = D.activites.filter((x) => x.date >= today && !['Réalisée', 'Annulée'].includes(x.statut)).sort((a, b) => (a.date < b.date ? -1 : 1));
    const avenir = upcoming.filter((x) => ['Prévue', 'Confirmée'].includes(x.statut)).length;
    const conc = M.filter((x) => Att(x) > 0 || P(x) > 0);
    const ajour = conc.filter((x) => Att(x) > 0 && P(x) >= Att(x)).length;
    const part = conc.filter((x) => P(x) > 0).length - ajour;
    const cot = [
      { name: 'À jour', value: ajour, color: '#1f6feb' },
      { name: 'Partielles', value: Math.max(0, part), color: '#f59e0b' },
      { name: 'En attente', value: conc.length - ajour - Math.max(0, part), color: '#12c48b' },
    ];
    const byStatut = ['Actif', 'Inactif', 'Suspendu', 'Ancien membre'].map((s) => ({ name: s, Membres: M.filter((x) => x.statut === s).length }));
    const projets = [...D.projets].filter((x) => x.statut !== 'Annulée')
      .sort((a, b) => (b.statut === 'En cours') - (a.statut === 'En cours')).slice(0, 3);
    return { M, actifs, att, pay, enCours, upcoming, avenir, cot, conc, ajour, byStatut, projets, termines: D.projets.filter((x) => x.statut === 'Terminée').length };
  }, [D, today]);

  const data = useMemo(() => series(D.finances, range), [D.finances, range]);
  const [title, tagline] = PORTAL[role] || PORTAL.lecteur;
  const total = k.cot.reduce((s, x) => s + x.value, 0);
  const pct = total ? Math.round((k.cot[0].value / total) * 100) : 0;
  const canWrite = role !== 'lecteur';
  const actions = [
    me.finance_write && ['Nouvelle adhésion', UserPlus, 'from-blue-600 to-blue-800 shadow-blue-600/30', 'rec', { kind: 'adhesion' }],
    me.finance_write && ['Enregistrer une recette', Coins, 'from-emerald-500 to-emerald-700 shadow-emerald-600/30', 'finances'],
    canWrite && ['Planifier une activité', CalendarPlus, 'from-violet-600 to-purple-800 shadow-violet-600/30', 'activites'],
    canWrite && ['Déposer un document', FileUp, 'from-sky-500 to-cyan-600 shadow-sky-600/30', 'arc'],
  ].filter(Boolean);

  return (
    <div className="space-y-6">
      {/* Bandeau d'accueil */}
      <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="hero-bg relative overflow-hidden rounded-3xl p-6 text-white shadow-xl shadow-navy-900/25 sm:p-8">
        <GraduationCap aria-hidden strokeWidth={1} className="pointer-events-none absolute top-4 right-24 hidden size-44 -rotate-6 text-white/15 md:block" />
        <HeartPulse aria-hidden strokeWidth={1} className="pointer-events-none absolute -right-4 -bottom-6 size-48 text-mint-400/25" />
        <Pill aria-hidden strokeWidth={1} className="pointer-events-none absolute right-52 -bottom-8 hidden size-32 rotate-45 text-white/10 lg:block" />
        <div className="relative">
          <h1 className="text-3xl font-extrabold tracking-tight sm:text-4xl">
            {salutation(now)}, <span className="bg-gradient-to-r from-cyan-300 to-mint-400 bg-clip-text text-transparent">{displayName(me)}</span> <span className="inline-block origin-[70%_70%] animate-[wave_2.4s_ease-in-out_infinite]">👋</span> !
          </h1>
          <p className="mt-2 text-lg text-blue-50/95">Le pilotage de votre association, en toute simplicité.</p>
          <div className="mt-1 mb-5 h-0.5 w-24 rounded-full bg-gradient-to-r from-mint-400 to-transparent" />
          <div className="inline-flex max-w-full items-center gap-4 rounded-full border border-cyan-300/40 bg-navy-950/40 py-3 pr-8 pl-5 backdrop-blur">
            <Megaphone className="size-8 shrink-0 text-cyan-300" />
            <div className="min-w-0">
              <p className="text-lg font-extrabold sm:truncate sm:text-xl">{title.replace('ADEPHARM', '')}<span className="text-mint-400">{title.includes('ADEPHARM') ? 'ADEPHARM' : ''}</span></p>
              <p className="text-sm text-blue-100/90 sm:truncate">{tagline}</p>
            </div>
          </div>
        </div>
      </motion.div>

      {/* Alertes de gouvernance */}
      {me.decider && notif.pending > 0 && (
        <motion.button initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} onClick={() => go('val')} className="flex w-full cursor-pointer items-center gap-3 rounded-2xl border border-amber-300 bg-amber-50 p-4 text-left text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200">
          <ShieldCheck className="size-6 shrink-0" /><span className="flex-1 font-semibold">{notif.pending} demande{notif.pending > 1 ? 's' : ''} de validation en attente de votre décision</span><ArrowRight className="size-5" />
        </motion.button>
      )}
      {role === 'tresorier' && notif.pending > 0 && (
        <button onClick={() => go('val')} className="flex w-full cursor-pointer items-center gap-3 rounded-2xl border border-brand-200 bg-brand-50 p-4 text-left text-brand-800 dark:border-brand-500/40 dark:bg-brand-500/10 dark:text-brand-300">
          <ShieldCheck className="size-6 shrink-0" /><span className="flex-1 font-semibold">{notif.pending} demande{notif.pending > 1 ? 's' : ''} en attente de la décision du président</span><ArrowRight className="size-5" />
        </button>
      )}
      {role === 'president' && !mandate && (
        <button onClick={() => go('gov')} className="flex w-full cursor-pointer items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-left dark:border-night-700 dark:bg-night-800">
          <Landmark className="size-6 shrink-0 text-brand-500" /><span className="flex-1"><b>Aucun mandat défini.</b> Installez le bureau pour associer le président et le trésorier à un même mandat.</span><ArrowRight className="size-5" />
        </button>
      )}
      {mandate && mandate.end_date < todayStr() && ['president', 'tresorier'].includes(role) && (
        <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4 text-sm font-semibold text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200">Le mandat « {mandate.reference} » est arrivé à échéance : le président doit renouveler le bureau (Mandat & gouvernance).</div>
      )}

      {/* Chiffres clés */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard delay={0.05} icon={Users} color="blue" label="Membres actifs" value={fmt(k.actifs)} sub={`sur ${fmt(k.M.length)} inscrits`} />
        <StatCard delay={0.1} icon={Coins} color="green" label="Cotisations collectées" value={<>{fmt(k.pay)} <small className="text-sm font-bold text-slate-500">FCFA</small></>} sub={k.att ? `${Math.round((k.pay / k.att) * 100)} % de l’attendu` : 'aucune cotisation attendue'} />
        <StatCard delay={0.15} icon={FolderOpen} color="purple" label="Projets en cours" value={String(k.enCours).padStart(2, '0')} sub={`${k.termines} terminé${k.termines > 1 ? 's' : ''}`} />
        <StatCard delay={0.2} icon={CalendarDays} color="orange" label="Activités à venir" value={String(k.avenir).padStart(2, '0')} sub={k.upcoming[0] ? `Prochaine : ${k.upcoming[0].date.split('-').reverse().slice(0, 2).join('/')}` : 'rien de prévu'} />
      </div>

      {/* Graphiques */}
      <div className="grid gap-6 xl:grid-cols-3">
        <motion.div {...rise(0)} className="card p-5 xl:col-span-2">
          {noFin ? (
            <>
              <CardTitle icon={BarChart3}>Membres par statut</CardTitle>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={k.byStatut} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                    <CartesianGrid stroke={grid} vertical={false} />
                    <XAxis dataKey="name" tick={{ fill: axis, fontSize: 12 }} axisLine={false} tickLine={false} />
                    <YAxis allowDecimals={false} tick={{ fill: axis, fontSize: 12 }} axisLine={false} tickLine={false} />
                    <Tooltip contentStyle={tip} cursor={{ fill: 'rgba(31,111,235,.08)' }} />
                    <Bar dataKey="Membres" fill="#1f6feb" radius={[10, 10, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </>
          ) : (
            <>
              <div className="mb-4 flex flex-wrap items-center gap-2.5">
                <BarChart3 className="size-5 text-brand-500" />
                <h3 className="flex-1 text-base font-bold text-slate-900 dark:text-white">Évolution des finances</h3>
                <div className="flex gap-1.5">
                  {[7, 30, 90].map((d) => (
                    <button key={d} onClick={() => setRange(d)} className={cx('cursor-pointer rounded-full px-4 py-1.5 text-sm font-semibold transition', range === d ? 'bg-brand-500 text-white shadow shadow-brand-500/30' : 'bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-night-700 dark:text-slate-300')}>{d}j</button>
                  ))}
                </div>
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={data} margin={{ top: 8, right: 12, left: -8, bottom: 0 }}>
                    <defs>
                      <linearGradient id="gRec" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#1f6feb" stopOpacity={0.35} /><stop offset="1" stopColor="#1f6feb" stopOpacity={0} /></linearGradient>
                      <linearGradient id="gDep" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#12c48b" stopOpacity={0.35} /><stop offset="1" stopColor="#12c48b" stopOpacity={0} /></linearGradient>
                    </defs>
                    <CartesianGrid stroke={grid} vertical={false} />
                    <XAxis dataKey="label" tick={{ fill: axis, fontSize: 12 }} axisLine={false} tickLine={false} interval="preserveStartEnd" minTickGap={18} />
                    <YAxis tickFormatter={short} tick={{ fill: axis, fontSize: 12 }} axisLine={false} tickLine={false} width={52} />
                    <Tooltip contentStyle={tip} formatter={(v) => `${fmt(v)} FCFA`} />
                    <Area type="monotone" dataKey="Recettes" stroke="#1f6feb" strokeWidth={2.5} fill="url(#gRec)" dot={range === 7 ? { r: 4, fill: '#1f6feb', strokeWidth: 0 } : false} />
                    <Area type="monotone" dataKey="Dépenses" stroke="#12c48b" strokeWidth={2.5} fill="url(#gDep)" dot={range === 7 ? { r: 4, fill: '#12c48b', strokeWidth: 0 } : false} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-2 flex justify-center gap-5 text-sm text-slate-600 dark:text-slate-300">
                <span className="flex items-center gap-2"><i className="size-3 rounded-full bg-brand-500" />Recettes</span>
                <span className="flex items-center gap-2"><i className="size-3 rounded-full bg-mint-500" />Dépenses</span>
              </div>
            </>
          )}
        </motion.div>

        <motion.div {...rise(1)} className="card p-5">
          <CardTitle icon={PieIcon}>Suivi des cotisations</CardTitle>
          {total === 0 ? <Empty icon={Coins}>Aucune cotisation renseignée pour le moment.</Empty> : (
            <div className="flex flex-col items-center gap-4 sm:flex-row xl:flex-col 2xl:flex-row">
              <div className="relative size-44 shrink-0">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={k.cot} dataKey="value" innerRadius={58} outerRadius={80} paddingAngle={2} stroke="none" startAngle={90} endAngle={-270}>
                      {k.cot.map((c) => <Cell key={c.name} fill={c.color} />)}
                    </Pie>
                  </PieChart>
                </ResponsiveContainer>
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-3xl font-extrabold text-slate-900 dark:text-white">{pct}%</span>
                  <span className="text-sm font-semibold text-slate-500">À jour</span>
                </div>
              </div>
              <ul className="w-full space-y-3">
                {k.cot.map((c) => (
                  <li key={c.name} className="flex items-center gap-3 text-sm">
                    <i className="size-3 rounded-full" style={{ background: c.color }} />
                    <span className="flex-1 text-slate-700 dark:text-slate-200">{c.name}</span>
                    <b className="text-slate-900 dark:text-white">{total ? Math.round((c.value / total) * 100) : 0}%</b>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </motion.div>
      </div>

      {/* Listes */}
      <div className="grid gap-6 lg:grid-cols-2 xl:grid-cols-3">
        <motion.div {...rise(2)} className="card p-5">
          <CardTitle icon={CalendarDays} action="Voir tout" onAction={() => go('activites')}>Prochaines activités</CardTitle>
          <ul className="space-y-1">
            {k.upcoming.slice(0, 4).map((a) => {
              const [, m, d] = a.date.split('-');
              return (
                <li key={a.id}>
                  <button onClick={() => go('activites', { q: a.nom })} className="flex w-full cursor-pointer items-center gap-3 rounded-2xl p-2 text-left transition hover:bg-brand-50 dark:hover:bg-night-700">
                    <span className="grid size-12 shrink-0 place-items-center rounded-xl bg-brand-50 leading-none text-brand-600 dark:bg-brand-500/15 dark:text-brand-400">
                      <span className="text-lg font-extrabold">{d}</span><span className="text-[10px] font-semibold uppercase">{MONTHS[+m - 1]}</span>
                    </span>
                    <span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold text-slate-900 dark:text-white">{a.nom}</span><span className="block truncate text-xs text-slate-500">{a.lieu || '—'}</span></span>
                    <ChevronRight className="size-4 text-slate-400" />
                  </button>
                </li>
              );
            })}
          </ul>
          {!k.upcoming.length && <Empty icon={CalendarDays}>Aucune activité à venir.</Empty>}
        </motion.div>

        <motion.div {...rise(3)} className="card p-5">
          <CardTitle icon={Zap} color="text-amber-500">Activité récente</CardTitle>
          <ul className="relative space-y-4 before:absolute before:top-2 before:bottom-2 before:left-[19px] before:w-px before:bg-slate-200 dark:before:bg-night-700">
            {recent.slice(0, 4).map((r, i) => {
              const Icon = REC_ICON[r.col] || Briefcase;
              return (
                <li key={i} className="relative flex items-center gap-3">
                  <span className={cx('z-10 grid size-10 shrink-0 place-items-center rounded-full ring-4 ring-white dark:ring-night-800', REC_COLOR[i % 3])}><Icon className="size-[18px]" /></span>
                  <span className="min-w-0"><span className="block truncate text-sm font-semibold text-slate-900 dark:text-white">{DEF[r.col] ? DEF[r.col][0] : COL_NAME[r.col] || r.col} · {r.label || '—'}</span><span className="block truncate text-xs text-slate-500">{when(r.at)} · {r.by}</span></span>
                </li>
              );
            })}
          </ul>
          {!recent.length && <Empty icon={Zap}>Aucune activité récente.</Empty>}
        </motion.div>

        <motion.div {...rise(4)} className="card p-5 lg:col-span-2 xl:col-span-1">
          <CardTitle icon={Briefcase} color="text-violet-600" action="Voir tout" onAction={() => go('projets')}>Suivi des projets</CardTitle>
          <ul className="space-y-4">
            {k.projets.map((p, i) => {
              const v = +p.avancement || (p.statut === 'Terminée' ? 100 : 0);
              return (
                <li key={p.id}>
                  <p className="mb-1.5 flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white"><i className="size-2.5 rounded-full" style={{ background: ['#1f6feb', '#12c48b', '#7c4dff'][i % 3] }} />{p.nom}</p>
                  <Progress value={v} color={['#1f6feb', '#12c48b', '#7c4dff'][i % 3]} />
                </li>
              );
            })}
          </ul>
          {!k.projets.length && <Empty icon={FolderOpen}>Aucun projet pour le moment.</Empty>}
        </motion.div>
      </div>

      {/* Actions rapides */}
      {actions.length > 0 && (
        <motion.div {...rise(5)} className="card flex flex-wrap items-center gap-3 p-4">
          <span className="flex items-center gap-2 pr-2 font-bold text-slate-900 dark:text-white"><Zap className="size-5 text-amber-500" />Actions rapides</span>
          {actions.map(([label, Icon, grad, tab, opt]) => (
            <motion.button key={label} whileHover={{ y: -2 }} whileTap={{ scale: 0.97 }} onClick={() => go(tab, opt || { add: true })}
              className={cx('flex cursor-pointer items-center gap-2.5 rounded-full bg-gradient-to-r px-5 py-3 text-sm font-semibold text-white shadow-lg', grad)}>
              <Icon className="size-5" />{label}
            </motion.button>
          ))}
        </motion.div>
      )}
    </div>
  );
}

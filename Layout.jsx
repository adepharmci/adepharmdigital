import { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Bell, ChevronDown, KeyRound, LogOut, Menu, Moon, Search, Sun, X } from 'lucide-react';
import { DEF, ROLES, displayName, hidden } from '../lib/config';
import { useData } from '../lib/data';
import { useTheme } from '../lib/theme';
import { PAGES } from './icons';
import { Logo, cx } from './ui';

const MAIN = ['dash', 'val', 'com', 'membres', 'finances', 'rec', 'cot', 'rap', 'activites', 'partenaires', 'projets', 'courriers', 'reunions', 'ressources', 'arc'];

// Libellé d'une page selon la fonction : le trésorier « suit » ses demandes, le président les « valide »
export const pageLabel = (k, me) => (k === 'val' && me.role === 'tresorier' ? 'Suivi des validations' : PAGES[k].label);

export function Sidebar({ me, tab, go, open, onClose }) {
  const { logo, notif } = useData();
  const role = me.role;
  const main = MAIN.filter((k) => !hidden(k, role) && (k !== 'val' || ['president', 'tresorier'].includes(role) || me.decider) && (k !== 'com' || ['president', 'tresorier'].includes(role) || !!me.commissions?.length));
  const admin = role === 'president' ? ['gov', 'aud', 'usr', 'vault', 'set', 'sav'] : ['sav'];
  // pastille : demandes à traiter (président / délégué) ou décisions non lues (trésorier)
  const badge = (k) => (k === 'com' ? notif.items.filter((n) => !n.read_at && n.kind.startsWith('commission')).length : k !== 'val' ? 0 : role === 'tresorier' ? notif.items.filter((n) => !n.read_at && n.kind.startsWith('validation')).length : notif.pending);
  const Item = ({ k }) => {
    const { icon: Icon } = PAGES[k];
    const label = pageLabel(k, me);
    const nb = badge(k);
    const on = tab === k;
    return (
      <button onClick={() => { go(k); onClose(); }}
        className={cx('group flex w-full cursor-pointer items-center gap-3 rounded-2xl px-4 py-2.5 text-left text-[15px] font-medium transition',
          on ? 'bg-brand-500 text-white shadow-lg shadow-brand-500/40' : 'text-blue-100/80 hover:bg-white/10 hover:text-white')}>
        <Icon className={cx('size-5 shrink-0 transition', !on && 'group-hover:scale-110')} />
        <span className="min-w-0 flex-1 truncate">{label}</span>
        {nb > 0 && <span className="grid min-w-5 place-items-center rounded-full bg-red-500 px-1.5 text-[11px] font-bold text-white">{nb}</span>}
      </button>
    );
  };
  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-navy-950/60 backdrop-blur-sm lg:hidden" onClick={onClose} />}
      <aside className={cx('fixed inset-y-0 left-0 z-40 flex w-64 flex-col overflow-hidden bg-gradient-to-b from-navy-950 via-navy-900 to-navy-800 text-white shadow-2xl transition-transform duration-300 lg:translate-x-0 lg:rounded-br-[56px]', open ? 'translate-x-0' : '-translate-x-full')}>
        <div className="pointer-events-none absolute -bottom-24 -left-16 size-72 rounded-full bg-brand-500/30 blur-3xl" />
        <div className="relative flex flex-col items-center px-5 pt-6 pb-4">
          <button className="icon-btn absolute top-3 right-3 text-white/70 hover:bg-white/10 hover:text-white lg:hidden" onClick={onClose} aria-label="Fermer le menu"><X className="size-5" /></button>
          <div className="grid size-16 place-items-center overflow-hidden rounded-2xl bg-white p-1 shadow-lg ring-4 ring-white/10">
            <Logo v={logo} className="size-full object-contain" />
          </div>
          <p className="mt-3 text-2xl font-extrabold tracking-wide">ADEPHARM</p>
          <p className="flex items-center gap-2 text-[11px] font-semibold tracking-[.22em] text-blue-200"><span className="h-px w-5 bg-blue-300/60" />CÔTE D’IVOIRE<span className="h-px w-5 bg-blue-300/60" /></p>
        </div>
        <nav className="scroll-thin relative flex-1 space-y-1 overflow-y-auto px-3 pb-3">
          {main.map((k) => <Item key={k} k={k} />)}
          <p className="px-4 pt-4 pb-1 text-[11px] font-semibold tracking-widest text-blue-300/70 uppercase">Administration</p>
          {admin.map((k) => <Item key={k} k={k} />)}
        </nav>
        <div className="relative hidden px-6 pt-2 pb-8 [@media(min-height:980px)]:block">
          <p className="font-script -rotate-6 text-[22px] leading-6 text-blue-100/90">Ensemble,<br />pour une pharmacie<br />d’excellence</p>
          <svg aria-hidden viewBox="0 0 120 8" className="mt-2 w-28"><path d="M2 6 C 30 0, 70 0, 118 4" fill="none" stroke="#12c48b" strokeWidth="2.5" strokeLinecap="round" /></svg>
        </div>
      </aside>
    </>
  );
}

function useOutside(ref, fn) {
  useEffect(() => {
    const h = (e) => ref.current && !ref.current.contains(e.target) && fn();
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, [ref, fn]);
}

const SEARCHABLE = [['membres', (x) => `${x.nom} ${x.prenoms}`], ['projets', (x) => x.nom], ['partenaires', (x) => x.nom], ['activites', (x) => x.nom], ['ressources', (x) => x.titre], ['courriers', (x) => x.objet], ['reunions', (x) => x.titre]];

function GlobalSearch({ role, go }) {
  const { D } = useData();
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useOutside(ref, () => setOpen(false));
  const results = useMemo(() => {
    const s = q.trim().toLowerCase();
    if (s.length < 2) return [];
    const out = [];
    SEARCHABLE.forEach(([col, f]) => {
      if (hidden(col, role)) return;
      D[col].forEach((x) => {
        const text = f(x).trim();
        if (text.toLowerCase().includes(s)) out.push({ col, id: x.id, text, key: DEF[col] ? x[DEF[col][1][0][0]] : x.titre });
      });
    });
    return out.slice(0, 8);
  }, [q, D, role]);
  return (
    <div ref={ref} className="relative min-w-0 flex-1 sm:max-w-xl">
      <Search className="pointer-events-none absolute top-1/2 left-4 size-5 -translate-y-1/2 text-slate-400" />
      <input value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
        placeholder="Rechercher un membre, un projet, un document…"
        className="w-full rounded-full border border-slate-200/70 bg-white py-3 pr-4 pl-12 text-sm shadow-sm outline-none transition placeholder:text-slate-400 focus:border-brand-500 focus:ring-4 focus:ring-brand-500/15 dark:border-night-700 dark:bg-night-800 dark:text-slate-100" />
      <AnimatePresence>
        {open && q.trim().length >= 2 && (
          <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className="card absolute inset-x-0 top-full z-30 mt-2 overflow-hidden p-1.5">
            {results.map((r) => (
              <button key={r.col + r.id} onClick={() => { go(r.col === 'ressources' ? 'ressources' : r.col, { q: r.key }); setOpen(false); setQ(''); }}
                className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2 text-left text-sm hover:bg-brand-50 dark:hover:bg-night-700">
                <span className="truncate font-medium">{r.text || '—'}</span>
                <span className="shrink-0 text-xs text-slate-400">{PAGES[r.col].label}</span>
              </button>
            ))}
            {!results.length && (
              <button onClick={() => { go('arc'); setOpen(false); }} className="w-full cursor-pointer rounded-xl px-3 py-3 text-left text-sm text-slate-500 hover:bg-brand-50 dark:hover:bg-night-700">
                Aucun résultat. Chercher dans les archives de documents →
              </button>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

const NOTIF_STYLE = { validation_demande: 'bg-amber-500', validation_approuvee: 'bg-emerald-500', validation_refusee: 'bg-red-500', financiere: 'bg-violet-500', delegation: 'bg-blue-500', mandat: 'bg-brand-500', mdp_oublie: 'bg-amber-500', commission: 'bg-violet-500', commission_requete: 'bg-violet-500', commission_bilan: 'bg-violet-500' };
const ago = (n) => { const d = Math.max(0, Date.now() / 1000 - n); return d < 90 ? 'à l’instant' : d < 3600 ? `il y a ${Math.round(d / 60)} min` : d < 86400 ? `il y a ${Math.round(d / 3600)} h` : new Date(n * 1000).toLocaleDateString('fr-FR'); };

function Bell_({ me, go }) {
  const { D, notif, markRead } = useData();
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useOutside(ref, () => setOpen(false));
  const today = new Date().toISOString().slice(0, 10);
  const in7 = new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10);
  const items = [];
  if (!hidden('courriers', me.role)) {
    const c = D.courriers.filter((x) => x.statut === 'À traiter').length;
    if (c) items.push([`${c} courrier${c > 1 ? 's' : ''} à traiter`, 'courriers']);
  }
  if (!hidden('reunions', me.role)) {
    const r = D.reunions.filter((x) => x.statut === 'À rédiger').length;
    if (r) items.push([`${r} PV à rédiger`, 'reunions']);
  }
  const a = D.activites.filter((x) => x.date >= today && x.date <= in7 && ['Prévue', 'Confirmée'].includes(x.statut)).length;
  if (a) items.push([`${a} activité${a > 1 ? 's' : ''} dans les 7 jours`, 'activites']);
  const open_ = (n) => {
    if (!n.read_at) markRead(n.id);
    setOpen(false);
    if (n.ref_type === 'validation') go('val', { vid: n.ref_id });
    else if (n.ref_type === 'finances') go('finances');
    else if (n.ref_type === 'commission') go('com', { cid: n.ref_id });
    else if (n.ref_type === 'user') go('usr');
    else go(me.role === 'president' ? 'gov' : 'val');
  };
  const total = notif.unread + items.length;
  return (
    <div ref={ref} className="relative">
      <button className="icon-btn relative size-11" onClick={() => setOpen((o) => !o)} aria-label="Notifications">
        <Bell className="size-6" />
        {total > 0 && <span className="absolute top-1 right-1 grid min-w-5 place-items-center rounded-full bg-red-500 px-1 text-[11px] font-bold text-white ring-2 ring-white dark:ring-night-950">{total}</span>}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="card absolute right-0 z-30 mt-2 max-h-[70vh] w-80 overflow-y-auto p-2">
            <div className="flex items-center justify-between px-3 py-2">
              <p className="text-xs font-semibold tracking-wider text-slate-400 uppercase">Notifications</p>
              {notif.unread > 0 && <button className="cursor-pointer text-xs font-semibold text-brand-500 hover:underline" onClick={() => markRead()}>Tout marquer comme lu</button>}
            </div>
            {notif.items.slice(0, 8).map((n) => (
              <button key={n.id} onClick={() => open_(n)} className={cx('flex w-full cursor-pointer items-start gap-3 rounded-xl px-3 py-2.5 text-left text-sm hover:bg-brand-50 dark:hover:bg-night-700', !n.read_at && 'bg-brand-50/60 dark:bg-night-700/40')}>
                <span className={cx('mt-1.5 size-2 shrink-0 rounded-full', n.read_at ? 'bg-slate-300 dark:bg-night-700' : NOTIF_STYLE[n.kind] || 'bg-brand-500')} />
                <span className="min-w-0"><span className={cx('block truncate', !n.read_at && 'font-bold')}>{n.title}</span><span className="block truncate text-xs text-slate-500">{n.body}</span><span className="text-[11px] text-slate-400">{ago(n.created_at)}</span></span>
              </button>
            ))}
            {items.map(([t, k]) => (
              <button key={k} onClick={() => { go(k); setOpen(false); }} className="flex w-full cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm hover:bg-brand-50 dark:hover:bg-night-700">
                <span className="size-2 rounded-full bg-brand-500" />{t}
              </button>
            ))}
            {!notif.items.length && !items.length && <p className="px-3 py-4 text-center text-sm text-slate-400">Rien à signaler 🎉</p>}
            {(me.role === 'tresorier' || me.decider) && <button onClick={() => { go('val'); setOpen(false); }} className="mt-1 w-full cursor-pointer rounded-xl px-3 py-2 text-center text-xs font-semibold text-brand-500 hover:bg-brand-50 dark:hover:bg-night-700">Ouvrir {pageLabel('val', me)} →</button>}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function Topbar({ me, go, onMenu, onLogout }) {
  const { dark, toggle } = useTheme();
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useOutside(ref, () => setOpen(false));
  const name = displayName(me);
  return (
    <header className="sticky top-0 z-20 flex items-center gap-3 bg-[#eef3fc]/80 px-4 py-4 backdrop-blur-lg sm:px-6 lg:px-8 dark:bg-night-950/80">
      <button className="icon-btn size-11 lg:hidden" onClick={onMenu} aria-label="Ouvrir le menu"><Menu className="size-6" /></button>
      <GlobalSearch role={me.role} go={go} />
      <div className="ml-auto flex items-center gap-1 sm:gap-2">
        <button className="icon-btn size-11" onClick={toggle} aria-label={dark ? 'Mode clair' : 'Mode sombre'} title={dark ? 'Mode clair' : 'Mode sombre'}>
          {dark ? <Sun className="size-5" /> : <Moon className="size-5" />}
        </button>
        <Bell_ me={me} go={go} />
        <span className="mx-1 hidden h-8 w-px bg-slate-300/70 sm:block dark:bg-night-700" />
        <div ref={ref} className="relative">
          <button onClick={() => setOpen((o) => !o)} className="flex cursor-pointer items-center gap-3 rounded-full py-1 pr-2 pl-1 transition hover:bg-white/70 dark:hover:bg-night-800">
            <span className="grid size-11 place-items-center rounded-full bg-gradient-to-br from-brand-500 to-navy-800 text-lg font-bold text-white ring-2 ring-white dark:ring-night-700">{name[0]}</span>
            <span className="hidden text-left leading-tight sm:block">
              <span className="block max-w-36 truncate text-sm font-bold text-slate-900 dark:text-white">{name}</span>
              <span className="block text-xs font-semibold text-brand-500">{ROLES[me.role]}</span>
            </span>
            <ChevronDown className="size-4 text-slate-500" />
          </button>
          <AnimatePresence>
            {open && (
              <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="card absolute right-0 z-30 mt-2 w-60 p-2">
                <div className="px-3 py-2"><p className="truncate text-sm font-bold">{name}</p><p className="text-xs text-slate-400">@{me.username} · {ROLES[me.role]}</p></div>
                <button onClick={() => { go('sav'); setOpen(false); }} className="flex w-full cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 text-sm hover:bg-brand-50 dark:hover:bg-night-700"><KeyRound className="size-4" />Changer mon mot de passe</button>
                <button onClick={onLogout} className="flex w-full cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/40"><LogOut className="size-4" />Se déconnecter</button>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </header>
  );
}

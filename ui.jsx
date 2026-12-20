import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, CheckCircle2, X } from 'lucide-react';
import { tone } from '../lib/config';

export const cx = (...a) => a.filter(Boolean).join(' ');

// Logo du logiciel : celui choisi dans Administration > Paramètres, sinon le logo par défaut
export function Logo({ v = '', className = '', alt = 'ADEPHARM' }) {
  return (
    <img src={`/api/logo${v ? `?v=${v}` : ''}`} alt={alt} className={className}
      onError={(e) => { if (!e.currentTarget.dataset.fb) { e.currentTarget.dataset.fb = '1'; e.currentTarget.src = '/static/logo.jpg'; } }} />
  );
}

// ---------- Notifications (remplace alert) ----------
const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }) {
  const [list, setList] = useState([]);
  const push = useCallback((msg, type = 'ok') => {
    const id = Math.random().toString(36).slice(2);
    setList((l) => [...l, { id, msg, type }]);
    setTimeout(() => setList((l) => l.filter((x) => x.id !== id)), 4200);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed right-4 bottom-4 left-4 z-[70] flex flex-col items-end gap-2 sm:left-auto">
        <AnimatePresence>
          {list.map((t) => (
            <motion.div key={t.id} layout initial={{ opacity: 0, y: 20, scale: 0.95 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, x: 40 }}
              className={cx('pointer-events-auto flex max-w-sm items-start gap-3 rounded-2xl border px-4 py-3 text-sm font-medium shadow-xl',
                t.type === 'err' ? 'border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300'
                  : 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950 dark:text-emerald-300')}>
              {t.type === 'err' ? <AlertTriangle className="mt-0.5 size-4 shrink-0" /> : <CheckCircle2 className="mt-0.5 size-4 shrink-0" />}
              <span>{t.msg}</span>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  );
}

// ---------- Fenêtre modale ----------
export function Modal({ open, onClose, title, icon: Icon, wide, huge, children }) {
  useEffect(() => {
    if (!open) return undefined;
    const h = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [open, onClose]);
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-end justify-center bg-navy-950/60 backdrop-blur-sm sm:items-center sm:p-4"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
          <motion.div role="dialog" aria-modal="true" aria-label={title}
            className={cx('scroll-thin max-h-[92vh] w-full overflow-y-auto rounded-t-3xl border border-slate-200/70 bg-white shadow-2xl sm:rounded-3xl dark:border-night-700 dark:bg-night-800', huge ? 'sm:max-w-6xl' : wide ? 'sm:max-w-3xl' : 'sm:max-w-xl')}
            initial={{ y: 40, opacity: 0, scale: 0.98 }} animate={{ y: 0, opacity: 1, scale: 1 }} exit={{ y: 30, opacity: 0 }}
            transition={{ type: 'spring', damping: 28, stiffness: 320 }}>
            <div className="sticky top-0 z-10 flex items-center gap-3 border-b border-slate-100 bg-white/95 px-6 py-4 backdrop-blur dark:border-night-700 dark:bg-night-800/95">
              {Icon && <span className="grid size-9 place-items-center rounded-xl bg-brand-50 text-brand-500 dark:bg-brand-500/15"><Icon className="size-5" /></span>}
              <h3 className="flex-1 truncate text-lg font-bold text-slate-900 dark:text-white">{title}</h3>
              <button className="icon-btn" onClick={onClose} aria-label="Fermer"><X className="size-5" /></button>
            </div>
            <div className="p-6">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

// ---------- Bandeau de page (même identité que l'accueil) ----------
export function PageHero({ icon: Icon, title, subtitle, children }) {
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
      className="hero-bg relative mb-6 overflow-hidden rounded-3xl px-6 py-6 text-white shadow-xl shadow-navy-900/20 sm:px-8">
      {Icon && <Icon aria-hidden className="pointer-events-none absolute -right-4 -bottom-8 size-40 rotate-12 text-white/10" strokeWidth={1.25} />}
      <div className="relative flex flex-wrap items-center gap-4">
        {Icon && <span className="grid size-12 place-items-center rounded-2xl bg-white/15 ring-1 ring-white/25 backdrop-blur"><Icon className="size-6" /></span>}
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">{title}</h1>
          {subtitle && <p className="mt-1 max-w-2xl text-sm text-blue-100/90">{subtitle}</p>}
        </div>
        {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
      </div>
    </motion.div>
  );
}

// ---------- Cartes chiffrées ----------
const TONES = {
  blue: ['from-blue-500 to-blue-700', '#1f6feb', 'shadow-blue-500/30'],
  green: ['from-emerald-400 to-emerald-600', '#12c48b', 'shadow-emerald-500/30'],
  purple: ['from-violet-500 to-purple-700', '#7c4dff', 'shadow-violet-500/30'],
  orange: ['from-amber-400 to-orange-500', '#f59e0b', 'shadow-amber-500/30'],
  red: ['from-rose-400 to-red-600', '#e5484d', 'shadow-red-500/30'],
};

function Wave({ color, id }) {
  return (
    <svg aria-hidden viewBox="0 0 200 40" preserveAspectRatio="none" className="pointer-events-none absolute inset-x-0 bottom-0 h-10 w-full opacity-70">
      <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={color} stopOpacity=".25" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
      <path d="M0 30 C 30 34, 50 14, 90 22 S 150 30, 200 8 L200 40 L0 40Z" fill={`url(#${id})`} />
      <path d="M0 30 C 30 34, 50 14, 90 22 S 150 30, 200 8" fill="none" stroke={color} strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export function StatCard({ icon: Icon, color = 'blue', label, value, sub, delay = 0 }) {
  const [grad, hex, sh] = TONES[color];
  const id = 'w' + label.replace(/\W/g, '');
  return (
    <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay, duration: 0.4 }} whileHover={{ y: -3 }}
      className="card relative overflow-hidden p-5 pb-9">
      <div className="flex items-center gap-4">
        <span className={cx('grid size-14 shrink-0 place-items-center rounded-full bg-gradient-to-br text-white shadow-lg', grad, sh)}><Icon className="size-6" /></span>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-slate-600 dark:text-slate-300">{label}</p>
          <p className="text-2xl leading-tight font-extrabold break-words text-slate-900 sm:text-[26px] dark:text-white">{value}</p>
          {sub && <p className="truncate text-xs font-semibold" style={{ color: hex }}>{sub}</p>}
        </div>
      </div>
      <Wave color={hex} id={id} />
    </motion.div>
  );
}

// ---------- Petits éléments ----------
const BADGE = {
  green: 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300',
  blue: 'bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300',
  amber: 'bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300',
  red: 'bg-red-50 text-red-700 dark:bg-red-500/15 dark:text-red-300',
  gray: 'bg-slate-100 text-slate-600 dark:bg-night-700 dark:text-slate-300',
  purple: 'bg-violet-50 text-violet-700 dark:bg-violet-500/15 dark:text-violet-300',
};
export const Badge = ({ value, t }) => (value ? <span className={cx('badge', BADGE[t || tone(value)])}>{value}</span> : null);

export function Empty({ icon: Icon, children }) {
  return (
    <div className="flex flex-col items-center gap-3 px-4 py-12 text-center text-sm text-slate-400">
      {Icon && <span className="grid size-14 place-items-center rounded-full bg-slate-100 text-slate-400 dark:bg-night-700"><Icon className="size-6" /></span>}
      <p>{children}</p>
    </div>
  );
}

export function Chips({ items, value, onChange }) {
  return (
    <div className="scroll-thin -mx-1 flex gap-2 overflow-x-auto px-1 pb-1">
      {items.map(([v, label, n]) => (
        <button key={v} type="button" onClick={() => onChange(v)} className={cx('chip', v === value && 'chip-on')}>
          {label}{n != null && <b className={cx('text-xs', v === value ? 'text-white/80' : 'text-brand-500')}>{n}</b>}
        </button>
      ))}
    </div>
  );
}

export const Field = ({ label, children, full }) => (
  <div className={full ? 'sm:col-span-2' : ''}><label className="label">{label}</label>{children}</div>
);

// Champ de formulaire selon le type de colonne (t, n, d, x, liste)
export function FieldInput({ ty, value, onChange, ...rest }) {
  if (Array.isArray(ty)) return <select className="input" value={value} onChange={(e) => onChange(e.target.value)} {...rest}>{ty.map((o) => (Array.isArray(o) ? <option key={o[0]} value={o[0]}>{o[1]}</option> : <option key={o}>{o}</option>))}</select>;
  if (ty === 'x') return <textarea className="input min-h-24" rows={3} value={value} onChange={(e) => onChange(e.target.value)} {...rest} />;
  return <input className="input" type={ty === 'n' ? 'number' : ty === 'd' ? 'date' : 'text'} min={ty === 'n' ? 0 : undefined} value={value} onChange={(e) => onChange(e.target.value)} {...rest} />;
}

export const Progress = ({ value, color = '#1f6feb' }) => (
  <div className="flex items-center gap-3">
    <div className="h-2 min-w-20 flex-1 overflow-hidden rounded-full bg-slate-100 dark:bg-night-700">
      <motion.div className="h-full rounded-full" style={{ background: color }} initial={{ width: 0 }} animate={{ width: Math.max(0, Math.min(100, value)) + '%' }} transition={{ duration: 0.8, ease: 'easeOut' }} />
    </div>
    <span className="w-10 text-right text-xs font-bold text-slate-700 dark:text-slate-200">{Math.round(value)}%</span>
  </div>
);

import { useState } from 'react';
import { motion } from 'framer-motion';
import { GraduationCap, Lock, Moon, Pill, ShieldCheck, Sun, User } from 'lucide-react';
import { api } from '../lib/api';
import { useTheme } from '../lib/theme';
import { Logo } from '../components/ui';

export default function Login({ onLogin }) {
  const { dark, toggle } = useTheme();
  const [u, setU] = useState('');
  const [p, setP] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr('');
    try { onLogin(await api('POST', '/api/login', { username: u, password: p })); }
    catch (x) { setErr(x.message); setBusy(false); }
  };
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hero-bg relative hidden overflow-hidden p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <GraduationCap aria-hidden className="absolute top-24 -right-10 size-72 -rotate-12 text-white/10" strokeWidth={1} />
        <Pill aria-hidden className="absolute -bottom-10 left-10 size-64 rotate-45 text-white/10" strokeWidth={1} />
        <div className="relative flex items-center gap-4">
          <span className="grid size-16 place-items-center overflow-hidden rounded-2xl bg-white p-1 shadow-lg"><Logo alt="" className="size-full object-contain" /></span>
          <div><p className="text-2xl font-extrabold tracking-wide">ADEPHARM</p><p className="text-xs font-semibold tracking-[.25em] text-blue-200">CÔTE D’IVOIRE</p></div>
        </div>
        <div className="relative max-w-md">
          <h1 className="text-4xl leading-tight font-extrabold">Le pilotage de votre association, <span className="text-mint-400">en toute simplicité.</span></h1>
          <p className="mt-4 text-blue-100/90">Membres, finances, projets, documents et archives : tout le bureau au même endroit, en toute sécurité.</p>
        </div>
        <p className="font-script relative text-2xl text-blue-100/90">Ensemble, pour une pharmacie d’excellence</p>
      </div>
      <div className="relative flex items-center justify-center p-6">
        <button className="icon-btn absolute top-4 right-4" onClick={toggle} aria-label="Changer de thème">{dark ? <Sun className="size-5" /> : <Moon className="size-5" />}</button>
        <motion.form onSubmit={submit} initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="card w-full max-w-md p-8">
          <div className="mb-6 flex items-center gap-3 lg:hidden">
            <span className="grid size-12 place-items-center overflow-hidden rounded-xl bg-white p-1 shadow ring-1 ring-slate-200"><Logo alt="" className="size-full object-contain" /></span>
            <p className="text-xl font-extrabold">ADEPHARM</p>
          </div>
          <span className="mb-4 grid size-12 place-items-center rounded-2xl bg-brand-50 text-brand-500 dark:bg-brand-500/15"><ShieldCheck className="size-6" /></span>
          <h2 className="text-2xl font-extrabold text-slate-900 dark:text-white">Connexion</h2>
          <p className="mt-1 mb-6 text-sm text-slate-500">Entrez votre identifiant et votre mot de passe.</p>
          <label className="label" htmlFor="u1">Identifiant</label>
          <div className="relative mb-4"><User className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input id="u1" className="input pl-11" autoFocus autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} /></div>
          <label className="label" htmlFor="p1">Mot de passe</label>
          <div className="relative mb-2"><Lock className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input id="p1" type="password" className="input pl-11" autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} /></div>
          <p className="mb-4 min-h-5 text-sm font-medium text-red-600" role="alert">{err}</p>
          <button className="btn btn-primary w-full py-3" disabled={busy || !u || !p}>{busy ? 'Connexion…' : 'Entrer'}</button>
        </motion.form>
      </div>
    </div>
  );
}

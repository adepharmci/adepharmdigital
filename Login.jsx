import { useState } from 'react';
import { motion } from 'framer-motion';
import { GraduationCap, KeyRound, Lock, Moon, Pill, ShieldCheck, Sun, User } from 'lucide-react';
import { api } from '../lib/api';
import { useTheme } from '../lib/theme';
import { Logo } from '../components/ui';

export default function Login({ onLogin }) {
  const { dark, toggle } = useTheme();
  const [u, setU] = useState('');
  const [p, setP] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [need, setNeed] = useState(false); // le serveur demande le code de double authentification
  const [code, setCode] = useState('');
  const [mode, setMode] = useState('login'); // login | forgot | code : mot de passe oublié, puis code remis par le président
  const [info, setInfo] = useState('');
  const [np, setNp] = useState({ code: '', pw: '', pw2: '' });
  const go = (m) => { setMode(m); setErr(''); setInfo(''); };
  const forgot = async (e) => {
    e.preventDefault();
    setBusy(true); setErr('');
    try { await api('POST', '/api/password/forgot', { username: u }); setInfo('Demande envoyée. Le président a été prévenu : il vous remettra un code (en main propre, par téléphone ou par WhatsApp). Quand vous l’avez, choisissez « J’ai un code ».'); }
    catch (x) { setErr(x.message); }
    setBusy(false);
  };
  const reset = async (e) => {
    e.preventDefault();
    if (np.pw !== np.pw2) { setErr('Les deux mots de passe ne sont pas identiques.'); return; }
    setBusy(true); setErr('');
    try {
      await api('POST', '/api/password/reset', { username: u, code: np.code, password: np.pw });
      setNp({ code: '', pw: '', pw2: '' }); setP(''); setMode('login'); setInfo('Mot de passe modifié. Connectez-vous avec le nouveau mot de passe.');
    } catch (x) { setErr(x.message); }
    setBusy(false);
  };
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      const r = await api('POST', '/api/login', need ? { username: u, password: p, code } : { username: u, password: p });
      if (r.need_2fa) { setNeed(true); setBusy(false); return; }
      onLogin(r);
    }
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
        {mode !== 'login' ? (
          <motion.form key={mode} onSubmit={mode === 'forgot' ? forgot : reset} initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="card w-full max-w-md p-8">
            <span className="mb-4 grid size-12 place-items-center rounded-2xl bg-brand-50 text-brand-500 dark:bg-brand-500/15"><KeyRound className="size-6" /></span>
            <h2 className="text-2xl font-extrabold text-slate-900 dark:text-white">{mode === 'forgot' ? 'Mot de passe oublié' : 'Nouveau mot de passe'}</h2>
            <p className="mt-1 mb-6 text-sm text-slate-500">{mode === 'forgot' ? 'Indiquez votre identifiant : le président est prévenu et vous remet un code à usage unique.' : 'Saisissez votre identifiant, le code remis par le président et votre nouveau mot de passe.'}</p>
            <label className="label" htmlFor="u2">Identifiant</label>
            <div className="relative mb-4"><User className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input id="u2" className="input pl-11" autoFocus autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} /></div>
            {mode === 'code' && (
              <>
                <label className="label" htmlFor="c2">Code remis par le président</label>
                <input id="c2" className="input mb-4 tracking-widest uppercase" autoComplete="off" placeholder="ABCD-EFGH" value={np.code} onChange={(e) => setNp({ ...np, code: e.target.value })} />
                <label className="label" htmlFor="n1">Nouveau mot de passe (8 min., lettres et chiffres)</label>
                <input id="n1" type="password" className="input mb-4" autoComplete="new-password" value={np.pw} onChange={(e) => setNp({ ...np, pw: e.target.value })} />
                <label className="label" htmlFor="n2">Confirmer le mot de passe</label>
                <input id="n2" type="password" className="input mb-2" autoComplete="new-password" value={np.pw2} onChange={(e) => setNp({ ...np, pw2: e.target.value })} />
              </>
            )}
            {info && mode === 'forgot' && <p className="mb-2 rounded-xl bg-emerald-50 p-3 text-sm font-medium text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300" role="status">{info}</p>}
            <p className="mb-4 min-h-5 text-sm font-medium text-red-600" role="alert">{err}</p>
            <button className="btn btn-primary w-full py-3" disabled={busy || !u.trim() || (mode === 'code' && (!np.code.trim() || !np.pw))}>{busy ? 'Un instant…' : mode === 'forgot' ? 'Prévenir le président' : 'Enregistrer le mot de passe'}</button>
            <div className="mt-4 flex flex-wrap justify-between gap-2 text-sm font-semibold text-brand-500">
              {mode === 'forgot' ? <button type="button" className="underline" onClick={() => go('code')}>J’ai un code</button> : <button type="button" className="underline" onClick={() => go('forgot')}>Je n’ai pas de code</button>}
              <button type="button" className="underline" onClick={() => go('login')}>Retour à la connexion</button>
            </div>
          </motion.form>
        ) : (
        <motion.form onSubmit={submit} initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="card w-full max-w-md p-8">
          <div className="mb-6 flex items-center gap-3 lg:hidden">
            <span className="grid size-12 place-items-center overflow-hidden rounded-xl bg-white p-1 shadow ring-1 ring-slate-200"><Logo alt="" className="size-full object-contain" /></span>
            <p className="text-xl font-extrabold">ADEPHARM</p>
          </div>
          <span className="mb-4 grid size-12 place-items-center rounded-2xl bg-brand-50 text-brand-500 dark:bg-brand-500/15"><ShieldCheck className="size-6" /></span>
          <h2 className="text-2xl font-extrabold text-slate-900 dark:text-white">Connexion</h2>
          <p className="mt-1 mb-6 text-sm text-slate-500">{need ? 'Entrez le code à 6 chiffres de votre application d’authentification, ou un code de secours.' : 'Entrez votre identifiant et votre mot de passe.'}</p>
          {!need ? (
            <>
          <label className="label" htmlFor="u1">Identifiant</label>
          <div className="relative mb-4"><User className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input id="u1" className="input pl-11" autoFocus autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} /></div>
          <label className="label" htmlFor="p1">Mot de passe</label>
          <div className="relative mb-2"><Lock className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input id="p1" type="password" className="input pl-11" autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} /></div>
            </>
          ) : (
            <>
              <label className="label" htmlFor="c1">Code de vérification</label>
              <div className="relative mb-2"><ShieldCheck className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input id="c1" className="input pl-11 tracking-widest" autoFocus autoComplete="one-time-code" inputMode="text" placeholder="123 456" value={code} onChange={(e) => setCode(e.target.value)} /></div>
              <button type="button" className="mb-2 text-sm font-semibold text-brand-500 underline" onClick={() => { setNeed(false); setCode(''); setErr(''); }}>Retour</button>
            </>
          )}
          {!need && <button type="button" className="mb-3 text-sm font-semibold text-brand-500 underline" onClick={() => go('forgot')}>Mot de passe oublié ?</button>}
          {info && <p className="mb-2 rounded-xl bg-emerald-50 p-3 text-sm font-medium text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300" role="status">{info}</p>}
          <p className="mb-4 min-h-5 text-sm font-medium text-red-600" role="alert">{err}</p>
          <button className="btn btn-primary w-full py-3" disabled={busy || !u || !p || (need && !code.trim())}>{busy ? 'Connexion…' : need ? 'Vérifier' : 'Entrer'}</button>
        </motion.form>
        )}
      </div>
    </div>
  );
}

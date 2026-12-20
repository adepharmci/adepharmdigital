import { useEffect, useState } from 'react';
import { Copy, ShieldCheck, ShieldOff, Smartphone } from 'lucide-react';
import { api } from '../lib/api';
import { Badge, useToast } from './ui';

// Double authentification (application d'authentification + codes de secours).
// onDone : appelé quand l'activation est terminée et que les codes de secours ont été notés.
export default function TwoFactor({ onDone }) {
  const toast = useToast();
  const [st, setSt] = useState(null);       // état renvoyé par le serveur
  const [mode, setMode] = useState('idle'); // idle | pw | setup | codes | manage
  const [pw, setPw] = useState('');
  const [code, setCode] = useState('');
  const [setup, setSetup] = useState(null); // { secret, uri }
  const [codes, setCodes] = useState([]);
  const [busy, setBusy] = useState(false);

  const load = async () => { try { setSt(await api('GET', '/api/2fa')); } catch (e) { toast(e.message, 'err'); } };
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);

  const reset = () => { setMode('idle'); setPw(''); setCode(''); setSetup(null); };
  const run = async (fn) => { setBusy(true); try { await fn(); } catch (e) { toast(e.message, 'err'); } finally { setBusy(false); } };

  const start = (e) => { e.preventDefault(); run(async () => { setSetup(await api('POST', '/api/2fa/setup', { password: pw })); setPw(''); setMode('setup'); }); };
  const enable = (e) => { e.preventDefault(); run(async () => { const r = await api('POST', '/api/2fa/enable', { code }); setCodes(r.codes); setCode(''); setMode('codes'); }); };
  const regen = (e) => { e.preventDefault(); run(async () => { const r = await api('POST', '/api/2fa/codes', { password: pw, code }); setCodes(r.codes); setPw(''); setCode(''); setMode('codes'); await load(); }); };
  const disable = (e) => { e.preventDefault(); run(async () => { await api('POST', '/api/2fa/disable', { password: pw, code }); toast('Double authentification désactivée.'); reset(); await load(); }); };
  const finish = async () => { reset(); setCodes([]); await load(); onDone && onDone(); };
  const copyCodes = async () => { try { await navigator.clipboard.writeText(codes.join('\n')); toast('Codes copiés.'); } catch { toast('Copie impossible : notez les codes à la main.', 'err'); } };

  if (!st) return <div className="card p-6 text-sm text-slate-500">Chargement…</div>;
  const fld = 'input';
  return (
    <div className="card space-y-4 p-6">
      <h3 className="flex items-center gap-2 font-bold text-slate-900 dark:text-white">
        {st.enabled ? <ShieldCheck className="size-5 text-emerald-600" /> : <ShieldOff className="size-5 text-slate-400" />}
        Double authentification
        <Badge value={st.enabled ? 'Active' : 'Inactive'} t={st.enabled ? 'green' : 'gray'} />
      </h3>

      {mode === 'codes' ? (
        <div className="space-y-3">
          <p className="text-sm font-medium text-slate-700 dark:text-slate-200">Voici vos 8 codes de secours. Chacun ne sert qu’une fois, si vous perdez votre téléphone. <strong>Ils ne seront plus jamais affichés.</strong> Notez-les sur papier ou dans un gestionnaire de mots de passe.</p>
          <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-4 font-mono text-base tracking-wider dark:bg-white/5">
            {codes.map((c) => <span key={c}>{c}</span>)}
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-ghost" onClick={copyCodes}><Copy className="size-4" />Copier</button>
            <button type="button" className="btn btn-primary" onClick={finish}>J’ai noté mes codes</button>
          </div>
        </div>
      ) : mode === 'setup' && setup ? (
        <form onSubmit={enable} className="space-y-3">
          <p className="text-sm text-slate-600 dark:text-slate-300"><strong>1.</strong> Installez une application d’authentification sur votre téléphone (Google Authenticator, Microsoft Authenticator, Aegis…).</p>
          <p className="text-sm text-slate-600 dark:text-slate-300"><strong>2.</strong> Ajoutez un compte, choisissez « saisir une clé », puis entrez cette clé (ou touchez le lien sur le téléphone) :</p>
          <p className="rounded-xl bg-slate-50 p-3 text-center font-mono text-sm font-bold tracking-widest select-all dark:bg-white/5">{setup.secret.split(' ').map((g, i) => <span key={i} className="inline-block">{g}{' '}</span>)}</p>
          <p className="text-center"><a className="text-sm font-semibold text-brand-500 underline" href={setup.uri}><Smartphone className="mr-1 inline size-4" />Ouvrir dans l’application d’authentification</a></p>
          <p className="text-sm text-slate-600 dark:text-slate-300"><strong>3.</strong> Entrez le code à 6 chiffres affiché :</p>
          <input className={fld} inputMode="numeric" autoComplete="one-time-code" maxLength={7} placeholder="123 456" value={code} onChange={(e) => setCode(e.target.value)} />
          <div className="flex gap-2"><button type="button" className="btn btn-ghost" onClick={reset}>Annuler</button><button className="btn btn-primary" disabled={busy || code.replace(/\s/g, '').length !== 6}>Activer</button></div>
        </form>
      ) : mode === 'pw' ? (
        <form onSubmit={start} className="space-y-3">
          <p className="text-sm text-slate-500">Pour votre sécurité, confirmez votre mot de passe.</p>
          <input type="password" className={fld} autoFocus autoComplete="current-password" placeholder="Mot de passe" value={pw} onChange={(e) => setPw(e.target.value)} />
          <div className="flex gap-2"><button type="button" className="btn btn-ghost" onClick={reset}>Annuler</button><button className="btn btn-primary" disabled={busy || !pw}>Continuer</button></div>
        </form>
      ) : mode === 'manage' ? (
        <form className="space-y-3" onSubmit={(e) => e.preventDefault()}>
          <p className="text-sm text-slate-500">Confirmez avec votre mot de passe et le code à 6 chiffres de l’application.</p>
          <input type="password" className={fld} autoComplete="current-password" placeholder="Mot de passe" value={pw} onChange={(e) => setPw(e.target.value)} />
          <input className={fld} inputMode="numeric" autoComplete="one-time-code" maxLength={7} placeholder="Code à 6 chiffres" value={code} onChange={(e) => setCode(e.target.value)} />
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-ghost" onClick={reset}>Annuler</button>
            <button type="submit" className="btn btn-primary" disabled={busy || !pw || code.replace(/\s/g, '').length !== 6} onClick={regen}>Nouveaux codes de secours</button>
            {!st.required && <button type="submit" className="btn btn-danger" disabled={busy || !pw || code.replace(/\s/g, '').length !== 6} onClick={disable}>Désactiver</button>}
          </div>
        </form>
      ) : st.enabled ? (
        <div className="space-y-3">
          <p className="text-sm text-slate-500">Un code de votre téléphone est demandé à chaque connexion.</p>
          <p className={`text-sm font-medium ${st.codes_left <= 2 ? 'text-amber-600' : 'text-slate-600 dark:text-slate-300'}`}>Codes de secours restants : {st.codes_left}{st.codes_left <= 2 ? ' — pensez à en générer de nouveaux.' : ''}</p>
          <button className="btn btn-ghost" onClick={() => setMode('manage')}>Gérer</button>
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-sm text-slate-500">{st.required ? 'Obligatoire pour votre rôle. ' : st.concerned ? 'Fortement recommandée pour votre rôle. ' : ''}Protège votre compte même si votre mot de passe est découvert : il faut aussi le code de votre téléphone.</p>
          <button className="btn btn-primary" onClick={() => setMode('pw')}>Activer</button>
        </div>
      )}
    </div>
  );
}

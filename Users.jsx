import { useEffect, useState } from 'react';
import { Check, Copy, KeyRound, Pencil, ShieldOff, Trash2, UserCog, UserPlus } from 'lucide-react';
import { api } from '../lib/api';
import { ROLES, ROLE_OPTIONS, displayName, ts } from '../lib/config';
import { PAGES } from '../components/icons';
import { Badge, Empty, Field, Modal, PageHero, useToast } from '../components/ui';

export default function Users({ me }) {
  const toast = useToast();
  const [U, setU] = useState(null);
  const [f, setF] = useState({ username: '', display_name: '', password: '', role: 'lecteur' });
  const load = async () => { try { setU((await api('GET', '/api/users')).users); } catch (x) { toast(x.message, 'err'); setU([]); } };
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);

  const create = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/users', f); setF({ username: '', display_name: '', password: '', role: 'lecteur' }); toast('Compte créé.'); load(); }
    catch (x) { toast(x.message, 'err'); }
  };
  const rename = async (x) => {
    const n = prompt(`Nom affiché pour « ${x.username} » (laisser vide pour utiliser l’identifiant) :`, x.display_name || '');
    if (n === null) return;
    try { await api('PUT', '/api/users/' + encodeURIComponent(x.username), { display_name: n }); toast('Nom affiché modifié.'); load(); }
    catch (e) { toast(e.message, 'err'); }
  };
  const [rp, setRp] = useState(null); // { user, pw }
  const reset = async (e) => {
    e.preventDefault();
    try { await api('PUT', '/api/users/' + encodeURIComponent(rp.user), { password: rp.pw }); toast('Mot de passe modifié. Le compte est déconnecté partout.'); setRp(null); }
    catch (x) { toast(x.message, 'err'); }
  };
  const [r2, setR2] = useState(null); // { user, pw } : réinitialisation de la double authentification
  const reset2fa = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/users/' + encodeURIComponent(r2.user) + '/2fa/reset', { password: r2.pw }); toast('Double authentification réinitialisée : le compte la reconfigurera à sa prochaine connexion.'); setR2(null); load(); }
    catch (x) { toast(x.message, 'err'); }
  };
  const [rc, setRc] = useState(null); // { user, pw, code, until } : code de réinitialisation du mot de passe (mot de passe oublié)
  const issue = async (e) => {
    e.preventDefault();
    try { const r = await api('POST', '/api/users/' + encodeURIComponent(rc.user) + '/reset-code', { password: rc.pw }); setRc({ ...rc, pw: '', code: r.code, until: r.expires_at, minutes: r.minutes }); load(); }
    catch (x) { toast(x.message, 'err'); }
  };
  const dismiss = async (name) => {
    try { await api('DELETE', '/api/users/' + encodeURIComponent(name) + '/reset-code'); toast('Demande classée.'); load(); } catch (x) { toast(x.message, 'err'); }
  };
  const copy = async () => { try { await navigator.clipboard.writeText(rc.code); toast('Code copié.'); } catch { toast('Copie impossible : recopiez le code à la main.', 'err'); } };
  const remove = async (u) => {
    if (!confirm('Supprimer ce compte ?')) return;
    try { await api('DELETE', '/api/users/' + encodeURIComponent(u)); load(); } catch (x) { toast(x.message, 'err'); }
  };

  return (
    <div className="space-y-6">
      <PageHero icon={UserCog} title="Utilisateurs" subtitle={PAGES.usr.sub} />
      <form onSubmit={create} className="card grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_1fr_1fr_auto] lg:items-end">
        <Field label="Identifiant"><input className="input" autoComplete="off" value={f.username} onChange={(e) => setF((x) => ({ ...x, username: e.target.value }))} /></Field>
        <Field label="Nom affiché (facultatif)"><input className="input" placeholder="ex. Yvann Gnacadja" value={f.display_name} onChange={(e) => setF((x) => ({ ...x, display_name: e.target.value }))} /></Field>
        <Field label="Mot de passe (8 min., lettres et chiffres)"><input type="password" className="input" autoComplete="new-password" value={f.password} onChange={(e) => setF((x) => ({ ...x, password: e.target.value }))} /></Field>
        <Field label="Rôle"><select className="input" value={f.role} onChange={(e) => setF((x) => ({ ...x, role: e.target.value }))}>{ROLE_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
        <button className="btn btn-primary"><UserPlus className="size-4" />Créer</button>
      </form>
      <div className="card scroll-thin overflow-x-auto">
        <table className="w-full min-w-max">
          <thead><tr><th className="th">Identifiant</th><th className="th">Nom affiché</th><th className="th">Rôle</th><th className="th">2FA</th><th className="th" /></tr></thead>
          <tbody>
            {(U || []).map((x) => (
              <tr key={x.username} className="tr">
                <td className="td font-semibold text-slate-900 dark:text-white">
                  {x.username}
                  {x.reset_code_active && <span className="mt-1 block"><Badge value={`Code remis, valable jusqu’à ${ts(x.reset_code_until).split(' ').pop()}`} t="blue" /></span>}
                  {!x.reset_code_active && x.reset_requested && <span className="mt-1 block"><Badge value="Mot de passe oublié : demande en attente" t="amber" /></span>}
                </td>
                <td className="td">{displayName(x)}</td>
                <td className="td"><Badge value={ROLES[x.role]} t={x.role === 'president' ? 'blue' : 'gray'} /></td>
                <td className="td"><Badge value={x.twofa ? 'Active' : 'Non'} t={x.twofa ? 'green' : 'gray'} /></td>
                <td className="td text-right">
                  <div className="flex items-center justify-end gap-1">
                    <button className="icon-btn" onClick={() => rename(x)} title="Modifier le nom affiché"><Pencil className="size-4" /></button>
                    {x.username === me.username ? <span className="text-xs text-slate-400">(vous)</span> : (
                      <>
                      {x.twofa && <button className="icon-btn" onClick={() => setR2({ user: x.username, pw: '' })} title="Réinitialiser la double authentification (téléphone perdu)"><ShieldOff className="size-4" /></button>}
                      {(x.reset_requested || x.reset_code_active) && <button className="icon-btn" onClick={() => dismiss(x.username)} title="Classer la demande / annuler le code"><Check className="size-4" /></button>}
                      <button className={x.reset_requested ? 'btn btn-primary btn-sm' : 'btn btn-ghost btn-sm'} onClick={() => setRc({ user: x.username, pw: '', code: '' })} title="Génère un code à usage unique à remettre à la personne"><KeyRound className="size-3.5" />Code de réinitialisation</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => setRp({ user: x.username, pw: '' })}><KeyRound className="size-3.5" />Nouveau mot de passe</button>
                      <button className="icon-btn hover:!text-red-600" onClick={() => remove(x.username)} title="Supprimer"><Trash2 className="size-4" /></button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {U && !U.length && <Empty icon={UserCog}>Aucun utilisateur.</Empty>}
      </div>
      <Modal open={!!r2} onClose={() => setR2(null)} title={`Réinitialiser la double authentification — ${r2?.user || ''}`} icon={ShieldOff}>
        {r2 && (
          <form onSubmit={reset2fa} className="space-y-4">
            <p className="text-sm text-slate-500">À utiliser si cette personne a perdu son téléphone et ses codes de secours. Elle est déconnectée partout et devra reconfigurer la double authentification. Confirmez avec <strong>votre</strong> mot de passe.</p>
            <Field label="Votre mot de passe"><input type="password" className="input" autoFocus autoComplete="current-password" value={r2.pw} onChange={(e) => setR2({ ...r2, pw: e.target.value })} /></Field>
            <div className="flex justify-end gap-2"><button type="button" className="btn btn-ghost" onClick={() => setR2(null)}>Annuler</button><button className="btn btn-primary" disabled={!r2.pw}>Réinitialiser</button></div>
          </form>
        )}
      </Modal>
      <Modal open={!!rc} onClose={() => setRc(null)} title={`Code de réinitialisation — ${rc?.user || ''}`} icon={KeyRound}>
        {rc && !rc.code && (
          <form onSubmit={issue} className="space-y-4">
            <p className="text-sm text-slate-500">Un code à usage unique est généré pour <strong>{rc.user}</strong>. Il est valable 30 minutes et affiché une seule fois : remettez-le à la personne (en main propre, par téléphone ou par WhatsApp). Elle choisira elle-même son nouveau mot de passe, que vous ne connaîtrez pas. Confirmez avec <strong>votre</strong> mot de passe.</p>
            <Field label="Votre mot de passe"><input type="password" className="input" autoFocus autoComplete="current-password" value={rc.pw} onChange={(e) => setRc({ ...rc, pw: e.target.value })} /></Field>
            <div className="flex justify-end gap-2"><button type="button" className="btn btn-ghost" onClick={() => setRc(null)}>Annuler</button><button className="btn btn-primary" disabled={!rc.pw}>Générer le code</button></div>
          </form>
        )}
        {rc && rc.code && (
          <div className="space-y-4 text-center">
            <p className="text-sm text-slate-500">À remettre à <strong>{rc.user}</strong>. Ce code ne sera plus affiché.</p>
            <p className="rounded-2xl bg-slate-100 py-5 font-mono text-4xl font-extrabold tracking-[.25em] text-slate-900 select-all dark:bg-night-900 dark:text-white">{rc.code}</p>
            <p className="text-xs text-slate-400">Valable {rc.minutes} minutes (jusqu’à {ts(rc.until).split(' ').pop()}), 5 essais maximum. Sur l’écran de connexion : « Mot de passe oublié ? » puis « J’ai un code ».</p>
            <div className="flex flex-wrap justify-center gap-2"><button className="btn btn-ghost" onClick={copy}><Copy className="size-4" />Copier</button><button className="btn btn-ghost" onClick={() => window.open(`https://wa.me/?text=${encodeURIComponent(`Votre code de réinitialisation ADEPHARM : ${rc.code} (valable ${rc.minutes} minutes). Sur l’écran de connexion : « Mot de passe oublié ? » puis « J’ai un code ».`)}`, '_blank', 'noopener')}>WhatsApp</button><button className="btn btn-primary" onClick={() => setRc(null)}>Terminé</button></div>
          </div>
        )}
      </Modal>
      <Modal open={!!rp} onClose={() => setRp(null)} title={`Nouveau mot de passe — ${rp?.user || ''}`} icon={KeyRound}>
        {rp && (
          <form onSubmit={reset} className="space-y-4">
            <Field label="Nouveau mot de passe (8 min., lettres et chiffres)"><input type="password" className="input" autoFocus autoComplete="new-password" value={rp.pw} onChange={(e) => setRp({ ...rp, pw: e.target.value })} /></Field>
            <div className="flex justify-end gap-2"><button type="button" className="btn btn-ghost" onClick={() => setRp(null)}>Annuler</button><button className="btn btn-primary" disabled={!rp.pw}>Enregistrer</button></div>
          </form>
        )}
      </Modal>
    </div>
  );
}

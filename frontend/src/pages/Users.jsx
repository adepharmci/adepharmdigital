import { useEffect, useState } from 'react';
import { KeyRound, Pencil, ShieldOff, Trash2, UserCog, UserPlus } from 'lucide-react';
import { api } from '../lib/api';
import { ROLES, ROLE_OPTIONS, displayName } from '../lib/config';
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
                <td className="td font-semibold text-slate-900 dark:text-white">{x.username}</td>
                <td className="td">{displayName(x)}</td>
                <td className="td"><Badge value={ROLES[x.role]} t={x.role === 'president' ? 'blue' : 'gray'} /></td>
                <td className="td"><Badge value={x.twofa ? 'Active' : 'Non'} t={x.twofa ? 'green' : 'gray'} /></td>
                <td className="td text-right">
                  <div className="flex items-center justify-end gap-1">
                    <button className="icon-btn" onClick={() => rename(x)} title="Modifier le nom affiché"><Pencil className="size-4" /></button>
                    {x.username === me.username ? <span className="text-xs text-slate-400">(vous)</span> : (
                      <>
                      {x.twofa && <button className="icon-btn" onClick={() => setR2({ user: x.username, pw: '' })} title="Réinitialiser la double authentification (téléphone perdu)"><ShieldOff className="size-4" /></button>}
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

import { useEffect, useState } from 'react';
import { Network } from 'lucide-react';
import { api } from '../lib/api';
import { ROLES, displayName } from '../lib/config';
import { Field, Modal, useToast } from './ui';

// Création / modification d'une commission : le président choisit lui-même le nom, la mission et les membres (comptes existants).
export default function CommissionForm({ initial, onClose, onSaved }) {
  const toast = useToast();
  const [users, setUsers] = useState(null);
  const [name, setName] = useState(initial?.name || '');
  const [mission, setMission] = useState(initial?.mission || '');
  const [budget, setBudget] = useState(initial?.budget || '');
  const [sel, setSel] = useState(() => Object.fromEntries((initial?.members || []).map((m) => [m.username, m.role])));
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api('GET', '/api/users').then((r) => setUsers(r.users)).catch((e) => { toast(e.message, 'err'); setUsers([]); });
  }, [toast]);

  const toggle = (u) => setSel((s) => { const n = { ...s }; if (n[u]) delete n[u]; else n[u] = 'membre'; return n; });
  const nbResp = Object.values(sel).filter((r) => r === 'responsable').length;
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    const body = { name, mission, budget: budget === '' ? 0 : +budget, members: Object.entries(sel).map(([username, role]) => ({ username, role })) };
    try {
      if (initial) await api('PUT', `/api/commissions/${initial.id}`, body);
      else await api('POST', '/api/commissions', body);
      toast(initial ? 'Commission modifiée.' : 'Commission créée : les membres sont prévenus.');
      onSaved();
    } catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };

  return (
    <Modal open onClose={onClose} title={initial ? 'Modifier la commission' : 'Nouvelle commission'} icon={Network} wide>
      <form onSubmit={save} className="space-y-4">
        <Field label="Nom de la commission"><input className="input" autoFocus placeholder="ex. Commission communication" value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Mission (facultatif)"><textarea className="input min-h-20" rows={3} placeholder="À quoi sert cette commission ?" value={mission} onChange={(e) => setMission(e.target.value)} /></Field>
        <Field label="Budget alloué (FCFA, facultatif)"><input type="number" min="0" className="input" placeholder="Laisser vide : pas de plafond" value={budget} onChange={(e) => setBudget(e.target.value)} /></Field>
        {budget !== '' && +budget > 0 && <p className="-mt-2 text-xs text-slate-400">La trésorerie ne pourra pas accorder plus que cette enveloppe à la commission. Vous pouvez la revaloriser à tout moment.</p>}
        <div>
          <p className="label">Membres : cochez les personnes que vous choisissez, puis leur fonction</p>
          <div className="scroll-thin max-h-72 space-y-2 overflow-y-auto pr-1">
            {users === null && <p className="py-4 text-center text-sm text-slate-400">Chargement…</p>}
            {users && !users.length && <p className="py-4 text-center text-sm text-slate-400">Aucun compte. Créez d’abord les comptes dans « Utilisateurs ».</p>}
            {(users || []).map((x) => (
              <label key={x.username} className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-100 p-3 dark:border-night-700">
                <input type="checkbox" className="size-4" checked={!!sel[x.username]} onChange={() => toggle(x.username)} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-semibold text-slate-900 dark:text-white">{displayName(x)}</span>
                  <span className="block truncate text-xs text-slate-400">@{x.username} · {ROLES[x.role]}</span>
                </span>
                <select className="input !w-auto py-1.5 text-sm" disabled={!sel[x.username]} value={sel[x.username] || 'membre'} onChange={(e) => setSel({ ...sel, [x.username]: e.target.value })}>
                  <option value="membre">Membre</option>
                  <option value="responsable">Responsable</option>
                </select>
              </label>
            ))}
          </div>
          {Object.keys(sel).length > 0 && nbResp === 0 && <p className="mt-2 text-xs font-medium text-amber-600">Désignez au moins un responsable : seul lui peut adresser des requêtes de financement à la trésorerie.</p>}
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button>
          <button className="btn btn-primary" disabled={busy || name.trim().length < 3}>{busy ? 'Enregistrement…' : initial ? 'Enregistrer' : 'Créer la commission'}</button>
        </div>
      </form>
    </Modal>
  );
}

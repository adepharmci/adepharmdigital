import { useCallback, useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { CalendarClock, Landmark, RefreshCw, Save, ShieldCheck, UserCheck } from 'lucide-react';
import { api } from '../lib/api';
import { ROLES, displayName, fmt, todayStr, ts } from '../lib/config';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import { Badge, Empty, Field, Modal, PageHero, cx, useToast } from '../components/ui';

const nameOf = (users, u) => { const x = users.find((y) => y.username === u); return x ? displayName(x) : u; };
const Card = ({ icon: Icon, title, children, delay = 0 }) => (
  <motion.section initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay }} className="card p-6">
    <h3 className="mb-4 flex items-center gap-2 font-bold text-slate-900 dark:text-white"><Icon className="size-5 text-brand-500" />{title}</h3>{children}
  </motion.section>
);
const Toggle = ({ label, hint, checked, onChange }) => (
  <label className="flex cursor-pointer items-start gap-3 rounded-2xl border border-slate-100 p-3 dark:border-night-700">
    <input type="checkbox" className="mt-1 size-4 accent-brand-500" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    <span><b className="block text-sm">{label}</b><span className="text-xs text-slate-500">{hint}</span></span>
  </label>
);

// Mandat commun président + trésorier, règles de validation, délégation temporaire (réservé au président)
export default function Governance({ me }) {
  const { reload, reloadNotif } = useData();
  const toast = useToast();
  const [g, setG] = useState(null);
  const [st, setSt] = useState(null);
  const [dl, setDl] = useState({ delegate: '', days: 3, reason: '' });
  const [renew, setRenew] = useState(null);
  const load = useCallback(async () => {
    try { const o = await api('GET', '/api/gov'); setG(o); setSt(o.settings); } catch (e) { toast(e.message, 'err'); }
  }, [toast]);
  useEffect(() => { load(); }, [load]);
  if (!g || !st) return <div className="grid place-items-center py-24"><div className="size-10 animate-spin rounded-full border-4 border-brand-500/20 border-t-brand-500" /></div>;

  const m = g.mandate, users = g.users || [];
  const expired = m && m.end_date < todayStr();
  const nowTs = Date.now() / 1000;
  const saveRules = async (e) => {
    e.preventDefault();
    try { setSt(await api('PUT', '/api/gov/settings', st)); toast('Règles de validation enregistrées.'); reload().catch(() => {}); } catch (x) { toast(x.message, 'err'); }
  };
  const grant = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/delegations', { ...dl, days: +dl.days }); toast('Délégation accordée : le délégué est notifié.'); setDl({ delegate: '', days: 3, reason: '' }); load(); } catch (x) { toast(x.message, 'err'); }
  };
  const revoke = async (id) => {
    if (!confirm('Révoquer cette délégation maintenant ?')) return;
    try { await api('DELETE', '/api/delegations/' + id); toast('Délégation révoquée.'); load(); } catch (x) { toast(x.message, 'err'); }
  };
  const openRenew = () => {
    const y = new Date().getFullYear();
    setRenew({ reference: `${y}-${y + 2}`, start_date: todayStr(), end_date: `${y + 2}-${todayStr().slice(5)}`, president: m?.president || me.username, treasurer: m?.treasurer || '', confirm: false });
  };
  const doRenew = async (e) => {
    e.preventDefault();
    try {
      await api('POST', '/api/mandates', { reference: renew.reference, start_date: renew.start_date, end_date: renew.end_date, president: renew.president, treasurer: renew.treasurer, confirm_demotion: renew.confirm });
      toast('Bureau installé : président et trésorier prennent fonction ensemble.'); setRenew(null); await load(); reload().catch(() => {}); reloadNotif();
    } catch (x) { toast(x.message, 'err'); }
  };
  const flag = (k) => (v) => setSt((s) => ({ ...s, [k]: v }));
  const eligible = users.filter((u) => !['president', 'tresorier'].includes(u.role));
  const losing = renew && renew.president !== me.username;

  return (
    <div className="space-y-6">
      <PageHero icon={Landmark} title="Mandat et gouvernance" subtitle={PAGES.gov.sub}>
        <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={openRenew}><RefreshCw className="size-4" />{m ? 'Renouveler le bureau' : 'Installer le bureau'}</button>
      </PageHero>

      <Card icon={Landmark} title="Mandat en cours">
        {m ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div><p className="text-xs text-slate-500">Référence</p><p className="text-lg font-extrabold">{m.reference}</p></div>
            <div><p className="text-xs text-slate-500">Période commune</p><p className="font-bold">{m.start_date.split('-').reverse().join('/')} → {m.end_date.split('-').reverse().join('/')}</p></div>
            <div><p className="text-xs text-slate-500">Président</p><p className="font-bold">{nameOf(users, m.president)}</p></div>
            <div><p className="text-xs text-slate-500">Trésorier</p><p className="font-bold">{nameOf(users, m.treasurer)}</p></div>
            <div className="sm:col-span-2 lg:col-span-4"><Badge value={expired ? 'Mandat arrivé à échéance : à renouveler' : 'Mandat en cours (statut synchronisé : président et trésorier)'} t={expired ? 'amber' : 'green'} /></div>
          </div>
        ) : <p className="text-sm text-slate-500">Aucun mandat défini. Installez le bureau pour associer le président et le trésorier à un même mandat, avec une date commune de prise de fonction et de fin.</p>}
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card icon={ShieldCheck} title="Règles de validation et tarifs" delay={0.05}>
          <form onSubmit={saveRules} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Seuil des dépenses (FCFA)"><input type="number" min="0" className="input" value={st.seuil} onChange={(e) => flag('seuil')(e.target.value)} /></Field>
              <Field label="Alerte dès (% du seuil)"><input type="number" min="0" max="100" className="input" value={st.alert_pct} onChange={(e) => flag('alert_pct')(e.target.value)} /></Field>
              <Field label="Délégation max (jours)"><input type="number" min="1" max="90" className="input" value={st.delegation_max_days} onChange={(e) => flag('delegation_max_days')(e.target.value)} /></Field>
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Frais d’adhésion (FCFA)"><input type="number" min="0" className="input" value={st.adhesion_fee} onChange={(e) => flag('adhesion_fee')(e.target.value)} /></Field>
              <Field label="Cotisation annuelle (FCFA)"><input type="number" min="0" className="input" value={st.cotisation_fee} onChange={(e) => flag('cotisation_fee')(e.target.value)} /></Field>
              <Field label="Contact sur les reçus"><input className="input" placeholder="Adresse · téléphone" value={st.org_contact} onChange={(e) => flag('org_contact')(e.target.value)} /></Field>
            </div>
            <p className="text-xs text-slate-500">Les dépenses jusqu’à {fmt(st.seuil)} FCFA restent sous la responsabilité du trésorier. Au-delà, elles attendent votre validation.</p>
            <div className="grid gap-3">
              <Toggle label="Dépenses au-delà du seuil" hint="Bloquées tant que vous n’avez pas validé." checked={st.rule_depense} onChange={flag('rule_depense')} />
              <Toggle label="Modification d’une opération déjà validée" hint="Passe par une nouvelle demande." checked={st.rule_modif} onChange={flag('rule_modif')} />
              <Toggle label="Annulation d’une opération confirmée" hint="Procédure de régularisation avec décision enregistrée." checked={st.rule_annul} onChange={flag('rule_annul')} />
              <Toggle label="Opérations exceptionnelles" hint="Le trésorier peut demander votre autorisation pour une opération hors courant." checked={st.rule_exception} onChange={flag('rule_exception')} />
              <Toggle label="Justificatif obligatoire" hint="Au moins une pièce jointe pour soumettre une demande." checked={st.proof_required} onChange={flag('proof_required')} />
            </div>
            <button className="btn btn-primary"><Save className="size-4" />Enregistrer les règles</button>
          </form>
        </Card>

        <Card icon={UserCheck} title="Délégation temporaire de validation" delay={0.1}>
          <p className="mb-3 text-sm text-slate-500">Si vous êtes indisponible, désignez un délégué pour une durée limitée. Chaque décision prise par délégation est tracée à son nom et vous est notifiée. Sans délégation, les demandes restent en attente.</p>
          <form onSubmit={grant} className="grid gap-3 sm:grid-cols-3">
            <Field label="Délégué"><select className="input" value={dl.delegate} onChange={(e) => setDl({ ...dl, delegate: e.target.value })}><option value="">— Choisir —</option>{eligible.map((u) => <option key={u.username} value={u.username}>{displayName(u)} ({ROLES[u.role]})</option>)}</select></Field>
            <Field label={`Durée (1–${st.delegation_max_days} jours)`}><input type="number" min="1" max={st.delegation_max_days} className="input" value={dl.days} onChange={(e) => setDl({ ...dl, days: e.target.value })} /></Field>
            <Field label="Motif *"><input className="input" value={dl.reason} onChange={(e) => setDl({ ...dl, reason: e.target.value })} /></Field>
            <div className="sm:col-span-3"><button className="btn btn-primary" disabled={!dl.delegate}><CalendarClock className="size-4" />Accorder la délégation</button></div>
          </form>
          <div className="mt-4 space-y-2">
            {(g.delegations || []).slice(0, 6).map((d) => {
              const active = !d.revoked_at && d.ends_at >= nowTs && d.starts_at <= nowTs;
              return (
                <div key={d.id} className="flex items-center gap-3 rounded-2xl border border-slate-100 p-3 text-sm dark:border-night-700">
                  <div className="min-w-0 flex-1"><b>{nameOf(users, d.delegate)}</b><p className="truncate text-xs text-slate-500">{ts(d.starts_at)} → {ts(d.ends_at)} · {d.reason}</p></div>
                  <Badge value={active ? 'En cours' : d.revoked_at ? 'Révoquée' : 'Terminée'} t={active ? 'green' : 'gray'} />
                  {active && <button className="btn btn-danger btn-sm" onClick={() => revoke(d.id)}>Révoquer</button>}
                </div>
              );
            })}
            {!(g.delegations || []).length && <p className="text-sm text-slate-400">Aucune délégation.</p>}
          </div>
        </Card>
      </div>

      <Card icon={Landmark} title="Historique des mandats" delay={0.15}>
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full min-w-max"><thead><tr><th className="th">Référence</th><th className="th">Période</th><th className="th">Président</th><th className="th">Trésorier</th><th className="th">Statut</th><th className="th">Clôturé le</th></tr></thead>
            <tbody>{g.mandates.map((x) => (
              <tr key={x.id} className="tr"><td className="td font-semibold">{x.reference}</td><td className="td">{x.start_date.split('-').reverse().join('/')} → {x.end_date.split('-').reverse().join('/')}</td><td className="td">{nameOf(users, x.president)}</td><td className="td">{nameOf(users, x.treasurer)}</td>
                <td className="td"><Badge value={x.status === 'en_cours' ? 'En cours' : 'Clos'} t={x.status === 'en_cours' ? 'green' : 'gray'} /></td><td className="td">{x.closed_at ? ts(x.closed_at) : '—'}</td></tr>))}</tbody></table>
          {!g.mandates.length && <Empty icon={Landmark}>Aucun mandat enregistré.</Empty>}
        </div>
      </Card>

      <Modal open={!!renew} onClose={() => setRenew(null)} title={m ? 'Renouveler le bureau' : 'Installer le bureau'} icon={RefreshCw} wide>
        {renew && (
          <form onSubmit={doRenew} className="grid gap-4 sm:grid-cols-2">
            <Field label="Référence du mandat *" full><input className="input" value={renew.reference} onChange={(e) => setRenew({ ...renew, reference: e.target.value })} /></Field>
            <Field label="Prise de fonction (commune) *"><input type="date" className="input" value={renew.start_date} onChange={(e) => setRenew({ ...renew, start_date: e.target.value })} /></Field>
            <Field label="Fin de mandat (commune) *"><input type="date" className="input" value={renew.end_date} onChange={(e) => setRenew({ ...renew, end_date: e.target.value })} /></Field>
            <Field label="Président *"><select className="input" value={renew.president} onChange={(e) => setRenew({ ...renew, president: e.target.value })}>{users.map((u) => <option key={u.username} value={u.username}>{displayName(u)}</option>)}</select></Field>
            <Field label="Trésorier *"><select className="input" value={renew.treasurer} onChange={(e) => setRenew({ ...renew, treasurer: e.target.value })}><option value="">— Choisir —</option>{users.filter((u) => u.username !== renew.president).map((u) => <option key={u.username} value={u.username}>{displayName(u)}</option>)}</select></Field>
            <p className="rounded-2xl bg-slate-50 p-3 text-xs text-slate-600 sm:col-span-2 dark:bg-night-900 dark:text-slate-300">Le mandat actuel est clos et les nouveaux responsables prennent fonction <b>en même temps</b>. Les anciens responsables repassent « Lecteur ». Tout l’historique est conservé. Les demandes en attente doivent être traitées avant.</p>
            {losing && <label className={cx('flex items-start gap-3 rounded-2xl border p-3 text-sm sm:col-span-2', 'border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10')}><input type="checkbox" className="mt-1 size-4" checked={renew.confirm} onChange={(e) => setRenew({ ...renew, confirm: e.target.checked })} /><span>Je comprends que je ne serai plus président après cette opération.</span></label>}
            <div className="flex justify-end gap-2 sm:col-span-2"><button type="button" className="btn btn-ghost" onClick={() => setRenew(null)}>Annuler</button><button className="btn btn-primary" disabled={!renew.treasurer || (losing && !renew.confirm)}>{m ? 'Renouveler' : 'Installer'}</button></div>
          </form>
        )}
      </Modal>
    </div>
  );
}

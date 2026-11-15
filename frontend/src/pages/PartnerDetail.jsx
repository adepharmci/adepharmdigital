import { useState } from 'react';
import { motion } from 'framer-motion';
import { ArrowLeft, Banknote, Coins, Handshake, Pencil, Target, Trash2, Wallet } from 'lucide-react';
import { TX_MODES, TX_TYPES, dfr, fmt, todayStr } from '../lib/config';
import { useData } from '../lib/data';
import { Badge, Empty, Field, FieldInput, PageHero, StatCard, useToast } from '../components/ui';
import { plural, psum } from './Sheet';

const empty = () => ({ id: null, date: todayStr(), type: TX_TYPES[0], montant: '', mode: TX_MODES[0], libelle: '' });

export default function PartnerDetail({ pid, me, go }) {
  const { D, add, set, del } = useData();
  const toast = useToast();
  const p = D.partenaires.find((x) => x.id === pid);
  const [f, setF] = useState(empty());
  const [busy, setBusy] = useState(false);
  const can = me.role !== 'lecteur';
  if (!p) return <div className="card p-8"><Empty icon={Handshake}>Partenaire introuvable (supprimé ?).</Empty><div className="text-center"><button className="btn btn-ghost" onClick={() => go('partenaires')}>← Tous les partenaires</button></div></div>;

  const T = D.transactions.filter((t) => t.partenaire === pid).sort((a, b) => ((b.date || '') < (a.date || '') ? -1 : 1));
  const rec = psum(T, 'Apport reçu'), ver = psum(T, 'Paiement versé'), eng = +p.apport || 0;
  const up = (k) => (v) => setF((x) => ({ ...x, [k]: v }));

  const submit = async (e) => {
    e.preventDefault();
    const o = { partenaire: pid, date: f.date, type: f.type, montant: +f.montant || 0, mode: f.mode, libelle: f.libelle };
    if (!o.date || !o.montant) return toast('La date et le montant sont obligatoires.', 'err');
    setBusy(true);
    try {
      if (f.id) await set('transactions', f.id, o); else await add('transactions', o);
      toast(f.id ? 'Transaction mise à jour.' : 'Transaction ajoutée.');
      setF(empty());
    } catch (x) { toast('Enregistrement refusé : ' + x.message, 'err'); }
    setBusy(false);
  };
  const remove = async (t) => {
    if (!confirm('Supprimer cette transaction ?')) return;
    try { await del('transactions', t.id); } catch (x) { toast('Suppression refusée : ' + x.message, 'err'); }
  };

  return (
    <div className="space-y-6">
      <PageHero icon={Handshake} title={p.nom} subtitle={[p.type, p.contact, p.telephone, p.email].filter(Boolean).join(' · ')}>
        <Badge value={p.statut} />
        <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => go('partenaires')}><ArrowLeft className="size-4" />Tous les partenaires</button>
      </PageHero>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Coins} color="green" label="Total reçu (FCFA)" value={fmt(rec)} sub={plural(T.filter((t) => t.type === 'Apport reçu').length, 'apport')} />
        <StatCard delay={0.05} icon={Banknote} color="red" label="Total versé (FCFA)" value={fmt(ver)} sub={plural(T.filter((t) => t.type === 'Paiement versé').length, 'paiement')} />
        <StatCard delay={0.1} icon={Wallet} color="blue" label="Solde (FCFA)" value={fmt(rec - ver)} sub="reçu − versé" />
        <StatCard delay={0.15} icon={Target} color="orange" label="Engagement (FCFA)" value={fmt(eng)} sub={eng ? `Réalisé : ${Math.round((rec / eng) * 100)} %` : 'non renseigné'} />
      </div>

      {can && (
        <motion.form onSubmit={submit} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="card grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-6">
          <h3 className="font-bold text-slate-900 sm:col-span-2 lg:col-span-6 dark:text-white">{f.id ? 'Modifier la transaction' : 'Nouvelle transaction'}</h3>
          <Field label="Date"><FieldInput ty="d" value={f.date} onChange={up('date')} /></Field>
          <Field label="Type"><FieldInput ty={TX_TYPES} value={f.type} onChange={up('type')} /></Field>
          <Field label="Montant (FCFA)"><FieldInput ty="n" value={f.montant} onChange={up('montant')} /></Field>
          <Field label="Mode"><FieldInput ty={TX_MODES} value={f.mode} onChange={up('mode')} /></Field>
          <div className="sm:col-span-2"><label className="label">Libellé / détail</label><input className="input" value={f.libelle} onChange={(e) => up('libelle')(e.target.value)} /></div>
          <div className="flex justify-end gap-2 sm:col-span-2 lg:col-span-6">
            {f.id && <button type="button" className="btn btn-ghost" onClick={() => setF(empty())}>Annuler</button>}
            <button className="btn btn-primary" disabled={busy}>{f.id ? 'Mettre à jour' : 'Ajouter'}</button>
          </div>
        </motion.form>
      )}

      <div className="card scroll-thin overflow-x-auto">
        <h3 className="px-5 pt-5 font-bold text-slate-900 dark:text-white">Transactions</h3>
        <table className="mt-2 w-full min-w-max">
          <thead><tr><th className="th">Date</th><th className="th">Type</th><th className="th">Montant (FCFA)</th><th className="th">Mode</th><th className="th">Libellé</th>{can && <th className="th" />}</tr></thead>
          <tbody>
            {T.map((t) => (
              <tr key={t.id} className="tr">
                <td className="td">{dfr(t.date)}</td>
                <td className="td"><Badge value={t.type} /></td>
                <td className="td"><b className={t.type === 'Apport reçu' ? 'text-emerald-600' : 'text-red-600'}>{t.type === 'Apport reçu' ? '+' : '−'}{fmt(t.montant)}</b></td>
                <td className="td">{t.mode}</td>
                <td className="td">{t.libelle}</td>
                {can && (
                  <td className="td"><div className="flex justify-end gap-1">
                    <button className="icon-btn" title="Modifier" onClick={() => { setF({ id: t.id, date: t.date, type: t.type, montant: t.montant, mode: t.mode, libelle: t.libelle }); scrollTo({ top: 0, behavior: 'smooth' }); }}><Pencil className="size-4" /></button>
                    {me.role === 'president' && <button className="icon-btn hover:!text-red-600" title="Supprimer" onClick={() => remove(t)}><Trash2 className="size-4" /></button>}
                  </div></td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {!T.length && <Empty icon={Coins}>Aucune transaction pour ce partenaire.</Empty>}
      </div>
    </div>
  );
}

import { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Globe, EyeOff, Paperclip, Pencil, Plus, Search, Trash2 } from 'lucide-react';
import { Banknote, Coins, Handshake, Wallet } from 'lucide-react';
import { DEF, dfr, fmt, todayStr } from '../lib/config';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import DocsModal from '../components/DocsModal';
import { Badge, Chips, Empty, Field, FieldInput, Modal, PageHero, Progress, StatCard, cx, useToast } from '../components/ui';

export const psum = (T, type) => T.filter((t) => t.type === type).reduce((s, t) => s + (+t.montant || 0), 0);
export const plural = (n, w) => `${n} ${w}${n > 1 ? 's' : ''}`;

const blank = (fields, tab) => Object.fromEntries(fields.map(([k, , ty]) => [k, Array.isArray(ty) ? ty[0] : ty === 'd' && tab === 'finances' ? todayStr() : '']));

export default function Sheet({ tab, me, go, initialQ = '', openAdd = false }) {
  const { D, FC, add, set, del } = useData();
  const toast = useToast();
  const [title, fields] = DEF[tab];
  const role = me.role, can = role !== 'lecteur', isPres = role === 'president';
  const isPartner = tab === 'partenaires';
  const [q, setQ] = useState(initialQ);
  const [sf, setSf] = useState('');
  const [form, setForm] = useState(openAdd && can ? { id: null, v: blank(fields, tab) } : null);
  const [docs, setDocs] = useState(null);
  const [busy, setBusy] = useState(false);
  const FK = tab === 'finances' ? 'type' : 'statut';
  const fo = fields.find((f) => f[0] === FK)?.[2];
  const first = fields[0][0];
  const P = PAGES[tab];

  const A = useMemo(() => D[tab].filter((x) => JSON.stringify(x).toLowerCase().includes(q.toLowerCase())), [D, tab, q]);
  const L = A.filter((x) => !sf || x[FK] === sf);
  const tx = (id) => D.transactions.filter((t) => t.partenaire === id);

  const openForm = (row) => setForm(row ? { id: row.id, v: Object.fromEntries(fields.map(([k]) => [k, row[k] ?? ''])) } : { id: null, v: blank(fields, tab) });
  const submit = async (e) => {
    e.preventDefault();
    const o = {};
    fields.forEach(([k, , ty]) => {
      if (k === 'publie' && !isPres) return;
      o[k] = ty === 'n' ? +form.v[k] || 0 : form.v[k] ?? '';
    });
    if (!o[first]) return toast('Le premier champ est obligatoire.', 'err');
    setBusy(true);
    try {
      const before = form.id ? D[tab].find((x) => x.id === form.id) : null;
      const saved = form.id ? await set(tab, form.id, o) : await add(tab, o);
      if (tab === 'projets' && before?.publie === 'Oui' && saved.publie !== 'Oui') toast('Projet modifié : il est retiré du site public jusqu’à validation du président.');
      else toast(form.id ? 'Modifications enregistrées.' : 'Ajouté avec succès.');
      setForm(null);
    } catch (x) { toast('Enregistrement refusé : ' + x.message, 'err'); }
    setBusy(false);
  };
  const remove = async (row) => {
    if (!confirm(isPartner ? 'Supprimer ce partenaire et toutes ses transactions ?' : 'Supprimer cette ligne ?')) return;
    try { await del(tab, row.id); toast('Supprimé.'); } catch (x) { toast('Suppression refusée : ' + x.message, 'err'); }
  };
  const togglePublish = async (r) => {
    try { await set('projets', r.id, { ...r, publie: r.publie === 'Oui' ? 'Non' : 'Oui' }); toast(r.publie === 'Oui' ? 'Projet retiré du site public.' : 'Projet publié sur le site public.'); }
    catch (x) { toast(x.message, 'err'); }
  };

  const cell = (x, [k, , ty]) => {
    const v = x[k];
    if (k === 'description') return <span className="line-clamp-1 max-w-56 text-slate-500">{(v || '').slice(0, 60)}</span>;
    if (k === 'image') return v ? '🖼' : '';
    if (k === 'publie') return v === 'Oui' ? <Badge value="Publié" t="green" /> : <span className="text-slate-400">—</span>;
    if (k === 'avancement') return <div className="w-36"><Progress value={+v || 0} /></div>;
    if (Array.isArray(ty)) return <Badge value={v} />;
    if (tab === 'finances' && k === 'montant') return <b className={x.type === 'Recette' ? 'text-emerald-600' : 'text-red-600'}>{x.type === 'Recette' ? '+' : '−'}{fmt(v)}</b>;
    if (ty === 'n') return fmt(v);
    if (ty === 'd') return dfr(v);
    if (isPartner && k === 'nom') return <button className="cursor-pointer font-semibold text-brand-500 hover:underline" onClick={() => go('partenaires', { pid: x.id })}>{v}</button>;
    return <span className={k === first ? 'font-semibold text-slate-900 dark:text-white' : ''}>{v}</span>;
  };

  const T = D.transactions, rec = psum(T, 'Apport reçu'), ver = psum(T, 'Paiement versé');
  return (
    <div>
      <PageHero icon={P.icon} title={title} subtitle={P.sub}>
        {can && <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => openForm(null)}><Plus className="size-4" />Ajouter</button>}
      </PageHero>

      {isPartner && (
        <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard icon={Handshake} color="blue" label="Partenaires" value={D.partenaires.length} sub={`${D.partenaires.filter((x) => x.statut === 'Actif').length} actifs`} />
          <StatCard delay={0.05} icon={Coins} color="green" label="Total reçu (FCFA)" value={fmt(rec)} sub={plural(T.filter((t) => t.type === 'Apport reçu').length, 'apport')} />
          <StatCard delay={0.1} icon={Banknote} color="red" label="Total versé (FCFA)" value={fmt(ver)} sub={plural(T.filter((t) => t.type === 'Paiement versé').length, 'paiement')} />
          <StatCard delay={0.15} icon={Wallet} color="purple" label="Solde (FCFA)" value={fmt(rec - ver)} sub="reçu − versé" />
        </div>
      )}

      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center">
        {Array.isArray(fo) && <div className="min-w-0 flex-1"><Chips value={sf} onChange={setSf} items={[['', 'Tout', A.length], ...fo.map((v) => [v, v, A.filter((x) => x[FK] === v).length])]} /></div>}
        <div className="relative lg:w-72">
          <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" />
          <input className="input rounded-full pl-10" placeholder="Rechercher…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </div>

      <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="card scroll-thin overflow-x-auto">
        <table className="w-full min-w-max">
          <thead><tr>
            {fields.map((f) => <th key={f[0]} className="th">{f[1]}</th>)}
            {isPartner && <><th className="th">Reçu (FCFA)</th><th className="th">Transactions</th></>}
            <th className="th">Docs</th>{can && <th className="th sticky-act" />}
          </tr></thead>
          <tbody>
            {L.map((x) => (
              <tr key={x.id} className="tr">
                {fields.map((f) => <td key={f[0]} className="td">{cell(x, f)}</td>)}
                {isPartner && <><td className="td">{fmt(psum(tx(x.id), 'Apport reçu'))}</td><td className="td">{tx(x.id).length}</td></>}
                <td className="td"><button className="btn btn-ghost btn-sm" onClick={() => setDocs(x)}><Paperclip className="size-3.5" />{FC[tab + ':' + x.id] || 0}</button></td>
                {can && (
                  <td className="td sticky-act"><div className="flex items-center justify-end gap-1">
                    <button className="icon-btn" onClick={() => openForm(x)} title="Modifier"><Pencil className="size-4" /></button>
                    {tab === 'projets' && isPres && <button className="icon-btn" onClick={() => togglePublish(x)} title={x.publie === 'Oui' ? 'Retirer du site' : 'Publier sur le site'}>{x.publie === 'Oui' ? <EyeOff className="size-4" /> : <Globe className="size-4" />}</button>}
                    {isPres && <button className="icon-btn hover:!text-red-600" onClick={() => remove(x)} title="Supprimer"><Trash2 className="size-4" /></button>}
                  </div></td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {!L.length && <Empty icon={P.icon}>Aucune donnée{q || sf ? ' pour cette recherche' : ''}.</Empty>}
      </motion.div>
      {!can && <p className="mt-3 text-sm text-slate-400">Mode consultation : vous ne pouvez pas modifier les données.</p>}

      <Modal open={!!form} onClose={() => setForm(null)} title={form?.id ? `Modifier — ${title}` : `Ajouter — ${title}`} icon={P.icon} wide>
        {form && (
          <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
            {fields.filter(([k]) => k !== 'publie' || isPres).map(([k, l, ty]) => (
              <Field key={k} label={l + (k === first ? ' *' : '')} full={ty === 'x'}>
                <FieldInput ty={ty} value={form.v[k]} onChange={(val) => setForm((f) => ({ ...f, v: { ...f.v, [k]: val } }))} autoFocus={k === first} />
              </Field>
            ))}
            <div className="flex justify-end gap-2 pt-2 sm:col-span-2">
              <button type="button" className="btn btn-ghost" onClick={() => setForm(null)}>Annuler</button>
              <button className="btn btn-primary" disabled={busy}>{form.id ? 'Mettre à jour' : 'Enregistrer'}</button>
            </div>
          </form>
        )}
      </Modal>
      {docs && <DocsModal module={tab} refId={docs.id} title={docs[first] || 'Documents'} me={me} onClose={() => setDocs(null)} />}
    </div>
  );
}

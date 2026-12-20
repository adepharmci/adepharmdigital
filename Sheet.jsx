import { useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { FileSpreadsheet, Globe, EyeOff, Handshake as HandshakeIcon, Lock, ShieldCheck, Paperclip, Pencil, Plus, Receipt, RefreshCw, Search, Trash2, UserPlus } from 'lucide-react';
import { Banknote, Coins, Handshake, Wallet } from 'lucide-react';
import { api } from '../lib/api';
import { DEF, dfr, fmt, todayStr } from '../lib/config';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import DocsModal from '../components/DocsModal';
import ValidationForm from '../components/ValidationForm';
import MemberImport from '../components/MemberImport';
import { Badge, Chips, Empty, Field, FieldInput, Modal, PageHero, Progress, StatCard, cx, useToast } from '../components/ui';

export const psum = (T, type) => T.filter((t) => t.type === type).reduce((s, t) => s + (+t.montant || 0), 0);
export const plural = (n, w) => `${n} ${w}${n > 1 ? 's' : ''}`;

const blank = (fields, tab) => Object.fromEntries(fields.map(([k, , ty]) => [k, Array.isArray(ty) ? ty[0] : ty === 'd' && tab === 'finances' ? todayStr() : '']));

export default function Sheet({ tab, me, go, initialQ = '', openAdd = false }) {
  const { D, FC, add, set, del, reload } = useData();
  const toast = useToast();
  const [title, fields] = DEF[tab];
  const role = me.role, isPres = role === 'president';
  const isFin = tab === 'finances';
  const seesMoney = ['president', 'tresorier'].includes(role); // budget et dépenses : réservés à la trésorerie et au président
  const showBud = tab === 'projets' && seesMoney;
  const [bud, setBud] = useState(null);     // suivi budgétaire calculé par le serveur
  const [ledger, setLedger] = useState(null); // projet dont on détaille les écritures
  const projName = (id) => (id ? D.projets.find((p) => p.id === id)?.nom || '(projet supprimé)' : '');
  const tyOf = (ty) => (ty === 'p' ? [['', '— Aucun projet —'], ...D.projets.map((p) => [p.id, p.nom])] : ty);
  // signature du contenu : on ne redemande le budget que si une écriture ou un budget a vraiment changé (pas à chaque rafraîchissement)
  const sig = useMemo(() => (showBud ? JSON.stringify([D.finances.map((f) => [f.id, f.projet, f.montant, f.type]), D.projets.map((p) => [p.id, p.budget])]) : ''), [showBud, D.finances, D.projets]);
  useEffect(() => {
    if (!showBud) return undefined;
    let live = true;
    api('GET', '/api/projets/budget').then((r) => { if (live) setBud(r); }).catch(() => { if (live) setBud(null); });
    return () => { live = false; };
  }, [showBud, sig]);
  const budOf = (id) => bud?.items.find((i) => i.id === id);
  // Trésorerie : le trésorier la tient, le président la supervise (consultation + validation, sans modification directe)
  const can = isFin ? !!me.finance_write : role !== 'lecteur';
  const canDel = isFin ? !!me.finance_write : isPres;
  const [vform, setVform] = useState(null);
  const [imp, setImp] = useState(false);
  const isMem = tab === 'membres';
  // Adhésions et cotisations : réservées à la trésorerie ; le reste de la fiche reste modifiable
  const visibleField = (k) => !(k === 'publie' && !isPres)
    && !(isMem && ['attendu', 'paye', 'exercice', 'date_adhesion'].includes(k) && !me.finance_write)
    && !(isMem && k === 'statut' && !(me.finance_write || isPres));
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
  const cols = fields.filter(([k]) => !(tab === 'activites' && ['heure', 'audience', 'lien', 'description'].includes(k))); // colonnes du tableau (le formulaire garde tous les champs)
  const publiable = tab === 'projets' || tab === 'activites';

  const A = useMemo(() => D[tab].filter((x) => `${JSON.stringify(x)} ${tab === 'finances' ? projName(x.projet) : ''}`.toLowerCase().includes(q.toLowerCase())), [D, tab, q]); // eslint-disable-line react-hooks/exhaustive-deps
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
      if (publiable && before?.publie === 'Oui' && saved.publie !== 'Oui') toast(`${tab === 'projets' ? 'Projet modifié' : 'Activité modifiée'} : ${tab === 'projets' ? 'il est retiré' : 'elle est retirée'} du site public jusqu’à validation du président.`);
      else toast(form.id ? 'Modifications enregistrées.' : 'Ajouté avec succès.');
      setForm(null);
    } catch (x) {
      if (x.data?.needs_validation) {  // au-delà du seuil / opération validée : on bascule vers une demande au président
        toast(x.message, 'err');
        setVform({ kind: x.data.needs_validation, target: x.data.target || '', data: { ...o } });
        setForm(null);
      } else toast('Enregistrement refusé : ' + x.message, 'err');
    }
    setBusy(false);
  };
  const remove = async (row) => {
    if (isFin && row._contrib) { ctbLock(row); return; }
    if (isFin && row._recu) { recuLock(row); return; }
    if (isFin && row._val) { setVform({ kind: 'annulation', target: row.id }); return; }
    if (!confirm(isPartner ? 'Supprimer ce partenaire et toutes ses transactions ?' : 'Supprimer cette ligne ?')) return;
    try { await del(tab, row.id); toast('Supprimé.'); }
    catch (x) {
      if (x.data?.needs_validation) setVform({ kind: x.data.needs_validation, target: x.data.target || row.id });
      else toast('Suppression refusée : ' + x.message, 'err');
    }
  };
  const ctbLock = (row) => { toast(`Cette recette est la contribution ${row._ctb} d’un partenaire : annulez-la ou corrigez-la depuis « Partenaires ».`, 'err'); go('partenaires', { pid: row._partner }); };
  const recuLock = (row) => { toast(`Cette recette provient du reçu ${row._recu} : gérez-la depuis « Reçus de paiement ».`, 'err'); go('rec'); };
  const editRow = (row) => {
    if (isFin && row._contrib) { ctbLock(row); return; }
    if (isFin && row._recu) { recuLock(row); return; } if (isFin && row._val) setVform({ kind: 'modification', target: row.id }); else openForm(row); };
  const togglePublish = async (r) => {
    const what = tab === 'projets' ? 'Projet' : 'Activité';
    try { await set(tab, r.id, { ...r, publie: r.publie === 'Oui' ? 'Non' : 'Oui' }); toast(r.publie === 'Oui' ? `${what} retiré${tab === 'projets' ? '' : 'e'} du site public.` : `${what} publié${tab === 'projets' ? '' : 'e'} sur le site public.`); }
    catch (x) { toast(x.message, 'err'); }
  };

  const cell = (x, [k, , ty]) => {
    const v = x[k];
    if (k === 'description') return <span className="line-clamp-1 max-w-56 text-slate-500">{(v || '').slice(0, 60)}</span>;
    if (k === 'image') return v ? '🖼' : '';
    if (k === 'projet') return v ? <span className="font-medium text-brand-600 dark:text-brand-300">{projName(v)}</span> : <span className="text-slate-400">—</span>;
    if (k === 'publie') return v === 'Oui' ? <Badge value="Publié" t="green" /> : <span className="text-slate-400">—</span>;
    if (k === 'avancement') return <div className="w-36"><Progress value={+v || 0} /></div>;
    if (Array.isArray(ty)) return <Badge value={v} />;
    if (tab === 'finances' && k === 'montant') return <span className="inline-flex items-center gap-1.5"><b className={x.type === 'Recette' ? 'text-emerald-600' : 'text-red-600'}>{x.type === 'Recette' ? '+' : '−'}{fmt(v)}</b>{x._val && <span title="Validée par le président"><Lock className="size-3.5 text-brand-500" /></span>}{x._recu && <span title={`Reçu ${x._recu}`}><Receipt className="size-3.5 text-emerald-600" /></span>}{x._contrib && <span title={`Contribution ${x._ctb}`}><HandshakeIcon className="size-3.5 text-violet-600" /></span>}</span>;
    if (ty === 'n') return fmt(v);
    if (ty === 'd') return dfr(v);
    if (isPartner && k === 'nom') return <button className="cursor-pointer font-semibold text-brand-500 hover:underline" onClick={() => go('partenaires', { pid: x.id })}>{v}</button>;
    return <span className={k === first ? 'font-semibold text-slate-900 dark:text-white' : ''}>{v}</span>;
  };

  const T = D.transactions, rec = psum(T, 'Apport reçu'), ver = psum(T, 'Paiement versé');
  return (
    <div>
      <PageHero icon={P.icon} title={title} subtitle={P.sub}>
        {isFin && role === 'tresorier' && <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={() => setVform({})}><ShieldCheck className="size-4" />Demande de validation</button>}
        {isMem && me.finance_write && <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => go('rec', { kind: 'adhesion' })}><UserPlus className="size-4" />Nouvelle adhésion</button>}
        {isMem && me.finance_write && <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={() => openForm(null)}><Plus className="size-4" />Ancien membre</button>}
        {isMem && me.finance_write && <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={() => setImp(true)}><FileSpreadsheet className="size-4" />Importer Excel</button>}
        {!isMem && can && <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => openForm(null)}><Plus className="size-4" />Ajouter</button>}
      </PageHero>
      {isMem && !me.finance_write && (
        <p className="mb-4 flex items-center gap-2 rounded-2xl bg-brand-50 p-3 text-sm text-brand-700 dark:bg-brand-500/10 dark:text-brand-300"><ShieldCheck className="size-4 shrink-0" />Les nouvelles adhésions et les cotisations annuelles sont enregistrées par la trésorerie, qui émet le reçu de paiement.</p>
      )}
      {isFin && !me.finance_write && (
        <p className="mb-4 flex items-center gap-2 rounded-2xl bg-brand-50 p-3 text-sm text-brand-700 dark:bg-brand-500/10 dark:text-brand-300"><ShieldCheck className="size-4 shrink-0" />Supervision : vous consultez la trésorerie. Les opérations sont saisies par le trésorier ; vous validez ses demandes dans « Notifications & validations ».</p>
      )}
      {isFin && me.finance_write && role === 'tresorier' && (
        <p className="mb-4 flex items-center gap-2 rounded-2xl bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-300"><Lock className="size-4 shrink-0" />Les dépenses au-delà du seuil de validation, et toute modification d’une opération validée, passent par une demande au président.</p>
      )}

      {showBud && bud && (
        <div className="mb-6 grid gap-4 sm:grid-cols-3">
          <StatCard icon={Banknote} color="blue" label="Budget des projets" value={<>{fmt(bud.totaux.budget)}<small className="text-sm font-bold text-slate-500"> FCFA</small></>} sub={plural(bud.items.length, 'projet')} />
          <StatCard delay={0.05} icon={Coins} color="green" label="Dépensé sur projets" value={<>{fmt(bud.totaux.depense)}<small className="text-sm font-bold text-slate-500"> FCFA</small></>} sub={bud.totaux.budget > 0 ? `${Math.round((100 * bud.totaux.depense) / bud.totaux.budget)} % du budget` : ''} />
          <StatCard delay={0.1} icon={Wallet} color="orange" label="Dépenses hors projet" value={<>{fmt(bud.sans_projet.depense)}<small className="text-sm font-bold text-slate-500"> FCFA</small></>} sub={`${plural(bud.sans_projet.nb, 'dépense')} non rattachée${bud.sans_projet.nb > 1 ? 's' : ''}`} />
        </div>
      )}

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
            {cols.map((f) => <th key={f[0]} className="th">{f[1]}</th>)}
            {isPartner && <><th className="th">Reçu (FCFA)</th><th className="th">Transactions</th></>}
            {showBud && <th className="th">Dépensé / budget</th>}
            <th className="th">Docs</th>{can && <th className="th sticky-act" />}
          </tr></thead>
          <tbody>
            {L.map((x) => (
              <tr key={x.id} className="tr">
                {cols.map((f) => <td key={f[0]} className="td">{cell(x, f)}</td>)}
                {isPartner && <><td className="td">{fmt(psum(tx(x.id), 'Apport reçu'))}</td><td className="td">{tx(x.id).length}</td></>}
                {showBud && <td className="td">{(() => { const b = budOf(x.id); if (!b) return <span className="text-slate-400">—</span>; return (
                  <button className="block min-w-44 cursor-pointer text-left" onClick={() => setLedger(x)} title="Voir les écritures de ce projet">
                    {b.budget > 0 && <Progress value={Math.min(b.pct, 100)} color={b.depasse ? '#e5484d' : b.pct >= 80 ? '#f59e0b' : '#10b981'} />}
                    <span className={cx('mt-1 block text-xs', b.depasse ? 'font-bold text-red-600' : 'text-slate-500')}>{fmt(b.depense)}{b.budget > 0 ? ` / ${fmt(b.budget)} FCFA` : ' FCFA · pas de budget'}{b.depasse ? ` · dépassé de ${fmt(-b.reste)}` : ''}</span>
                  </button>); })()}</td>}
                <td className="td"><button className="btn btn-ghost btn-sm" onClick={() => setDocs(x)}><Paperclip className="size-3.5" />{FC[tab + ':' + x.id] || 0}</button></td>
                {can && (
                  <td className="td sticky-act"><div className="flex items-center justify-end gap-1">
                    {isMem && me.finance_write && <button className="icon-btn text-brand-500" onClick={() => go('rec', { kind: 'cotisation', memberId: x.id })} title="Renouveler la cotisation (reçu)"><RefreshCw className="size-4" /></button>}
                    <button className="icon-btn" onClick={() => editRow(x)} title={isFin && x._val ? 'Demander une modification' : 'Modifier'}><Pencil className="size-4" /></button>
                    {publiable && isPres && <button className="icon-btn" onClick={() => togglePublish(x)} title={x.publie === 'Oui' ? 'Retirer du site' : 'Publier sur le site'}>{x.publie === 'Oui' ? <EyeOff className="size-4" /> : <Globe className="size-4" />}</button>}
                    {canDel && <button className="icon-btn hover:!text-red-600" onClick={() => remove(x)} title={isFin && x._val ? 'Demander l’annulation' : 'Supprimer'}><Trash2 className="size-4" /></button>}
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
            {fields.filter(([k]) => visibleField(k)).map(([k, l, ty]) => (
              <Field key={k} label={l + (k === first ? ' *' : '')} full={ty === 'x'}>
                <FieldInput ty={tyOf(ty)} value={form.v[k]} onChange={(val) => setForm((f) => ({ ...f, v: { ...f.v, [k]: val } }))} autoFocus={k === first} />
              </Field>
            ))}
            <div className="flex justify-end gap-2 pt-2 sm:col-span-2">
              <button type="button" className="btn btn-ghost" onClick={() => setForm(null)}>Annuler</button>
              <button className="btn btn-primary" disabled={busy}>{form.id ? 'Mettre à jour' : 'Enregistrer'}</button>
            </div>
          </form>
        )}
      </Modal>
      <Modal open={!!ledger} onClose={() => setLedger(null)} title={`Écritures — ${ledger?.nom || ''}`} icon={Coins} wide>
        {ledger && (() => {
          const rows = D.finances.filter((f) => f.projet === ledger.id).sort((a, b) => ((b.date || '') < (a.date || '') ? -1 : 1));
          const b = budOf(ledger.id) || {};
          return (
            <div className="space-y-4">
              <div className="grid gap-3 text-sm sm:grid-cols-3">
                <div><p className="text-xs text-slate-500">Budget prévu</p><b>{fmt(b.budget || 0)} FCFA</b></div>
                <div><p className="text-xs text-slate-500">Dépensé</p><b>{fmt(b.depense || 0)} FCFA</b></div>
                <div><p className="text-xs text-slate-500">{(b.reste || 0) < 0 ? 'Dépassement' : 'Reste'}</p><b className={(b.reste || 0) < 0 ? 'text-red-600' : ''}>{fmt(Math.abs(b.reste || 0))} FCFA</b></div>
              </div>
              {rows.length === 0 ? <Empty icon={Coins}>Aucune écriture rattachée à ce projet.</Empty> : (
                <div className="scroll-thin overflow-x-auto">
                  <table className="w-full min-w-max">
                    <thead><tr><th className="th">Date</th><th className="th">Libellé</th><th className="th">Référence</th><th className="th">Paiement</th><th className="th">Montant (FCFA)</th></tr></thead>
                    <tbody>{rows.map((f) => (
                      <tr key={f.id} className="tr"><td className="td">{dfr(f.date)}</td><td className="td">{f.libelle || f.categorie}</td><td className="td">{f.reference || '—'}</td><td className="td">{f.mode}</td>
                        <td className="td"><b className={f.type === 'Recette' ? 'text-emerald-600' : 'text-red-600'}>{f.type === 'Recette' ? '+' : '−'}{fmt(f.montant)}</b></td></tr>
                    ))}</tbody>
                  </table>
                </div>
              )}
              <p className="text-xs text-slate-500">Seules les opérations enregistrées par la trésorerie sont comptées. Une dépense en attente de validation du président n’y figure pas encore.</p>
            </div>
          );
        })()}
      </Modal>
      {imp && <MemberImport onClose={() => setImp(false)} onDone={() => { setImp(false); reload().catch(() => {}); }} />}
      {vform && <ValidationForm preset={vform} onClose={() => setVform(null)} onDone={() => go('val')} />}
      {docs && <DocsModal module={tab} refId={docs.id} title={docs[first] || 'Documents'} me={me} onClose={() => setDocs(null)} />}
    </div>
  );
}

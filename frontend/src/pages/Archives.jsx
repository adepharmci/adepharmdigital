import { useEffect, useMemo, useState } from 'react';
import { Archive, Search, Upload } from 'lucide-react';
import { api, upload } from '../lib/api';
import { ACCEPT, DEF } from '../lib/config';
import { useData } from '../lib/data';
import { FileRow } from '../components/DocsModal';
import { PAGES } from '../components/icons';
import { Chips, Empty, PageHero, useToast } from '../components/ui';

const lab = (m) => (m === 'general' ? 'Général' : m === 'validations' ? 'Justificatifs' : (DEF[m] || [m === 'ressources' ? 'Ressources' : m])[0]);

export default function Archives({ me }) {
  const { D, mandat, setMandat, reload } = useData();
  const toast = useToast();
  const [L, setL] = useState(null);
  const [f, setF] = useState({ m: '', d: '', q: '' });
  const [mdi, setMdi] = useState(mandat);
  const [gf, setGf] = useState({ file: null, note: '' });
  const isPres = me.role === 'president', canUp = me.role !== 'lecteur';

  const load = async () => { try { setL(await api('GET', '/api/files')); } catch (e) { toast(e.message, 'err'); setL([]); } };
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);
  useEffect(() => setMdi(mandat), [mandat]);

  const rl = (x) => {
    const r = x.ref_id && (D[x.module] || []).find((y) => y.id === x.ref_id);
    const key = DEF[x.module] ? DEF[x.module][1][0][0] : 'titre';
    return lab(x.module) + (r ? ' › ' + (r[key] || '') : '');
  };
  const list = L || [];
  const mods = useMemo(() => [...new Set(list.map((x) => x.module))], [list]);
  const mds = useMemo(() => [...new Set(list.map((x) => x.mandat))], [list]);
  const Q = f.q.toLowerCase();
  const F = list.filter((x) => (!f.m || x.module === f.m) && (!f.d || x.mandat === f.d) && (rl(x) + x.name + (x.note || '') + x.uploaded_by).toLowerCase().includes(Q));

  const remove = async (x) => {
    if (!confirm('Retirer ce document de la liste ? Il reste conservé dans la base.')) return;
    try { await api('DELETE', '/api/files/' + x.id); await load(); reload().catch(() => {}); } catch (e) { toast(e.message, 'err'); }
  };
  const sendGeneral = async (e) => {
    e.preventDefault();
    if (!gf.file) return toast('Choisissez un fichier.', 'err');
    try { await upload(gf.file, 'general', '', gf.note); setGf({ file: null, note: '' }); e.target.reset(); await load(); reload().catch(() => {}); toast('Document ajouté.'); }
    catch (x) { toast(x.message, 'err'); }
  };
  const saveMandat = async () => {
    try { const r = await api('PUT', '/api/mandat', { mandat: mdi }); setMandat(r.mandat); toast('Mandat mis à jour.'); } catch (x) { toast(x.message, 'err'); }
  };

  return (
    <div className="space-y-5">
      <PageHero icon={Archive} title="Archives & documents" subtitle={PAGES.arc.sub} />

      <div className="card flex flex-wrap items-center gap-3 p-5">
        <div className="min-w-0 flex-1">
          <p className="text-sm"><b className="text-slate-900 dark:text-white">Mandat en cours :</b> <span className="font-semibold text-brand-500">{mandat}</span></p>
          <p className="mt-1 text-xs text-slate-500">Chaque document porte le mandat du bureau qui l’a déposé. Rien n’est supprimé : les bureaux suivants retrouveront tout ici.</p>
        </div>
        {isPres && (
          <div className="flex items-center gap-2">
            <input className="input w-52" value={mdi} onChange={(e) => setMdi(e.target.value)} />
            <button className="btn btn-primary" onClick={saveMandat}>Changer</button>
          </div>
        )}
      </div>

      {canUp && (
        <form onSubmit={sendGeneral} className="card grid gap-3 p-5 md:grid-cols-[1fr_1fr_auto] md:items-end">
          <div><label className="label">Document général (statuts, règlement…)</label><input type="file" accept={ACCEPT} className="input" onChange={(e) => setGf((x) => ({ ...x, file: e.target.files[0] || null }))} /></div>
          <div><label className="label">Note</label><input className="input" value={gf.note} onChange={(e) => setGf((x) => ({ ...x, note: e.target.value }))} /></div>
          <button className="btn btn-primary"><Upload className="size-4" />Téléverser</button>
        </form>
      )}

      <Chips value={f.m} onChange={(m) => setF((x) => ({ ...x, m }))} items={[['', 'Tout', list.length], ...mods.map((m) => [m, lab(m)])]} />
      {mds.length > 1 && <Chips value={f.d} onChange={(d) => setF((x) => ({ ...x, d }))} items={[['', 'Tous les mandats'], ...mds.map((d) => [d, d])]} />}
      <div className="relative"><Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input className="input rounded-full pl-10" placeholder="Rechercher un document…" value={f.q} onChange={(e) => setF((x) => ({ ...x, q: e.target.value }))} /></div>

      <div className="card space-y-2 p-4">
        {L === null && <p className="py-6 text-center text-sm text-slate-400">Chargement…</p>}
        {F.map((x) => <FileRow key={x.id} f={x} refLabel={rl(x)} canDelete={isPres} onRemove={remove} />)}
        {L !== null && !F.length && <Empty icon={Archive}>Aucun document.</Empty>}
      </div>
    </div>
  );
}

import { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Library as LibIcon, Paperclip, Pencil, Plus, Search, Trash2 } from 'lucide-react';
import { api, upload } from '../lib/api';
import { ACCEPT, NIVEAUX, RTYPES, sz } from '../lib/config';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import DocsModal, { fileIcon } from '../components/DocsModal';
import { Chips, Empty, Field, Modal, PageHero, cx, useToast } from '../components/ui';
import { useEffect } from 'react';

const KEYS = ['titre', 'type', 'matiere', 'niveau', 'annee', 'auteur', 'description'];

function academicYear() {
  const d = new Date(), y = d.getFullYear();
  return d.getMonth() >= 8 ? `${y}-${y + 1}` : `${y - 1}-${y}`;
}
const blank = () => ({ titre: '', type: RTYPES[0], matiere: '', niveau: NIVEAUX[0], annee: academicYear(), auteur: '', description: '' });

export default function Library({ me, openAdd = false }) {
  const { D, add, set, del, reload } = useData();
  const toast = useToast();
  const up = me.role !== 'lecteur', isPres = me.role === 'president';
  const [files, setFiles] = useState([]);
  const [f, setF] = useState({ t: '', m: '', n: '', q: '' });
  const [form, setForm] = useState(openAdd && up ? { id: null, v: blank(), file: null } : null);
  const [docs, setDocs] = useState(null);
  const [busy, setBusy] = useState(false);

  const loadFiles = async () => { try { setFiles(await api('GET', '/api/files?module=ressources')); } catch (e) { toast(e.message, 'err'); } };
  useEffect(() => { loadFiles(); /* eslint-disable-next-line */ }, []);

  const by = useMemo(() => { const m = {}; files.forEach((x) => (m[x.ref_id] = m[x.ref_id] || []).push(x)); return m; }, [files]);
  const R = useMemo(() => [...D.ressources].reverse(), [D.ressources]);
  const mats = useMemo(() => [...new Set(R.map((r) => r.matiere).filter(Boolean))].sort(), [R]);
  const Q = f.q.toLowerCase();
  const A = R.filter((r) => (!f.m || r.matiere === f.m) && (!f.n || r.niveau === f.n) && (JSON.stringify(r) + (by[r.id] || []).map((x) => x.name).join(' ')).toLowerCase().includes(Q));
  const L = A.filter((r) => !f.t || r.type === f.t);

  const submit = async (e) => {
    e.preventDefault();
    const o = {};
    KEYS.forEach((k) => { o[k] = String(form.v[k] ?? '').trim(); });
    if (!o.titre) return toast('Le titre est obligatoire.', 'err');
    setBusy(true);
    try {
      let id = form.id;
      if (id) await set('ressources', id, o); else id = (await add('ressources', o)).id;
      if (form.file) { try { await upload(form.file, 'ressources', id, ''); } catch (x) { toast('Ressource enregistrée, mais le fichier a échoué : ' + x.message, 'err'); } }
      await loadFiles(); await reload();
      toast(form.id ? 'Ressource mise à jour.' : 'Ressource ajoutée.');
      setForm(null);
    } catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  const remove = async (r) => {
    if (!confirm('Supprimer cette ressource ? Ses fichiers restent conservés dans les archives.')) return;
    try { await del('ressources', r.id); } catch (x) { toast(x.message, 'err'); }
  };
  const P = PAGES.ressources;
  const set_ = (k) => (e) => setForm((x) => ({ ...x, v: { ...x.v, [k]: e.target.value } }));

  return (
    <div>
      <PageHero icon={LibIcon} title="Bibliothèque pédagogique" subtitle={P.sub}>
        {up && <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => setForm({ id: null, v: blank(), file: null })}><Plus className="size-4" />Ajouter une ressource</button>}
      </PageHero>

      <div className="mb-4"><Chips value={f.t} onChange={(t) => setF((x) => ({ ...x, t }))} items={[['', 'Tout', A.length], ...RTYPES.map((t) => [t, t, A.filter((r) => r.type === t).length])]} /></div>
      <div className="mb-6 grid gap-3 md:grid-cols-[1fr_220px_180px]">
        <div className="relative"><Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input className="input rounded-full pl-10" placeholder="Rechercher un cours, une annale, une matière…" value={f.q} onChange={(e) => setF((x) => ({ ...x, q: e.target.value }))} /></div>
        <select className="input rounded-full" value={f.m} onChange={(e) => setF((x) => ({ ...x, m: e.target.value }))}><option value="">Toutes les matières</option>{mats.map((m) => <option key={m}>{m}</option>)}</select>
        <select className="input rounded-full" value={f.n} onChange={(e) => setF((x) => ({ ...x, n: e.target.value }))}><option value="">Tous niveaux</option>{NIVEAUX.map((m) => <option key={m}>{m}</option>)}</select>
      </div>

      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
        {L.map((r, i) => {
          const fs = by[r.id] || [];
          return (
            <motion.article key={r.id} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i, 8) * 0.04 }} whileHover={{ y: -4 }} className="card flex flex-col p-5">
              <div className="mb-3 flex items-center justify-between gap-2">
                <span className={cx('badge', r.type === 'Offre de stage' ? 'bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300' : 'bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-400')}>{r.type}</span>
                <small className="text-slate-400">{r.annee}</small>
              </div>
              <h3 className="text-base font-bold text-slate-900 dark:text-white">{r.titre}</h3>
              <p className="mt-1 text-xs text-slate-500">{[r.matiere, r.niveau, r.auteur].filter(Boolean).join(' · ')}</p>
              {r.description && <p className="mt-2 line-clamp-3 text-sm text-slate-600 dark:text-slate-300">{r.description}</p>}
              <div className="mt-3 flex flex-1 flex-col gap-1.5">
                {fs.map((x) => { const [Icon, cls] = fileIcon(x.name); return (
                  <a key={x.id} href={`/api/files/${x.id}`} title={x.name} className="flex items-center gap-2 rounded-xl border border-slate-100 p-2 text-sm transition hover:border-brand-500 dark:border-night-700">
                    <span className={cx('grid size-8 place-items-center rounded-lg', cls)}><Icon className="size-4" /></span>
                    <span className="min-w-0 flex-1 truncate">{x.name}</span><small className="text-slate-400">{sz(x.size)}</small>
                  </a>); })}
                {!fs.length && <small className="text-slate-400">Aucun fichier</small>}
              </div>
              <div className="mt-4 flex items-center justify-end gap-1 border-t border-slate-100 pt-3 dark:border-night-700">
                {up && <button className="btn btn-ghost btn-sm" onClick={() => setDocs(r)}><Paperclip className="size-3.5" />Fichier</button>}
                {up && <button className="icon-btn" title="Modifier" onClick={() => setForm({ id: r.id, v: Object.fromEntries(KEYS.map((k) => [k, r[k] ?? ''])), file: null })}><Pencil className="size-4" /></button>}
                {isPres && <button className="icon-btn hover:!text-red-600" title="Supprimer" onClick={() => remove(r)}><Trash2 className="size-4" /></button>}
              </div>
            </motion.article>
          );
        })}
      </div>
      {!L.length && <div className="card"><Empty icon={LibIcon}>Aucune ressource pour le moment.</Empty></div>}

      <Modal open={!!form} onClose={() => setForm(null)} title={form?.id ? 'Modifier la ressource' : 'Ajouter une ressource'} icon={LibIcon} wide>
        {form && (
          <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
            <Field label="Titre *"><input className="input" autoFocus value={form.v.titre} onChange={set_('titre')} /></Field>
            <Field label="Type"><select className="input" value={form.v.type} onChange={set_('type')}>{RTYPES.map((o) => <option key={o}>{o}</option>)}</select></Field>
            <Field label="Matière"><input className="input" list="ml" value={form.v.matiere} onChange={set_('matiere')} /><datalist id="ml">{mats.map((m) => <option key={m}>{m}</option>)}</datalist></Field>
            <Field label="Niveau"><select className="input" value={form.v.niveau} onChange={set_('niveau')}>{NIVEAUX.map((o) => <option key={o}>{o}</option>)}</select></Field>
            <Field label="Année académique"><input className="input" value={form.v.annee} onChange={set_('annee')} /></Field>
            <Field label="Auteur / enseignant / organisme"><input className="input" value={form.v.auteur} onChange={set_('auteur')} /></Field>
            <Field label="Description" full><textarea className="input" rows={2} value={form.v.description} onChange={set_('description')} /></Field>
            <Field label="Fichier (PDF, Word, Excel, PowerPoint, image…)" full><input type="file" className="input" accept={ACCEPT} onChange={(e) => setForm((x) => ({ ...x, file: e.target.files[0] || null }))} /></Field>
            <div className="flex justify-end gap-2 pt-2 sm:col-span-2">
              <button type="button" className="btn btn-ghost" onClick={() => setForm(null)}>Annuler</button>
              <button className="btn btn-primary" disabled={busy}>{busy ? 'Envoi…' : form.id ? 'Mettre à jour' : 'Enregistrer'}</button>
            </div>
          </form>
        )}
      </Modal>
      {docs && <DocsModal module="ressources" refId={docs.id} title={docs.titre} me={me} onClose={() => { setDocs(null); loadFiles(); }} />}
    </div>
  );
}

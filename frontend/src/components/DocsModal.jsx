import { useCallback, useEffect, useState } from 'react';
import { Download, Eye, File, FileArchive, FileSpreadsheet, FileText, Image, Paperclip, Presentation, Trash2, Upload } from 'lucide-react';
import { api, upload } from '../lib/api';
import { ACCEPT, sz } from '../lib/config';
import { useData } from '../lib/data';
import { Modal, useToast } from './ui';

export function fileIcon(name) {
  const e = (name.split('.').pop() || '').toLowerCase();
  if (['xls', 'xlsx', 'csv', 'ods'].includes(e)) return [FileSpreadsheet, 'text-emerald-600 bg-emerald-50 dark:bg-emerald-500/15'];
  if (['ppt', 'pptx', 'odp'].includes(e)) return [Presentation, 'text-orange-600 bg-orange-50 dark:bg-orange-500/15'];
  if (['png', 'jpg', 'jpeg', 'webp'].includes(e)) return [Image, 'text-violet-600 bg-violet-50 dark:bg-violet-500/15'];
  if (e === 'zip') return [FileArchive, 'text-amber-600 bg-amber-50 dark:bg-amber-500/15'];
  if (e === 'pdf') return [FileText, 'text-red-600 bg-red-50 dark:bg-red-500/15'];
  if (['doc', 'docx', 'odt', 'txt'].includes(e)) return [FileText, 'text-blue-600 bg-blue-50 dark:bg-blue-500/15'];
  return [File, 'text-slate-500 bg-slate-100 dark:bg-night-700'];
}

// Ligne d'un document (utilisée ici et dans les archives)
export function FileRow({ f, refLabel, canDelete, onRemove }) {
  const [Icon, cls] = fileIcon(f.name);
  const viewable = /\.(pdf|png|jpe?g|webp)$/i.test(f.name);
  return (
    <div className="flex items-center gap-3 rounded-2xl border border-slate-100 p-3 dark:border-night-700">
      <span className={'grid size-11 shrink-0 place-items-center rounded-xl ' + cls}><Icon className="size-5" /></span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold text-slate-900 dark:text-white">{f.name}</p>
        {refLabel && <p className="truncate text-xs font-medium text-brand-500">{refLabel}</p>}
        <p className="truncate text-xs text-slate-500">{sz(f.size)} · {f.uploaded_by} · {(f.uploaded_at || '').replace('T', ' ')} · {f.mandat}</p>
        {f.note && <p className="truncate text-xs text-slate-500">📝 {f.note}</p>}
      </div>
      {viewable && <a className="icon-btn" target="_blank" rel="noreferrer" href={`/api/files/${f.id}?inline=1`} title="Voir"><Eye className="size-4" /></a>}
      <a className="icon-btn" href={`/api/files/${f.id}`} title="Télécharger"><Download className="size-4" /></a>
      {canDelete && <button className="icon-btn hover:!text-red-600" onClick={() => onRemove(f)} title="Retirer"><Trash2 className="size-4" /></button>}
    </div>
  );
}

export default function DocsModal({ module, refId, title, me, onClose, canUpload, canDelete }) {
  const { reload } = useData();
  const toast = useToast();
  const [list, setList] = useState(null);
  const [file, setFile] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try { setList(await api('GET', `/api/files?module=${module}&ref=${encodeURIComponent(refId)}`)); }
    catch (e) { toast(e.message, 'err'); setList([]); }
  }, [module, refId, toast]);
  useEffect(() => { load(); }, [load]);
  const close = () => { reload().catch(() => {}); onClose(); };
  const send = async (e) => {
    e.preventDefault();
    if (!file) return toast('Choisissez un fichier.', 'err');
    setBusy(true);
    try { await upload(file, module, refId, note); setFile(null); setNote(''); e.target.reset(); await load(); toast('Document ajouté.'); }
    catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  const remove = async (f) => {
    if (!confirm('Retirer ce document de la liste ? Il reste conservé dans la base.')) return;
    try { await api('DELETE', '/api/files/' + f.id); await load(); } catch (x) { toast(x.message, 'err'); }
  };
  return (
    <Modal open onClose={close} title={title || 'Documents'} icon={Paperclip} wide>
      <div className="space-y-2">
        {list === null && <p className="py-6 text-center text-sm text-slate-400">Chargement…</p>}
        {list && !list.length && <p className="py-6 text-center text-sm text-slate-400">Aucun document pour le moment.</p>}
        {list && list.map((f) => <FileRow key={f.id} f={f} canDelete={canDelete ?? me.role === 'president'} onRemove={remove} />)}
      </div>
      {(canUpload ?? (me.role !== 'lecteur' && (module !== 'finances' || me.finance_write))) && (
        <form onSubmit={send} className="mt-6 grid gap-3 rounded-2xl bg-slate-50 p-4 sm:grid-cols-2 dark:bg-night-900">
          <input type="file" accept={ACCEPT} className="input sm:col-span-2" onChange={(e) => setFile(e.target.files[0] || null)} />
          <input className="input" placeholder="Note (facultatif)" value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="btn btn-primary" disabled={busy}><Upload className="size-4" />{busy ? 'Envoi…' : 'Téléverser'}</button>
          <p className="text-xs text-slate-400 sm:col-span-2">PDF, Word, Excel, PowerPoint, images, CSV, ZIP · 8 Mo max</p>
        </form>
      )}
    </Modal>
  );
}

import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { ImagePlus, RotateCcw, Save, Settings as Cog } from 'lucide-react';
import { api, uploadLogo } from '../lib/api';
import { useData } from '../lib/data';
import { PAGES } from '../components/icons';
import { Logo, PageHero, useToast } from '../components/ui';

const MAX = 1024 * 1024;

// Paramètres (président) : logo du logiciel
export default function Settings() {
  const { logo, reload } = useData();
  const toast = useToast();
  const input = useRef(null);
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!file) { setPreview(''); return undefined; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const pick = (e) => {
    const f = e.target.files[0];
    if (!f) return;
    if (!/^image\/(png|jpeg|webp)$/.test(f.type)) { toast('Format non pris en charge : utilisez une image PNG, JPG ou WebP.', 'err'); e.target.value = ''; return; }
    if (f.size > MAX) { toast('Logo trop lourd : 1 Mo maximum.', 'err'); e.target.value = ''; return; }
    setFile(f);
  };
  const cancel = () => { setFile(null); if (input.current) input.current.value = ''; };
  const save = async () => {
    setBusy(true);
    try { await uploadLogo(file); await reload(); cancel(); toast('Logo mis à jour.'); }
    catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  const reset = async () => {
    if (!confirm('Rétablir le logo par défaut d’ADEPHARM ?')) return;
    try { await api('DELETE', '/api/logo'); await reload(); cancel(); toast('Logo par défaut rétabli.'); }
    catch (x) { toast(x.message, 'err'); }
  };

  return (
    <div className="space-y-6">
      <PageHero icon={Cog} title="Paramètres" subtitle={PAGES.set.sub} />
      <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="card p-6">
        <h3 className="flex items-center gap-2 font-bold text-slate-900 dark:text-white"><ImagePlus className="size-5 text-brand-500" />Logo du logiciel</h3>
        <p className="mt-1 text-sm text-slate-500">Le logo s’affiche dans le menu, sur la page de connexion et sur la page publique des projets. Image carrée recommandée (256 × 256 px ou plus), fond transparent de préférence. PNG, JPG ou WebP · 1 Mo maximum.</p>

        <div className="mt-6 grid gap-6 md:grid-cols-2">
          <div>
            <p className="label">{file ? 'Nouveau logo (aperçu)' : 'Logo actuel'}</p>
            <div className="grid h-48 place-items-center rounded-2xl bg-slate-50 dark:bg-night-900">
              <span className="grid size-32 place-items-center overflow-hidden rounded-3xl bg-white p-2 shadow-lg ring-1 ring-slate-200">
                {preview ? <img src={preview} alt="Aperçu du nouveau logo" className="size-full object-contain" /> : <Logo v={logo} className="size-full object-contain" />}
              </span>
            </div>
          </div>
          <div>
            <p className="label">Rendu dans le menu</p>
            <div className="grid h-48 place-items-center rounded-2xl bg-gradient-to-b from-navy-950 to-navy-800">
              <div className="text-center text-white">
                <span className="mx-auto grid size-16 place-items-center overflow-hidden rounded-2xl bg-white p-1 shadow-lg ring-4 ring-white/10">
                  {preview ? <img src={preview} alt="" className="size-full object-contain" /> : <Logo v={logo} alt="" className="size-full object-contain" />}
                </span>
                <p className="mt-2 text-xl font-extrabold tracking-wide">ADEPHARM</p>
                <p className="text-[10px] font-semibold tracking-[.22em] text-blue-200">CÔTE D’IVOIRE</p>
              </div>
            </div>
          </div>
        </div>

        <div className="mt-6 flex flex-wrap items-center gap-3">
          <label className="btn btn-ghost cursor-pointer"><ImagePlus className="size-4" />Choisir une image
            <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={pick} />
          </label>
          {file && <>
            <button className="btn btn-primary" onClick={save} disabled={busy}><Save className="size-4" />{busy ? 'Envoi…' : 'Enregistrer le logo'}</button>
            <button className="btn btn-ghost" onClick={cancel}>Annuler</button>
            <span className="text-xs text-slate-500">{file.name}</span>
          </>}
          <button className="btn btn-danger ml-auto" onClick={reset}><RotateCcw className="size-4" />Rétablir le logo par défaut</button>
        </div>
      </motion.div>
    </div>
  );
}

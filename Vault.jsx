import { useCallback, useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Copy, ExternalLink, Eye, Facebook, Globe, Instagram, KeyRound, Linkedin, Lock, Mail, MessageCircle, Music2, Pencil, Plus, ShieldCheck, Trash2, Twitter, Youtube } from 'lucide-react';
import { api } from '../lib/api';
import { ts } from '../lib/config';
import { PAGES } from '../components/icons';
import { Chips, Empty, Field, Modal, PageHero, cx, useToast } from '../components/ui';

const BRAND = {
  YouTube: [Youtube, 'bg-red-600'], TikTok: [Music2, 'bg-slate-900'], WhatsApp: [MessageCircle, 'bg-emerald-500'], Facebook: [Facebook, 'bg-blue-600'],
  Gmail: [Mail, 'bg-rose-500'], Instagram: [Instagram, 'bg-gradient-to-br from-fuchsia-500 to-orange-400'], 'X (Twitter)': [Twitter, 'bg-slate-800'],
  LinkedIn: [Linkedin, 'bg-sky-700'], Autre: [Globe, 'bg-slate-500'],
};
const REVEAL_SECONDS = 30;
const blank = () => ({ platform: 'YouTube', label: '', login: '', secret: '', recovery: '', url: '', notes: '' });

async function copy(text, toast, what) {
  try { await navigator.clipboard.writeText(text); toast(`${what} copié.`); } catch { toast('Copie impossible : sélectionnez le texte manuellement.', 'err'); }
}

// Afficher un mot de passe : on redemande le mot de passe du président ; masquage automatique
function Reveal({ item, onClose }) {
  const toast = useToast();
  const [pw, setPw] = useState('');
  const [data, setData] = useState(null);
  const [left, setLeft] = useState(REVEAL_SECONDS);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const timer = useRef(null);
  useEffect(() => () => clearInterval(timer.current), []);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr('');
    try {
      const o = await api('POST', `/api/vault/${item.id}/reveal`, { password: pw });
      setPw(''); setData(o); setLeft(REVEAL_SECONDS);
      timer.current = setInterval(() => setLeft((s) => { if (s <= 1) { clearInterval(timer.current); setData(null); onClose(); return 0; } return s - 1; }), 1000);
    } catch (x) { setErr(x.message); }
    setBusy(false);
  };
  return (
    <Modal open onClose={onClose} title={`${item.platform} · ${item.label}`} icon={Lock}>
      {!data ? (
        <form onSubmit={submit} className="space-y-4">
          <p className="text-sm text-slate-500">Pour votre sécurité, retapez <b>votre mot de passe de connexion</b> au logiciel. Cette consultation sera enregistrée dans l’audit.</p>
          <Field label="Votre mot de passe"><input type="password" className="input" autoFocus autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
          <p className="min-h-5 text-sm font-medium text-red-600" role="alert">{err}</p>
          <div className="flex justify-end gap-2"><button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button><button className="btn btn-primary" disabled={busy || !pw}><Eye className="size-4" />Afficher</button></div>
        </form>
      ) : (
        <div className="space-y-4">
          <div>
            <p className="label">Mot de passe / code de connexion</p>
            <div className="flex items-center gap-2"><code className="input flex-1 font-mono text-base break-all select-all">{data.secret}</code><button className="btn btn-ghost" onClick={() => copy(data.secret, toast, 'Mot de passe')}><Copy className="size-4" />Copier</button></div>
          </div>
          {data.notes && <div><p className="label">Notes secrètes (codes de secours…)</p><pre className="input font-mono text-sm break-words whitespace-pre-wrap select-all">{data.notes}</pre></div>}
          <div className="h-1.5 overflow-hidden rounded-full bg-slate-100 dark:bg-night-700"><div className="h-full rounded-full bg-amber-500 transition-all duration-1000 ease-linear" style={{ width: `${(left / REVEAL_SECONDS) * 100}%` }} /></div>
          <p className="text-xs text-slate-500">Masquage automatique dans {left} s. Pensez à vider votre presse-papiers après usage.</p>
          <div className="flex justify-end"><button className="btn btn-primary" onClick={() => { setData(null); onClose(); }}>Masquer maintenant</button></div>
        </div>
      )}
    </Modal>
  );
}

// Coffre des accès aux chaînes de l'association (réservé au président)
export default function Vault() {
  const toast = useToast();
  const [d, setD] = useState(null);
  const [f, setF] = useState('');
  const [form, setForm] = useState(null);
  const [reveal, setReveal] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { setD(await api('GET', '/api/vault')); } catch (e) { toast(e.message, 'err'); setD({ platforms: [], items: [] }); } }, [toast]);
  useEffect(() => { load(); }, [load]);
  const items = (d?.items || []).filter((x) => !f || x.platform === f);
  const plats = [...new Set((d?.items || []).map((x) => x.platform))];

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      if (form.id) await api('PUT', `/api/vault/${form.id}`, form); else await api('POST', '/api/vault', form);
      toast(form.id ? 'Accès modifié.' : 'Accès enregistré dans le coffre.'); setForm(null); load();
    } catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  const remove = async (x) => {
    if (!confirm(`Supprimer définitivement l’accès « ${x.platform} · ${x.label} » ?`)) return;
    try { await api('DELETE', '/api/vault/' + x.id); toast('Accès supprimé.'); load(); } catch (e) { toast(e.message, 'err'); }
  };
  const up = (k) => (e) => setForm((s) => ({ ...s, [k]: e.target.value }));

  return (
    <div className="space-y-6">
      <PageHero icon={KeyRound} title="Accès des chaînes" subtitle={PAGES.vault.sub}>
        <button className="btn bg-white text-brand-600 shadow-lg hover:bg-blue-50" onClick={() => setForm(blank())}><Plus className="size-4" />Ajouter un accès</button>
      </PageHero>

      <div className="flex items-start gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200">
        <ShieldCheck className="mt-0.5 size-5 shrink-0" />
        <p><b>Coffre chiffré, réservé au président.</b> Les mots de passe sont chiffrés (AES-256) dans la base, jamais affichés dans les listes ni dans les sauvegardes. Pour en voir un, votre mot de passe vous est redemandé et chaque consultation est enregistrée dans l’audit. Activez aussi la <b>validation en deux étapes</b> sur chaque compte.</p>
      </div>

      {plats.length > 1 && <Chips value={f} onChange={setF} items={[['', 'Tout', d.items.length], ...plats.map((p) => [p, p, d.items.filter((x) => x.platform === p).length])]} />}

      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
        {items.map((x, i) => {
          const [Icon, bg] = BRAND[x.platform] || BRAND.Autre;
          return (
            <motion.article key={x.id} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i, 8) * 0.04 }} whileHover={{ y: -3 }} className="card flex flex-col gap-4 p-5">
              <div className="flex items-center gap-3">
                <span className={cx('grid size-12 shrink-0 place-items-center rounded-2xl text-white shadow-lg', bg)}><Icon className="size-6" /></span>
                <div className="min-w-0"><p className="truncate font-bold text-slate-900 dark:text-white">{x.label}</p><p className="text-xs font-semibold text-slate-500">{x.platform}</p></div>
              </div>
              <dl className="space-y-2 text-sm">
                {x.login && <div className="flex items-center gap-2"><dt className="w-20 shrink-0 text-xs text-slate-500">Identifiant</dt><dd className="min-w-0 flex-1 truncate font-medium">{x.login}</dd><button className="icon-btn size-8" title="Copier l’identifiant" onClick={() => copy(x.login, toast, 'Identifiant')}><Copy className="size-4" /></button></div>}
                <div className="flex items-center gap-2"><dt className="w-20 shrink-0 text-xs text-slate-500">Mot de passe</dt><dd className="flex-1 font-mono tracking-widest">••••••••••</dd><button className="btn btn-ghost btn-sm" onClick={() => setReveal(x)}><Eye className="size-3.5" />Afficher</button></div>
                {x.recovery && <div className="flex gap-2"><dt className="w-20 shrink-0 text-xs text-slate-500">Récupération</dt><dd className="min-w-0 flex-1 truncate">{x.recovery}</dd></div>}
                {x.has_notes && <p className="flex items-center gap-1.5 text-xs text-slate-500"><Lock className="size-3.5" />Notes secrètes enregistrées (codes de secours…)</p>}
              </dl>
              <div className="mt-auto flex items-center gap-1 border-t border-slate-100 pt-3 dark:border-night-700">
                <p className="min-w-0 flex-1 truncate text-[11px] text-slate-400">Modifié par {x.updated_by} · {ts(x.updated_at)}</p>
                {x.url && <a className="icon-btn" href={x.url} target="_blank" rel="noreferrer noopener" title="Ouvrir la plateforme"><ExternalLink className="size-4" /></a>}
                <button className="icon-btn" title="Modifier" onClick={() => setForm({ ...blank(), ...x, secret: '', notes: '' })}><Pencil className="size-4" /></button>
                <button className="icon-btn hover:!text-red-600" title="Supprimer" onClick={() => remove(x)}><Trash2 className="size-4" /></button>
              </div>
            </motion.article>
          );
        })}
      </div>
      {d && !items.length && <div className="card"><Empty icon={KeyRound}>Aucun accès enregistré. Ajoutez les comptes YouTube, TikTok, WhatsApp, Facebook, Gmail de l’association.</Empty></div>}

      <Modal open={!!form} onClose={() => setForm(null)} title={form?.id ? 'Modifier l’accès' : 'Ajouter un accès'} icon={KeyRound} wide>
        {form && (
          <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
            <Field label="Plateforme *"><select className="input" value={form.platform} onChange={up('platform')}>{(d?.platforms || []).map((p) => <option key={p}>{p}</option>)}</select></Field>
            <Field label="Nom du compte / de la chaîne *"><input className="input" autoFocus value={form.label} onChange={up('label')} placeholder="ex. ADEPHARM Officiel" /></Field>
            <Field label="Identifiant (e-mail, numéro, @nom)"><input className="input" autoComplete="off" value={form.login} onChange={up('login')} /></Field>
            <Field label={form.id ? 'Nouveau mot de passe (vide = conserver)' : 'Mot de passe / code de connexion *'}><input type="password" className="input" autoComplete="new-password" value={form.secret} onChange={up('secret')} /></Field>
            <Field label="E-mail / téléphone de récupération"><input className="input" value={form.recovery} onChange={up('recovery')} /></Field>
            <Field label="Lien de connexion"><input className="input" placeholder="https://" value={form.url} onChange={up('url')} /></Field>
            <Field label={form.id ? 'Notes secrètes — codes de secours (vide = conserver)' : 'Notes secrètes — codes de secours (facultatif)'} full><textarea className="input" rows={3} value={form.notes} onChange={up('notes')} /></Field>
            <div className="flex justify-end gap-2 pt-1 sm:col-span-2"><button type="button" className="btn btn-ghost" onClick={() => setForm(null)}>Annuler</button><button className="btn btn-primary" disabled={busy}>{form.id ? 'Mettre à jour' : 'Enregistrer dans le coffre'}</button></div>
          </form>
        )}
      </Modal>
      {reveal && <Reveal item={reveal} onClose={() => setReveal(null)} />}
    </div>
  );
}

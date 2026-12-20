import { useMemo, useState } from 'react';
import { FileUp, Send, ShieldCheck, X } from 'lucide-react';
import { api, upload } from '../lib/api';
import { ACCEPT, FIN_MODES, KINDS, dfr, fmt, todayStr } from '../lib/config';
import { useData } from '../lib/data';
import { Field, FieldInput, Modal, useToast } from './ui';

const blank = (kind) => ({ date: todayStr(), type: kind === 'exceptionnelle' ? 'Recette' : 'Dépense', categorie: '', montant: '', libelle: '', mode: FIN_MODES[0], reference: '', projet: '' });
const HELP = {
  depense: 'Dépense dépassant le seuil fixé par le président.',
  modification: 'Corriger une opération déjà validée par le président.',
  annulation: 'Annuler une opération financière confirmée (régularisation).',
  exceptionnelle: 'Opération hors du fonctionnement courant (subvention, remboursement, virement exceptionnel…).',
};

// Nouvelle demande de validation : préparation, justificatifs, puis « Soumettre pour validation »
export default function ValidationForm({ preset, onClose, onDone }) {
  const { D, gov, reload } = useData();
  const toast = useToast();
  const rules = gov || {};
  const on = { depense: rules.rule_depense, modification: rules.rule_modif, annulation: rules.rule_annul, exceptionnelle: rules.rule_exception };
  const kinds = Object.keys(KINDS).filter((k) => on[k] !== false);
  const [kind, setKind] = useState(preset?.kind && kinds.includes(preset.kind) ? preset.kind : kinds[0] || 'depense');
  const [target, setTarget] = useState(preset?.target || '');
  const [data, setData] = useState(preset?.data || blank(preset?.kind || kinds[0]));
  const [motif, setMotif] = useState('');
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const ops = useMemo(() => [...D.finances].sort((a, b) => ((b.date || '') < (a.date || '') ? -1 : 1)), [D.finances]);
  const needsTarget = kind === 'modification' || kind === 'annulation';
  const set = (k) => (v) => setData((d) => ({ ...d, [k]: v }));

  const pickKind = (k) => { setKind(k); setTarget(''); setData(blank(k)); };
  const pickTarget = (id) => {
    setTarget(id);
    const r = D.finances.find((x) => x.id === id);
    if (r) setData({ date: r.date, type: r.type, categorie: r.categorie, montant: r.montant, libelle: r.libelle, mode: r.mode, reference: r.reference || '', projet: r.projet || '' });
  };

  const submit = async (send) => {
    setBusy(true);
    let id = null;
    try {
      const payload = { kind, motif, ...(needsTarget ? { target } : {}), ...(kind !== 'annulation' ? { data: { ...data, montant: +data.montant || 0 } } : {}) };
      id = (await api('POST', '/api/validations', payload)).id;
      for (const f of files) await upload(f, 'validations', id, '');
      if (send) await api('POST', `/api/validations/${id}/submit`);
      toast(send ? 'Demande soumise au président : vous serez notifié de sa décision.' : 'Brouillon enregistré.');
      reload().catch(() => {}); onDone?.(id); onClose();
    } catch (x) {
      toast(x.message, 'err');
      if (id) { toast('Le brouillon est conservé dans « Suivi des validations » : complétez-le puis soumettez-le.', 'err'); reload().catch(() => {}); onDone?.(id); onClose(); }
    }
    setBusy(false);
  };

  return (
    <Modal open onClose={onClose} title="Demande de validation présidentielle" icon={ShieldCheck} wide>
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Type de demande" full>
            <select className="input" value={kind} onChange={(e) => pickKind(e.target.value)}>{kinds.map((k) => <option key={k} value={k}>{KINDS[k]}</option>)}</select>
            <p className="mt-1.5 text-xs text-slate-500">{HELP[kind]}</p>
          </Field>
          {needsTarget && (
            <Field label="Opération concernée *" full>
              <select className="input" value={target} onChange={(e) => pickTarget(e.target.value)}>
                <option value="">— Choisir une opération —</option>
                {ops.map((r) => <option key={r.id} value={r.id}>{dfr(r.date)} · {r.type} · {fmt(r.montant)} FCFA · {r.libelle || r.categorie}{r._val ? ' · validée' : ''}</option>)}
              </select>
            </Field>
          )}
          {kind !== 'annulation' && (
            <>
              <Field label="Date"><FieldInput ty="d" value={data.date} onChange={set('date')} /></Field>
              <Field label="Type">{kind === 'exceptionnelle' ? <FieldInput ty={['Recette', 'Dépense']} value={data.type} onChange={set('type')} /> : <input className="input" value={data.type} disabled />}</Field>
              <Field label="Catégorie"><FieldInput ty="t" value={data.categorie} onChange={set('categorie')} /></Field>
              <Field label="Montant (FCFA) *"><FieldInput ty="n" value={data.montant} onChange={set('montant')} /></Field>
              <Field label="Libellé" full><FieldInput ty="t" value={data.libelle} onChange={set('libelle')} /></Field>
              <Field label="Paiement"><FieldInput ty={FIN_MODES} value={data.mode} onChange={set('mode')} /></Field>
              <Field label="Référence (n° de transaction, chèque…)"><FieldInput ty="t" value={data.reference} onChange={set('reference')} /></Field>
              <Field label="Projet concerné" full><FieldInput ty={[['', '— Aucun projet —'], ...D.projets.map((p) => [p.id, p.nom])]} value={data.projet} onChange={set('projet')} /></Field>
            </>
          )}
          <Field label={kind === 'depense' ? 'Motif / objet (facultatif)' : 'Motif *'} full>
            <textarea className="input" rows={2} value={motif} onChange={(e) => setMotif(e.target.value)} />
          </Field>
          <Field label="Justificatifs (devis, facture, pièce…) *" full>
            <label className="input flex cursor-pointer items-center gap-2 text-slate-500"><FileUp className="size-4" />{files.length ? `${files.length} fichier(s) choisi(s)` : 'Joindre des fichiers'}
              <input type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => setFiles([...e.target.files])} />
            </label>
            {files.length > 0 && <ul className="mt-2 space-y-1 text-xs text-slate-500">{files.map((f, i) => <li key={i} className="flex items-center gap-2"><span className="truncate">{f.name}</span><button type="button" className="cursor-pointer text-red-500" onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="size-3.5" /></button></li>)}</ul>}
          </Field>
        </div>
        <p className="rounded-2xl bg-amber-50 p-3 text-xs text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">Une fois soumise, l’opération est <b>bloquée</b> jusqu’à la décision du président. Vous ne pourrez plus modifier la demande, mais vous suivrez son statut.</p>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Annuler</button>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => submit(false)}>Enregistrer en brouillon</button>
          <button type="button" className="btn btn-primary" disabled={busy || !kinds.length} onClick={() => submit(true)}><Send className="size-4" />{busy ? 'Envoi…' : 'Soumettre pour validation'}</button>
        </div>
      </div>
    </Modal>
  );
}

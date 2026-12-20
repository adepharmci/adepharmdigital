import { useState } from 'react';
import { Download, FileSpreadsheet } from 'lucide-react';
import { download, importMembers } from '../lib/api';
import { Badge, Modal, useToast } from './ui';

const TONE = { ok: ['À importer', 'green'], doublon: ['Doublon', 'amber'], erreur: ['Erreur', 'red'] };

// Reprise de l'existant : le trésorier envoie un fichier Excel ou CSV ; on contrôle d'abord (rien n'est écrit), puis on confirme.
export default function MemberImport({ onClose, onDone }) {
  const toast = useToast();
  const [file, setFile] = useState(null);
  const [prev, setPrev] = useState(null);
  const [busy, setBusy] = useState(false);
  const pick = (e) => { setFile(e.target.files[0] || null); setPrev(null); };
  const check = async () => {
    setBusy(true);
    try { setPrev(await importMembers(file, false)); } catch (x) { toast(x.message, 'err'); setPrev(null); }
    setBusy(false);
  };
  const run = async () => {
    setBusy(true);
    try {
      const r = await importMembers(file, true);
      toast(`${r.imported} membre${r.imported > 1 ? 's' : ''} importé${r.imported > 1 ? 's' : ''}.`);
      onDone();
    } catch (x) { toast(x.message, 'err'); }
    setBusy(false);
  };
  return (
    <Modal open onClose={onClose} title="Importer des membres" icon={FileSpreadsheet} wide>
      <div className="space-y-4">
        <p className="text-sm text-slate-500">Envoyez la liste de vos membres actuels (Excel .xlsx ou CSV). Colonnes : Nom, Prénoms, Promotion, Téléphone, Fonction, Statut, Date d’adhésion. Seul le nom est obligatoire. Les cotisations ne s’importent pas : elles se saisissent par des reçus.</p>
        <button className="btn btn-ghost btn-sm" onClick={() => download('/api/members/import/template', 'modele-import-membres.xlsx').catch((x) => toast(x.message, 'err'))}><Download className="size-3.5" />Télécharger le modèle Excel</button>
        <input type="file" accept=".xlsx,.csv,.txt" className="input" onChange={pick} />
        {file && !prev && <button className="btn btn-primary" disabled={busy} onClick={check}>{busy ? 'Contrôle…' : 'Contrôler le fichier'}</button>}
        {prev && (
          <div className="space-y-3">
            <div className="flex flex-wrap gap-2 text-sm">
              <Badge value={`${prev.ok} à importer`} t="green" /><Badge value={`${prev.doublons} doublon${prev.doublons > 1 ? 's' : ''}`} t="amber" /><Badge value={`${prev.erreurs} erreur${prev.erreurs > 1 ? 's' : ''}`} t="red" />
            </div>
            <div className="scroll-thin max-h-64 overflow-y-auto rounded-xl border border-slate-100 dark:border-night-700">
              {prev.rows.map((r) => (
                <div key={r.line} className="flex items-start gap-3 border-b border-slate-100 px-3 py-2 text-sm last:border-0 dark:border-night-700">
                  <span className="w-10 shrink-0 text-xs text-slate-400">L. {r.line}</span>
                  <span className="min-w-0 flex-1"><span className="font-semibold">{r.data?.nom} {r.data?.prenoms}</span>{r.message && <span className="block text-xs text-slate-500">{r.message}</span>}</span>
                  <Badge value={TONE[r.state][0]} t={TONE[r.state][1]} />
                </div>
              ))}
            </div>
            {prev.truncated && <p className="text-xs text-slate-400">Seules les 300 premières lignes sont affichées ; toutes sont traitées à l’import.</p>}
            <p className="text-xs text-slate-400">Les doublons et les lignes en erreur sont ignorés. Corrigez-les dans votre fichier puis recommencez, ou ajoutez-les à la main.</p>
            <div className="flex justify-end gap-2">
              <button className="btn btn-ghost" onClick={() => setPrev(null)}>Changer de fichier</button>
              <button className="btn btn-primary" disabled={busy || !prev.ok} onClick={run}>{busy ? 'Import…' : `Importer ${prev.ok} membre${prev.ok > 1 ? 's' : ''}`}</button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

import { useEffect, useMemo, useState } from 'react';
import { RefreshCw, ScrollText, Search } from 'lucide-react';
import { api } from '../lib/api';
import { PAGES } from '../components/icons';
import { Badge, Empty, PageHero, useToast } from '../components/ui';

const actionTone = (a) => (/supprim/i.test(a) || /échou/i.test(a) ? 'red' : /Création|ajouté|créé/i.test(a) ? 'green' : /Connexion|Déconnexion/.test(a) ? 'gray' : 'blue');

// Journal d'audit : réservé au président (le serveur refuse les autres rôles)
export default function Audit() {
  const toast = useToast();
  const [L, setL] = useState(null);
  const [a, setA] = useState('');
  const [q, setQ] = useState('');
  const load = async () => { try { setL(await api('GET', '/api/audit')); } catch (e) { toast(e.message, 'err'); setL([]); } };
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);

  const list = L || [];
  const acts = useMemo(() => [...new Set(list.map((x) => x.action))].sort(), [list]);
  const Q = q.toLowerCase();
  const F = list.filter((x) => (!a || x.action === a) && [x.username, x.action, x.target, x.detail].join(' ').toLowerCase().includes(Q));

  return (
    <div>
      <PageHero icon={ScrollText} title="Journal d’audit" subtitle="Visible uniquement par le président. Le journal est en lecture seule : aucune entrée ne peut être modifiée ni supprimée.">
        <button className="btn bg-white/15 text-white ring-1 ring-white/30 hover:bg-white/25" onClick={load}><RefreshCw className="size-4" />Actualiser</button>
      </PageHero>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row">
        <select className="input rounded-full sm:w-60" value={a} onChange={(e) => setA(e.target.value)}><option value="">Toutes les actions</option>{acts.map((x) => <option key={x}>{x}</option>)}</select>
        <div className="relative flex-1"><Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" /><input className="input rounded-full pl-10" placeholder="Rechercher (utilisateur, module, détail)…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      </div>
      <p className="mb-2 text-sm text-slate-500">{F.length} entrée(s)</p>
      <div className="card scroll-thin overflow-x-auto">
        <table className="w-full min-w-max">
          <thead><tr><th className="th">Date</th><th className="th">Utilisateur</th><th className="th">Action</th><th className="th">Module / cible</th><th className="th">Détail</th></tr></thead>
          <tbody>
            {F.map((x) => (
              <tr key={x.id} className="tr">
                <td className="td whitespace-nowrap text-slate-500">{(x.at || '').replace('T', ' ')}</td>
                <td className="td font-semibold">{x.username || '—'}</td>
                <td className="td"><Badge value={x.action} t={actionTone(x.action)} /></td>
                <td className="td">{x.target}</td>
                <td className="td text-slate-500">{x.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {L !== null && !F.length && <Empty icon={ScrollText}>Aucune entrée dans le journal.</Empty>}
      </div>
    </div>
  );
}

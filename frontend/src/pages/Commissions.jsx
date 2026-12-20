import { useCallback, useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { ChevronRight, Coins, FileText, Network, Pencil, Plus, Users } from 'lucide-react';
import { api } from '../lib/api';
import { fmt } from '../lib/config';
import { PAGES } from '../components/icons';
import CommissionForm from '../components/CommissionForm';
import { Badge, Empty, PageHero, useToast } from '../components/ui';
import CommissionDetail from './CommissionDetail';

function List({ me, go }) {
  const toast = useToast();
  const [d, setD] = useState(null);
  const [form, setForm] = useState(null); // null = fermé, {} = nouvelle commission, sinon la commission à modifier
  const load = useCallback(async () => {
    try { setD(await api('GET', '/api/commissions')); }
    catch (x) { toast(x.message, 'err'); setD((p) => p || { commissions: [], inbox: { requests: [], reports: [] }, can_manage: false }); }
  }, [toast]);
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, 15000);
    return () => clearInterval(t);
  }, [load]);

  const boss = me.role === 'president';
  const list = d?.commissions || [];
  const inbox = d?.inbox || { requests: [], reports: [] };
  return (
    <div className="space-y-6">
      <PageHero icon={Network} title="Commissions" subtitle={PAGES.com.sub}>
        {boss && <button className="btn bg-white text-navy-900 hover:bg-blue-50" onClick={() => setForm({})}><Plus className="size-4" />Nouvelle commission</button>}
      </PageHero>

      {(inbox.requests.length > 0 || inbox.reports.length > 0) && (
        <div className="card space-y-2 p-5">
          <p className="text-xs font-semibold tracking-wider text-slate-400 uppercase">À traiter</p>
          {inbox.requests.map((q) => (
            <button key={q.id} onClick={() => go('com', { cid: q.commission_id })} className="flex w-full cursor-pointer items-center gap-3 rounded-xl p-3 text-left hover:bg-brand-50 dark:hover:bg-night-700">
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-600 dark:bg-amber-500/15"><Coins className="size-5" /></span>
              <span className="min-w-0 flex-1"><span className="block truncate text-sm font-bold">Requête de financement : {q.title}</span><span className="block truncate text-xs text-slate-500">{q.commission} · {q.author} · {fmt(q.amount)} FCFA</span></span>
              <ChevronRight className="size-4 text-slate-400" />
            </button>
          ))}
          {inbox.reports.map((r) => (
            <button key={r.id} onClick={() => go('com', { cid: r.commission_id })} className="flex w-full cursor-pointer items-center gap-3 rounded-xl p-3 text-left hover:bg-brand-50 dark:hover:bg-night-700">
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-violet-50 text-violet-600 dark:bg-violet-500/15"><FileText className="size-5" /></span>
              <span className="min-w-0 flex-1"><span className="block truncate text-sm font-bold">Bilan d’activité à lire : {r.title}</span><span className="block truncate text-xs text-slate-500">{r.commission} · {r.author}</span></span>
              <ChevronRight className="size-4 text-slate-400" />
            </button>
          ))}
        </div>
      )}

      {d === null && <div className="grid place-items-center py-16"><div className="size-8 animate-spin rounded-full border-4 border-brand-500/20 border-t-brand-500" /></div>}
      {d && !list.length && (
        <div className="card"><Empty icon={Network}>{boss ? 'Aucune commission pour le moment. Créez la première et choisissez vous-même ses membres.' : 'Vous ne faites partie d’aucune commission.'}</Empty></div>
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {list.map((c, i) => (
          <motion.div key={c.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }}
            className="card relative cursor-pointer p-5 transition hover:-translate-y-1 hover:shadow-lg" onClick={() => go('com', { cid: c.id })}>
            <div className="flex items-start gap-3">
              <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-500 dark:bg-brand-500/15"><Network className="size-5" /></span>
              <div className="min-w-0 flex-1">
                <h3 className="truncate text-base font-extrabold text-slate-900 dark:text-white">{c.name}</h3>
                <p className="line-clamp-2 min-h-10 text-sm text-slate-500">{c.mission || 'Aucune mission décrite.'}</p>
              </div>
              {boss && c.status === 'active' && <button className="icon-btn" title="Modifier" onClick={(e) => { e.stopPropagation(); setForm(c); }}><Pencil className="size-4" /></button>}
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {c.status !== 'active' && <Badge value="Dissoute" t="gray" />}
              {c.my_role && <Badge value={c.my_role === 'responsable' ? 'Vous êtes responsable' : 'Vous êtes membre'} t="blue" />}
              {c.open_requests > 0 && <Badge value={`${c.open_requests} requête${c.open_requests > 1 ? 's' : ''} en cours`} t="amber" />}
            </div>
            {c.budget > 0 && (
              <div className="mt-3">
                <div className="h-1.5 overflow-hidden rounded-full bg-slate-100 dark:bg-night-700"><div className={`h-full rounded-full ${c.remaining === 0 ? 'bg-red-500' : 'bg-brand-500'}`} style={{ width: `${Math.min(100, Math.round((c.committed / c.budget) * 100))}%` }} /></div>
                <p className="mt-1 text-xs text-slate-500">Budget {fmt(c.budget)} FCFA · reste <strong>{fmt(c.remaining)}</strong></p>
              </div>
            )}
            <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1"><Users className="size-3.5" />{c.members.length} membre{c.members.length > 1 ? 's' : ''}</span>
              <span className="inline-flex items-center gap-1"><FileText className="size-3.5" />{c.n_reports} bilan{c.n_reports > 1 ? 's' : ''}</span>
              {c.granted_total > 0 && <span className="inline-flex items-center gap-1"><Coins className="size-3.5" />{fmt(c.granted_total)} FCFA accordés</span>}
            </div>
            <p className="mt-3 truncate text-xs text-slate-400">{c.members.map((m) => (m.role === 'responsable' ? '★ ' : '') + m.name).join(' · ') || 'Aucun membre'}</p>
          </motion.div>
        ))}
      </div>
      {form && <CommissionForm initial={form.id ? form : null} onClose={() => setForm(null)} onSaved={() => { setForm(null); load(); }} />}
    </div>
  );
}

export default function Commissions({ me, go, cid }) {
  return cid ? <CommissionDetail me={me} go={go} cid={cid} /> : <List me={me} go={go} />;
}

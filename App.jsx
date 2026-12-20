import { useCallback, useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { api, setAuthLost } from './lib/api';
import { hidden } from './lib/config';
import { DataProvider, useData } from './lib/data';
import { Sidebar, Topbar } from './components/Layout';
import { PAGES } from './components/icons';
import { ToastProvider } from './components/ui';
import Login from './pages/Login';
import Dashboard from './pages/Dashboard';
import Sheet from './pages/Sheet';
import PartnerDetail from './pages/PartnerDetail';
import Library from './pages/Library';
import Archives from './pages/Archives';
import Backup from './pages/Backup';
import Users from './pages/Users';
import Audit from './pages/Audit';
import Validations from './pages/Validations';
import Governance from './pages/Governance';
import Vault from './pages/Vault';
import Receipts from './pages/Receipts';
import Cotisations from './pages/Cotisations';
import Reports from './pages/Reports';
import Partners from './pages/Partners';
import Commissions from './pages/Commissions';
import { PrintProvider } from './components/PrintPortal';
import Settings from './pages/Settings';
import TwoFactor from './components/TwoFactor';

function Page({ view, me, go }) {
  const { tab, pid, q, add, vid, kind, memberId, period, cid } = view;
  if (tab === 'dash') return <Dashboard me={me} go={go} />;
  if (tab === 'val' && (['president', 'tresorier'].includes(me.role) || me.decider)) return <Validations me={me} go={go} vid={vid} />;
  if (tab === 'com' && (['president', 'tresorier'].includes(me.role) || me.commissions?.length)) return <Commissions me={me} go={go} cid={cid} />;
  if (tab === 'gov' && me.role === 'president') return <Governance me={me} />;
  if (tab === 'vault' && me.role === 'president') return <Vault />;
  if (tab === 'rec' && ['president', 'tresorier'].includes(me.role)) return <Receipts me={me} kind={kind} memberId={memberId} period={period} />;
  if (tab === 'cot' && ['president', 'tresorier'].includes(me.role)) return <Cotisations me={me} go={go} />;
  if (tab === 'rap' && ['president', 'tresorier'].includes(me.role)) return <Reports />;
  if (tab === 'partenaires' && pid) return <PartnerDetail pid={pid} me={me} go={go} />;
  if (tab === 'partenaires') return <Partners me={me} go={go} q={q || ''} />;
  if (tab === 'ressources') return <Library me={me} openAdd={add} />;
  if (tab === 'arc') return <Archives me={me} />;
  if (tab === 'sav') return <Backup me={me} />;
  if (tab === 'usr' && me.role === 'president') return <Users me={me} />;
  if (tab === 'aud' && me.role === 'president') return <Audit />;
  if (tab === 'set' && me.role === 'president') return <Settings />;
  if (PAGES[tab] && !hidden(tab, me.role) && ['membres', 'finances', 'activites', 'partenaires', 'projets', 'courriers', 'reunions'].includes(tab)) {
    return <Sheet tab={tab} me={me} go={go} initialQ={q || ''} openAdd={!!add} />;
  }
  return <Dashboard me={me} go={go} />;
}

function Shell({ me: me0, onLogout }) {
  const { loaded, error, notif } = useData();
  const me = notif.flags ? { ...me0, ...notif.flags } : me0; // rôle et droits mis à jour en direct (délégation, nouveau mandat…)
  const [view, setView] = useState({ tab: 'dash', pid: null, q: '', add: false, vid: null, kind: null, n: 0 });
  const [menu, setMenu] = useState(false);
  const go = useCallback((tab, o = {}) => {
    setView((v) => ({ tab, pid: o.pid || null, q: o.q || '', add: !!o.add, vid: o.vid || null, kind: o.kind || null, memberId: o.memberId || null, period: o.period || null, cid: o.cid || null, n: v.n + 1 }));
    window.scrollTo({ top: 0 });
  }, []);
  const activeTab = view.tab;
  return (
    <div className="min-h-screen lg:pl-64">
      <Sidebar me={me} tab={activeTab} go={go} open={menu} onClose={() => setMenu(false)} />
      <Topbar me={me} go={go} onMenu={() => setMenu(true)} onLogout={onLogout} />
      <main className="mx-auto max-w-[1500px] px-4 pt-2 pb-12 sm:px-6 lg:px-8">
        {!loaded ? (
          <div className="grid place-items-center py-32"><div className="size-10 animate-spin rounded-full border-4 border-brand-500/20 border-t-brand-500" /></div>
        ) : (
          <>
            {error && <div className="mb-4 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm font-medium text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300">Impossible de charger les données : {error}</div>}
            <AnimatePresence mode="wait">
              <motion.div key={view.n} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
                <Page view={view} me={me} go={go} />
              </motion.div>
            </AnimatePresence>
          </>
        )}
      </main>
    </div>
  );
}

function TwoFactorGate({ onDone, onLogout }) {
  return (
    <div className="grid min-h-screen place-items-center p-6">
      <div className="w-full max-w-md space-y-4">
        <div className="card p-6">
          <h2 className="text-xl font-extrabold text-slate-900 dark:text-white">Activez la double authentification</h2>
          <p className="mt-2 text-sm text-slate-500">Elle est obligatoire pour le président et le trésorier, qui gèrent l’argent et les accès de l’association. Cela prend deux minutes ; vous pourrez ensuite accéder à l’application.</p>
        </div>
        <TwoFactor onDone={onDone} />
        <button className="btn btn-ghost w-full" onClick={onLogout}>Se déconnecter</button>
      </div>
    </div>
  );
}

export default function App() {
  const [me, setMe] = useState(undefined); // undefined = vérification, null = déconnecté
  useEffect(() => {
    setAuthLost(() => setMe(null));
    api('GET', '/api/me').then(setMe).catch(() => setMe(null));
  }, []);
  const logout = () => api('POST', '/api/logout').catch(() => {}).finally(() => setMe(null));

  return (
    <ToastProvider>
      {me === undefined ? (
        <div className="grid min-h-screen place-items-center"><div className="size-10 animate-spin rounded-full border-4 border-brand-500/20 border-t-brand-500" /></div>
      ) : !me ? (
        <Login onLogin={setMe} />
      ) : me.twofa_missing ? (
        <TwoFactorGate onDone={() => api('GET', '/api/me').then(setMe).catch(() => setMe(null))} onLogout={logout} />
      ) : (
        <DataProvider key={me.username}><PrintProvider><Shell me={me} onLogout={logout} /></PrintProvider></DataProvider>
      )}
    </ToastProvider>
  );
}

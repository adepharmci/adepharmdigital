import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { api } from './api';
import { EMPTY } from './config';

const Ctx = createContext(null);
export const useData = () => useContext(Ctx);

export function DataProvider({ children }) {
  const [s, setS] = useState({ D: EMPTY, FC: {}, mandat: '', logo: '', snapshot: null, gov: null, mandate: null, recent: [], loaded: false, error: '' });
  const sig = useRef('');
  const [notif, setNotif] = useState({ items: [], unread: 0, pending: 0, flags: null });

  const load = useCallback(async () => {
    const o = await api('GET', '/api/data');
    const str = JSON.stringify(o);
    if (str === sig.current) return;
    sig.current = str;
    const D = {};
    Object.keys(EMPTY).forEach((k) => { D[k] = o[k] || []; });
    setS({ D, FC: o._files || {}, mandat: o._mandat || '', logo: o._logo || '', snapshot: o._snapshot || null, gov: o._gov || null, mandate: o._mandate || null, recent: o._recent || [], loaded: true, error: '' });
  }, []);

  useEffect(() => {
    load().catch((e) => setS((x) => ({ ...x, loaded: true, error: e.message })));
    // Synchronisation régulière : plusieurs personnes peuvent travailler en même temps
    const t = setInterval(() => { if (!document.hidden) load().catch(() => {}); }, 15000);
    return () => clearInterval(t);
  }, [load]);

  // Notifications : stockées en base, retrouvées à la prochaine connexion ; actualisées toutes les 10 s
  const loadNotif = useCallback(async () => {
    try {
      const o = await api('GET', '/api/notifications');
      setNotif((p) => (JSON.stringify(p) === JSON.stringify(o) ? p : o));
    } catch { /* hors ligne : on réessaiera */ }
  }, []);
  useEffect(() => {
    loadNotif();
    const t = setInterval(() => { if (!document.hidden) loadNotif(); }, 10000);
    return () => clearInterval(t);
  }, [loadNotif]);
  const markRead = async (id) => { try { await api('POST', '/api/notifications/read', id ? { id } : {}); } catch { /* ignore */ } loadNotif(); };

  const patch = (col, fn) => setS((x) => ({ ...x, D: { ...x.D, [col]: fn(x.D[col]) } }));

  const add = async (col, o) => {
    const r = await api('POST', '/api/c/' + col, o);
    patch(col, (L) => [...L, r]);
    load().catch(() => {});
    return r;
  };
  const set = async (col, id, o) => {
    const r = await api('PUT', `/api/c/${col}/${id}`, o);
    patch(col, (L) => (L.some((x) => x.id === id) ? L.map((x) => (x.id === id ? r : x)) : [...L, r]));
    load().catch(() => {});
    return r;
  };
  const del = async (col, id) => {
    await api('DELETE', `/api/c/${col}/${id}`);
    setS((x) => {
      const D = { ...x.D, [col]: x.D[col].filter((r) => r.id !== id) };
      if (col === 'partenaires') D.transactions = D.transactions.filter((t) => t.partenaire !== id);
      return { ...x, D };
    });
    load().catch(() => {});
  };
  const setMandat = (m) => setS((x) => ({ ...x, mandat: m }));

  return <Ctx.Provider value={{ ...s, notif, markRead, reloadNotif: loadNotif, add, set, del, reload: load, setMandat }}>{children}</Ctx.Provider>;
}

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { api } from './api';
import { EMPTY } from './config';

const Ctx = createContext(null);
export const useData = () => useContext(Ctx);

export function DataProvider({ children }) {
  const [s, setS] = useState({ D: EMPTY, FC: {}, mandat: '', logo: '', snapshot: null, recent: [], loaded: false, error: '' });
  const sig = useRef('');

  const load = useCallback(async () => {
    const o = await api('GET', '/api/data');
    const str = JSON.stringify(o);
    if (str === sig.current) return;
    sig.current = str;
    const D = {};
    Object.keys(EMPTY).forEach((k) => { D[k] = o[k] || []; });
    setS({ D, FC: o._files || {}, mandat: o._mandat || '', logo: o._logo || '', snapshot: o._snapshot || null, recent: o._recent || [], loaded: true, error: '' });
  }, []);

  useEffect(() => {
    load().catch((e) => setS((x) => ({ ...x, loaded: true, error: e.message })));
    // Synchronisation régulière : plusieurs personnes peuvent travailler en même temps
    const t = setInterval(() => { if (!document.hidden) load().catch(() => {}); }, 15000);
    return () => clearInterval(t);
  }, [load]);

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

  return <Ctx.Provider value={{ ...s, add, set, del, reload: load, setMandat }}>{children}</Ctx.Provider>;
}

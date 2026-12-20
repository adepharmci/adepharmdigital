import { useCallback, useEffect, useState } from 'react';
import { api } from './api';

// Sollicitations, contributions et versions des photos ; actualisé toutes les 15 s
export function usePartnerOverview() {
  const [o, setO] = useState(null);
  const load = useCallback(async () => { try { setO(await api('GET', '/api/partners/overview')); } catch { /* hors ligne */ } }, []);
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, 15000);
    return () => clearInterval(t);
  }, [load]);
  return [o, load];
}

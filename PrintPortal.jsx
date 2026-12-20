import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import ReceiptSheet from './ReceiptSheet';

const Ctx = createContext(() => {});
export const usePrint = () => useContext(Ctx);

// Imprime un ou plusieurs reçus (un par page A5). « Enregistrer en PDF » se choisit dans la fenêtre d'impression.
export function PrintProvider({ children }) {
  const [job, setJob] = useState(null);
  const print = useCallback((items, org, logoV) => setJob({ items, org, logoV }), []);
  useEffect(() => {
    if (!job) return undefined;
    const done = () => setJob(null);
    window.addEventListener('afterprint', done, { once: true });
    const t = setTimeout(() => window.print(), 400); // laisse le temps au logo de s'afficher
    return () => { clearTimeout(t); window.removeEventListener('afterprint', done); };
  }, [job]);
  return (
    <Ctx.Provider value={print}>
      {children}
      {job && createPortal(<div className="print-only">{job.items.map((r, i) => <div key={r.id || i} className="print-page"><ReceiptSheet r={r} org={job.org} logoV={job.logoV} /></div>)}</div>, document.body)}
    </Ctx.Provider>
  );
}

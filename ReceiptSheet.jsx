import { dfr, fmt } from '../lib/config';
import { enLettres } from '../lib/numwords';
import { Logo } from './ui';

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const KIND = { adhesion: 'Adhésion', cotisation: 'Cotisation annuelle', autre: 'Paiement' };

// Reçu de paiement : un « papier » blanc (identique à l'écran et à l'impression)
export default function ReceiptSheet({ r, org = {}, logoV = '' }) {
  const cancelled = r.status === 'annule';
  const amount = Math.round(+r.amount || 0);
  return (
    <div className="relative mx-auto w-full max-w-[820px] overflow-hidden rounded-xl border-2 border-[#0a2a7a] bg-white p-6 text-[#0f172a] shadow-sm sm:p-8 print:max-w-none print:rounded-none print:p-4 print:shadow-none print:break-inside-avoid" style={{ colorScheme: 'light' }}>
      {cancelled && (
        <div className="pointer-events-none absolute inset-0 z-10 grid place-items-center">
          <span className="-rotate-12 rounded-xl border-8 border-red-600/70 px-8 py-2 text-6xl font-black tracking-widest text-red-600/70">ANNULÉ</span>
        </div>
      )}
      <header className="flex flex-wrap items-start justify-between gap-4 border-b-2 border-[#0a2a7a] pb-4 print:gap-2 print:pb-2">
        <div className="flex items-center gap-3">
          <span className="grid size-16 place-items-center overflow-hidden rounded-xl border border-slate-200 bg-white p-1 print:size-12"><Logo v={logoV} alt="" className="size-full object-contain" /></span>
          <div>
            <p className="text-2xl leading-none font-extrabold tracking-wide text-[#0a2a7a]">ADEPHARM</p>
            <p className="text-[11px] font-semibold tracking-[.22em] text-slate-500">CÔTE D’IVOIRE</p>
            {org.contact && <p className="mt-1 max-w-64 text-[11px] text-slate-500">{org.contact}</p>}
          </div>
        </div>
        <div className="text-right">
          <p className="text-xl font-extrabold tracking-wide text-[#0a2a7a]">REÇU DE PAIEMENT</p>
          <p className="text-sm font-bold">N° {r.number || <span className="font-normal text-slate-400 italic">attribué à l’émission</span>}</p>
          <p className="text-xs text-slate-500">Date du paiement : <b className="text-slate-800">{dfr(r.pay_date) || '—'}</b></p>
        </div>
      </header>

      <dl className="mt-5 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-[150px_1fr] print:mt-3 print:gap-y-1.5 print:grid-cols-[140px_1fr]">
        <dt className="text-slate-500">Reçu de</dt>
        <dd className="text-base font-bold">{r.payer || <span className="font-normal text-slate-300">—</span>}{r.phone ? <span className="ml-2 text-xs font-normal text-slate-500">Tél. {r.phone}</span> : null}</dd>
        <dt className="text-slate-500">Objet</dt>
        <dd className="font-semibold">{r.label || KIND[r.kind]}</dd>
        <dt className="text-slate-500">La somme de</dt>
        <dd>
          <span className="inline-block rounded-lg bg-[#eef5ff] px-3 py-1 text-2xl font-extrabold text-[#0a2a7a] print:text-xl">{fmt(amount)} FCFA</span>
          <p className="mt-1 text-sm italic">{cap(enLettres(amount))} francs CFA</p>
        </dd>
        <dt className="text-slate-500">Mode de paiement</dt>
        <dd className="font-semibold">{r.mode}</dd>
        {r.kind === 'cotisation' && r.due_after != null && (<><dt className="text-slate-500">Reste à payer</dt><dd className="font-semibold">{r.due_after > 0 ? `${fmt(r.due_after)} FCFA` : 'Aucun — cotisation soldée ✔'}</dd></>)}
        {r.notes && (<><dt className="text-slate-500">Observation</dt><dd>{r.notes}</dd></>)}
      </dl>

      <footer className="mt-8 grid grid-cols-2 gap-6 text-center text-sm print:mt-3 print:gap-3">
        <div><p className="text-xs text-slate-500">Cachet de l’association</p><div className="mx-auto mt-1 h-20 w-40 rounded-lg border border-dashed border-slate-300 print:h-14" /></div>
        <div><p className="text-xs text-slate-500">Le Trésorier</p><div className="mx-auto mt-1 h-14 w-44 border-b border-slate-400 print:h-10" /><p className="mt-1 font-bold">{r.issued_by_name || ''}</p></div>
      </footer>
      <p className="mt-5 border-t border-slate-200 pt-2 text-center text-[10px] text-slate-400 print:mt-2 print:pt-1">
        Ce reçu atteste du paiement indiqué ci-dessus{org.mandate ? ` · Mandat ${org.mandate}` : ''}{r.number ? ` · Émis dans le logiciel ADEPHARM sous le n° ${r.number}` : ''}.
        {cancelled && ` Reçu annulé : ${r.cancel_reason || ''}`}
      </p>
    </div>
  );
}

import { useEffect, useState } from 'react';
import { Bell, BellOff } from 'lucide-react';
import { api } from '../lib/api';
import { Badge, useToast } from './ui';

// Clé publique du serveur (base64url) -> format attendu par le navigateur
const toKey = (b64) => {
  const raw = atob((b64 + '='.repeat((4 - (b64.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
};

// ArrayBuffer -> base64url (pour comparer avec la clé du serveur)
const fromKey = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).split('+').join('-').split('/').join('_').split('=').join('');

// Alertes sur CE téléphone / ordinateur : une demande de validation arrive même application fermée.
export default function PushToggle() {
  const toast = useToast();
  const [st, setSt] = useState(null);     // état serveur
  const [here, setHere] = useState(false); // cet appareil est-il abonné ?
  const [busy, setBusy] = useState(false);
  const supported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  const denied = supported && Notification.permission === 'denied';
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);

  const load = async () => {
    try {
      setSt(await api('GET', '/api/push'));
      if (supported) { const reg = await navigator.serviceWorker.ready; setHere(!!(await reg.pushManager.getSubscription())); }
    } catch (e) { toast(e.message, 'err'); }
  };
  useEffect(() => { load(); /* eslint-disable-next-line */ }, []);

  const run = async (fn) => { setBusy(true); try { await fn(); } catch (e) { toast(e.message, 'err'); } finally { setBusy(false); } };

  const enable = () => run(async () => {
    if ((await Notification.requestPermission()) !== 'granted') { toast('Autorisation refusée : activez les notifications pour ce site dans les réglages du navigateur.', 'err'); return; }
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    // abonnement créé avec une ancienne clé du serveur : il ne marcherait plus, on le recrée
    if (sub && sub.options && sub.options.applicationServerKey && fromKey(sub.options.applicationServerKey) !== st.public_key) { await sub.unsubscribe(); sub = null; }
    if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: toKey(st.public_key) });
    await api('POST', '/api/push/subscribe', sub.toJSON());
    toast('Alertes activées sur cet appareil.');
    await load();
  });

  const disable = () => run(async () => {
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.getSubscription();
    if (sub) { await api('POST', '/api/push/unsubscribe', { endpoint: sub.endpoint }); await sub.unsubscribe(); }
    toast('Alertes désactivées sur cet appareil.');
    await load();
  });

  const test = () => run(async () => {
    const r = await api('POST', '/api/push/test');
    toast(r.sent ? 'Essai envoyé : l’alerte doit apparaître dans quelques secondes.' : 'Aucun appareil n’a reçu l’essai. Réactivez les alertes sur cet appareil.', r.sent ? undefined : 'err');
  });

  if (!st) return <div className="card p-6 text-sm text-slate-500">Chargement…</div>;
  return (
    <div className="card space-y-4 p-6">
      <h3 className="flex items-center gap-2 font-bold text-slate-900 dark:text-white">
        {here ? <Bell className="size-5 text-emerald-600" /> : <BellOff className="size-5 text-slate-400" />}
        Alertes sur ce téléphone
        <Badge value={here ? 'Actives ici' : 'Inactives ici'} t={here ? 'green' : 'gray'} />
      </h3>
      <p className="text-sm text-slate-500">Recevez une alerte (demande de validation, délégation, mandat…) même quand l’application est fermée. Seul le titre s’affiche : jamais de montant sur l’écran verrouillé.</p>
      {!st.available ? (
        <p className="text-sm font-medium text-amber-600">Les alertes sont indisponibles sur ce serveur.</p>
      ) : !supported ? (
        <p className="text-sm font-medium text-amber-600">{ios ? 'Sur iPhone et iPad : touchez « Partager », puis « Sur l’écran d’accueil », et ouvrez ADEPHARM depuis cette icône (iOS 16.4 ou plus récent). Revenez ensuite ici.' : 'Ce navigateur ne gère pas les alertes. Essayez Chrome, Edge, Firefox ou Safari à jour.'}</p>
      ) : denied ? (
        <p className="text-sm font-medium text-amber-600">Les notifications sont bloquées pour ce site : autorisez-les dans les réglages du navigateur, puis rechargez la page.</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {here ? (
            <>
              <button className="btn btn-ghost" disabled={busy} onClick={test}>Envoyer un essai</button>
              <button className="btn btn-ghost" disabled={busy} onClick={disable}>Désactiver ici</button>
            </>
          ) : <button className="btn btn-primary" disabled={busy} onClick={enable}>Activer sur cet appareil</button>}
        </div>
      )}
      {st.devices > 0 && <p className="text-xs text-slate-400">Appareils enregistrés pour votre compte : {st.devices}</p>}
    </div>
  );
}

import { useEffect, useState } from 'react';

export const photoUrl = (id, v) => `/api/partners/${id}/photo?v=${v}`;
export const SOL = {
  en_attente: ['En attente de réponse', 'gray'], acceptee: ['Acceptée', 'blue'], refusee: ['Refusée', 'red'],
  engagement: ['Engagement confirmé', 'purple'], partielle: ['Partiellement payée', 'amber'], payee: ['Entièrement payée', 'green'],
};
export const SOL_MANUAL = ['en_attente', 'acceptee', 'refusee', 'engagement'];
export const P_TYPES = ['Institution', 'Entreprise', 'ONG / Association', 'Particulier', 'Autre'];
export const P_STATUS = ['Actif', 'En discussion', 'Terminé', 'Inactif'];
export const initials = (n) => String(n || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');

const hashColor = (name) => {
  let h = 0;
  for (const ch of String(name)) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return `hsl(${h} 68% 46%)`;
};

// Identité visuelle d'un partenaire : couleur dominante de sa photo (ou couleur propre à son nom)
export function usePartnerLook(src, name) {
  const [accent, setAccent] = useState(() => hashColor(name));
  useEffect(() => {
    setAccent(hashColor(name));
    if (!src) return undefined;
    let dead = false;
    const img = new Image();
    img.onload = () => {
      try {
        const c = document.createElement('canvas');
        c.width = c.height = 24;
        const x = c.getContext('2d', { willReadFrequently: true });
        x.drawImage(img, 0, 0, 24, 24);
        const d = x.getImageData(0, 0, 24, 24).data;
        let r = 0, g = 0, b = 0, w = 0;
        for (let i = 0; i < d.length; i += 4) {
          const [R, G, B, A] = [d[i], d[i + 1], d[i + 2], d[i + 3]];
          if (A < 128 || (R > 235 && G > 235 && B > 235)) continue; // ignore fond transparent ou blanc
          const wt = Math.max(R, G, B) - Math.min(R, G, B) + 12; // privilégie les teintes vives
          r += R * wt; g += G * wt; b += B * wt; w += wt;
        }
        if (!w || dead) return;
        r /= w; g /= w; b /= w;
        const mx = Math.max(r, g, b) / 255, mn = Math.min(r, g, b) / 255, l = (mx + mn) / 2, dl = mx - mn;
        let h = 0;
        if (dl) h = mx === r / 255 ? ((g - b) / 255 / dl) % 6 : mx === g / 255 ? (b - r) / 255 / dl + 2 : (r - g) / 255 / dl + 4;
        h = Math.round((h * 60 + 360) % 360);
        const s = dl ? Math.min(0.85, dl / (1 - Math.abs(2 * l - 1))) : 0.5;
        setAccent(`hsl(${h} ${Math.round(Math.max(s, 0.45) * 100)}% ${Math.round(Math.min(Math.max(l, 0.34), 0.5) * 100)}%)`);
      } catch { /* image illisible : on garde la couleur propre au nom */ }
    };
    img.src = src;
    return () => { dead = true; };
  }, [src, name]);
  return accent;
}

// Chiffres du module : sollicité / promis / encaissé, par partenaire et au total
export function computeStats(partners, sols, ctbs) {
  const per = {};
  partners.forEach((p) => { per[p.id] = { requested: 0, promised: 0, collected: 0, n: 0, accepted: 0, refused: 0 }; });
  sols.forEach((s) => {
    const a = per[s.partner_id]; if (!a) return;
    a.n += 1; a.requested += s.amount_requested; a.promised += s.amount_promised;
    if (['acceptee', 'engagement', 'partielle', 'payee'].includes(s.status)) a.accepted += 1;
    if (s.status === 'refusee') a.refused += 1;
  });
  ctbs.filter((c) => c.status === 'valide').forEach((c) => { if (per[c.partner_id]) per[c.partner_id].collected += c.amount; });
  const vals = Object.values(per), sum = (k) => vals.reduce((t, v) => t + v[k], 0);
  return {
    per,
    partners: partners.length,
    solicited: vals.filter((v) => v.n > 0).length,
    accepted: vals.filter((v) => v.accepted > 0).length,
    refused: vals.filter((v) => v.refused > 0).length,
    requested: sum('requested'), promised: sum('promised'), collected: sum('collected'),
    byStatus: Object.keys(SOL).map((k) => ({ key: k, name: SOL[k][0], value: sols.filter((s) => s.status === k).length })),
  };
}

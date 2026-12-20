let onAuthLost = () => {};
export const setAuthLost = (f) => { onAuthLost = f; };

export async function api(method, url, body) {
  let r;
  try {
    r = await fetch(url, {
      method,
      credentials: 'same-origin',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error('Serveur injoignable');
  }
  if (r.status === 401 && url !== '/api/login' && url !== '/api/me') {
    onAuthLost();
    throw new Error('Session expirée');
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(j.error || 'Erreur ' + r.status); e.data = j; throw e; }
  return j;
}

// Télécharge un fichier (rapport PDF / Excel) : les erreurs du serveur sont lues et affichées, la session expirée est gérée comme ailleurs.
export async function download(url, fallbackName) {
  let r;
  try { r = await fetch(url, { credentials: 'same-origin' }); } catch { throw new Error('Serveur injoignable'); }
  if (r.status === 401) { onAuthLost(); throw new Error('Session expirée'); }
  if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || 'Erreur ' + r.status); }
  const blob = await r.blob();
  const m = /filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = m ? m[1] : fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

export async function upload(file, module, ref, note) {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('module', module);
  fd.append('ref_id', ref || '');
  fd.append('note', note || '');
  let r;
  try { r = await fetch('/api/files', { method: 'POST', credentials: 'same-origin', body: fd }); }
  catch { throw new Error('Serveur injoignable'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Erreur ' + r.status);
  return j;
}

export async function uploadLogo(file) {
  const fd = new FormData();
  fd.append('file', file);
  let r;
  try { r = await fetch('/api/logo', { method: 'PUT', credentials: 'same-origin', body: fd }); }
  catch { throw new Error('Serveur injoignable'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Erreur ' + r.status);
  return j;
}

export async function putPartnerPhoto(pid, file) {
  const fd = new FormData();
  fd.append('file', file);
  let r;
  try { r = await fetch(`/api/partners/${pid}/photo`, { method: 'PUT', credentials: 'same-origin', body: fd }); }
  catch { throw new Error('Serveur injoignable'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Erreur ' + r.status);
  return j;
}

// Import des membres : contrôle (confirm = false, rien n'est écrit) puis création (confirm = true, même fichier).
export async function importMembers(file, confirm) {
  const fd = new FormData();
  fd.append('file', file);
  if (confirm) fd.append('confirm', '1');
  let r;
  try { r = await fetch('/api/members/import', { method: 'POST', credentials: 'same-origin', body: fd }); }
  catch { throw new Error('Serveur injoignable'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Erreur ' + r.status);
  return j;
}

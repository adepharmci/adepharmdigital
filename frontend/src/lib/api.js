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

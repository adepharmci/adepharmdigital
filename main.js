// ADEPHARM — application Windows (Electron).
// Affiche le site en ligne (Render) dans une fenêtre. Aucune donnée ni aucun identifiant de base n'est stocké sur le PC :
// la base Neon reste derrière le serveur, avec les mêmes comptes et les mêmes rôles qu'en ligne.
const { app, BrowserWindow, Menu, dialog, ipcMain, net, session, shell } = require('electron');
const fs = require('fs');
const path = require('path');

app.setAppUserModelId('org.adepharm.desktop');

let win = null;
let origin = '';
let appUrl = '';
let connecting = false;

// L'adresse vient de app-config.json ; un fichier « config.json » dans %APPDATA%\ADEPHARM peut la remplacer sans reconstruire.
function loadUrl() {
  let url = '';
  try { url = JSON.parse(fs.readFileSync(path.join(__dirname, 'app-config.json'), 'utf8')).url; } catch { /* absent */ }
  try { url = JSON.parse(fs.readFileSync(path.join(app.getPath('userData'), 'config.json'), 'utf8')).url || url; } catch { /* absent */ }
  const u = new URL(String(url || ''));
  const local = u.hostname === 'localhost' || u.hostname === '127.0.0.1';
  if (u.protocol !== 'https:' && !(local && u.protocol === 'http:')) throw new Error('L\'adresse du serveur doit commencer par https://');
  return { appUrl: u.origin + '/', origin: u.origin };
}

function createWindow() {
  win = new BrowserWindow({
    width: 1366, height: 850, minWidth: 960, minHeight: 600,
    show: false, backgroundColor: '#0f172a', title: 'ADEPHARM',
    icon: path.join(__dirname, 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
      devTools: !app.isPackaged,
    },
  });
  win.once('ready-to-show', () => win.show());
  win.on('closed', () => { win = null; });

  const external = (url) => { if (/^https?:\/\//i.test(url)) shell.openExternal(url); };
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(origin + '/')) return { action: 'allow' };
    external(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (e, url) => {
    if (url.startsWith(origin + '/') || url === origin) return;
    if (url.startsWith('file://')) return;   // nos pages internes (attente, hors ligne)
    e.preventDefault();
    external(url);
  });
  // Coupure de connexion en cours d'utilisation : page « hors ligne » avec bouton Réessayer
  win.webContents.on('did-fail-load', (_e, code, _desc, _url, isMainFrame) => {
    if (isMainFrame && code !== -3 && !connecting && win) win.loadFile(path.join(__dirname, 'offline.html'));
  });
}

// Render peut « endormir » un service gratuit : le premier réveil prend parfois une minute.
async function waitServer(timeoutMs = 120000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    if (!win) return false;
    try {
      const r = await net.fetch(origin + '/health', { signal: AbortSignal.timeout(15000), cache: 'no-store' });
      if (r.ok) return true;
    } catch { /* pas encore joignable */ }
    await new Promise((res) => setTimeout(res, 2000));
  }
  return false;
}

async function connect() {
  if (connecting || !win) return;
  connecting = true;
  try {
    await win.loadFile(path.join(__dirname, 'loading.html'));
    const ok = await waitServer();
    if (!win) return;
    if (ok) await win.loadURL(appUrl);
    else await win.loadFile(path.join(__dirname, 'offline.html'));
  } catch {
    if (win) win.loadFile(path.join(__dirname, 'offline.html'));
  } finally {
    connecting = false;
  }
}

ipcMain.handle('app:retry', (ev) => {
  if (!ev.senderFrame || !String(ev.senderFrame.url).endsWith('offline.html')) return false;
  connect();
  return true;
});

function buildMenu() {
  return Menu.buildFromTemplate([
    { label: 'Fichier', submenu: [{ label: 'Quitter', role: 'quit' }] },
    { label: 'Édition', submenu: [
      { role: 'undo', label: 'Annuler' }, { role: 'redo', label: 'Rétablir' }, { type: 'separator' },
      { role: 'cut', label: 'Couper' }, { role: 'copy', label: 'Copier' }, { role: 'paste', label: 'Coller' },
      { role: 'selectAll', label: 'Tout sélectionner' },
    ] },
    { label: 'Affichage', submenu: [
      { label: 'Actualiser', accelerator: 'CmdOrCtrl+R', click: () => { if (win) win.webContents.reload(); } },
      { type: 'separator' },
      { role: 'zoomIn', label: 'Zoom avant' }, { role: 'zoomOut', label: 'Zoom arrière' },
      { role: 'resetZoom', label: 'Taille normale' }, { type: 'separator' },
      { role: 'togglefullscreen', label: 'Plein écran' },
    ] },
    { label: 'Aide', submenu: [
      { label: 'Rechercher une mise à jour…', click: () => checkUpdates(true) },
      { type: 'separator' },
      { label: 'À propos d\'ADEPHARM', click: () => dialog.showMessageBox(win, { type: 'info', title: 'ADEPHARM', message: 'ADEPHARM', detail: 'Version ' + app.getVersion() + '\nServeur : ' + origin }) },
    ] },
  ]);
}

// ---------- mises à jour de l'application (fenêtre) ----------
// Les versions sont publiées sur GitHub Releases (voir LISEZMOI-BUREAU.md). Le site, lui, se met à jour tout seul via Render.
let autoUpdater = null;
let manualCheck = false;
let downloadedShown = false;

function box(opts) {
  const o = { type: 'info', title: 'ADEPHARM', ...opts };
  return win ? dialog.showMessageBox(win, o) : dialog.showMessageBox(o);
}

function checkUpdates(manual) {
  if (!autoUpdater) {
    if (manual) box({ message: 'Les mises à jour ne sont disponibles que dans l\'application installée.' });
    return;
  }
  manualCheck = manual;
  autoUpdater.checkForUpdates().catch(() => { /* l'événement « error » s'en occupe */ });
}

function setupUpdater() {
  if (!app.isPackaged) return;
  try { ({ autoUpdater } = require('electron-updater')); } catch { return; }
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.on('update-available', (info) => {
    if (manualCheck) box({ message: 'Une nouvelle version (' + info.version + ') est disponible.', detail: 'Le téléchargement démarre en arrière-plan.' });
    manualCheck = false;
  });
  autoUpdater.on('update-not-available', () => {
    if (manualCheck) box({ message: 'Vous utilisez déjà la dernière version (' + app.getVersion() + ').' });
    manualCheck = false;
  });
  autoUpdater.on('download-progress', (p) => { if (win) win.setProgressBar(p.percent / 100); });
  autoUpdater.on('update-downloaded', async (info) => {
    if (win) win.setProgressBar(-1);
    if (downloadedShown) return;
    downloadedShown = true;
    const r = await box({
      message: 'La version ' + info.version + ' d\'ADEPHARM est prête.',
      detail: 'Redémarrez l\'application pour l\'installer. Sinon, elle s\'installera à la prochaine fermeture.',
      buttons: ['Redémarrer maintenant', 'Plus tard'], defaultId: 0, cancelId: 1,
    });
    if (r.response === 0) autoUpdater.quitAndInstall();
  });
  autoUpdater.on('error', (e) => {
    if (manualCheck) box({ type: 'error', message: 'Impossible de vérifier les mises à jour.', detail: String((e && e.message) || e) });
    manualCheck = false;
  });
  setTimeout(() => checkUpdates(false), 8000);
  setInterval(() => checkUpdates(false), 4 * 60 * 60 * 1000);
}

async function start() {
  try {
    ({ appUrl, origin } = loadUrl());
  } catch (e) {
    dialog.showErrorBox('ADEPHARM', 'Adresse du serveur invalide.\n' + e.message);
    return app.quit();
  }
  session.defaultSession.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  Menu.setApplicationMenu(buildMenu());
  createWindow();
  connect();
  setupUpdater();
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(start);
  app.on('window-all-closed', () => app.quit());
}

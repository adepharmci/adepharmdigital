const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('adepharmDesktop', { retry: () => ipcRenderer.invoke('app:retry') });

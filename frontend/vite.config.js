import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Le serveur Flask sert le résultat du build dans /static (voir Dockerfile).
export default defineConfig({
  base: '/static/',
  plugins: [react(), tailwindcss()],
  build: { outDir: 'dist', chunkSizeWarningLimit: 1200 },
  // `npm run dev` : l'API Flask tourne sur le port 8000
  server: { proxy: { '/api': 'http://localhost:8000' } },
})

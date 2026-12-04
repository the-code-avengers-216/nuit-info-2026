import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'

// BASE_PATH is set by the deploy pipeline (e.g. /repo/dev/). Built files go to ../dist so the
// existing GitHub Pages workflow publishes them unchanged; the Docker image copies the same folder.
export default defineConfig({
  base: process.env.BASE_PATH ?? './',
  plugins: [react(), tailwindcss()],
  build: {
    outDir: fileURLToPath(new URL('../dist', import.meta.url)),
    emptyOutDir: true,
    chunkSizeWarningLimit: 900,
  },
  server: {
    port: 5173,
    proxy: { '/api': { target: process.env.DOCAGENT_API ?? 'http://127.0.0.1:8000', changeOrigin: true } },
  },
})

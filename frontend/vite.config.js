import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/search': 'http://localhost:8000',
      '/query': 'http://localhost:8000',
      '/dashboard': 'http://localhost:8000',
      '/metrics': 'http://localhost:8000',
      '/library': 'http://localhost:8000',
      '/cache': 'http://localhost:8000',
      '/ingest': 'http://localhost:8000',
      '/upload': 'http://localhost:8000',
    },
  },
})

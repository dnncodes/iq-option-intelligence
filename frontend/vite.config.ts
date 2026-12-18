import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The backend runs on 127.0.0.1:8000. The dev server proxies /api so the
// browser never talks to the backend directly and no credentials reach it.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})

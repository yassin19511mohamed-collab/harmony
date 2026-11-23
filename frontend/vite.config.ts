import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The dev server forwards `/api` to FastAPI so the app can keep using
// same-origin requests (no CORS, no VITE_API_BASE_URL needed). Point it
// elsewhere with HARMONY_API_PROXY when the backend runs on another host.
const apiProxyTarget = process.env.HARMONY_API_PROXY ?? 'http://localhost:8000'

// Dev containers, Codespaces and tunnels reach the dev server through a proxy
// hostname, which Vite rejects by default ("Blocked request. This host is not
// allowed"). Set HARMONY_ALLOWED_HOSTS to restrict the list when serving a dev
// server on a shared network.
const allowedHosts = process.env.HARMONY_ALLOWED_HOSTS
  ?.split(',')
  .map((host) => host.trim())
  .filter(Boolean)

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: true,
    allowedHosts: allowedHosts?.length ? allowedHosts : true,
    proxy: {
      '/api': { target: apiProxyTarget, changeOrigin: true },
    },
  },
})

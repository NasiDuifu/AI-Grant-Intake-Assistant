import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The backend runs on this computer. Vite forwards every /api request to it, so a
// browser on another computer only needs to reach this computer's Vite address.
const apiProxy = { '/api': 'http://127.0.0.1:8000' }

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // cors: false sends no CORS headers, so a page from another address (even another port on
  // this computer) cannot read the answers; NGINX in production sends none either
  server: { proxy: apiProxy, cors: false },
  preview: { proxy: apiProxy, cors: false },
})

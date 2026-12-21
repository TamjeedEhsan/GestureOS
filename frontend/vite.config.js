import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The agent only accepts pages from http://localhost:5173 and http://127.0.0.1:5173 (see backend/server.py).
// strictPort makes Vite stop with an error if 5173 is taken, instead of quietly choosing another port that the agent
// would refuse.
// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true },
  preview: { port: 5173, strictPort: true },
})

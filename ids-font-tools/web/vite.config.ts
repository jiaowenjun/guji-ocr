import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { fontComposePlugin } from './server/fontComposePlugin'
import { fontSearchPlugin } from './server/fontSearchPlugin'
import { fontAutoPlugin } from './server/fontAutoPlugin'

const root = fileURLToPath(new URL('.', import.meta.url))

export default defineConfig({
  plugins: [react(), fontComposePlugin(), fontSearchPlugin(), fontAutoPlugin()],
  server: { port: 5173 },
  build: {
    rollupOptions: {
      input: {
        index: resolve(root, 'index.html'),
        modelPreview: resolve(root, 'model-preview.html'),
        planefPreview: resolve(root, 'planef-preview.html'),
      },
    },
  },
})

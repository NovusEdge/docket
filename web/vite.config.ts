import { readFileSync } from 'node:fs'
import path from 'node:path'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import license from 'rollup-plugin-license'
import { defineConfig } from 'vitest/config'

// rollup-plugin-license lists npm packages only; the self-hosted fonts are not in node_modules.
const fontLicenses = ['next', 'mono'].map(n => readFileSync(path.resolve(import.meta.dirname, `src/fonts/OFL-${n}.txt`), 'utf8'))

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, 'src') } },
  // `npm run dev` proxies the API to a running `docket graph --web --port 7347`.
  server: { proxy: { '/api': 'http://127.0.0.1:7347' } },
  worker: { format: 'es' },
  build: {
    outDir: '../docket/web/dist',
    emptyOutDir: true,
    rollupOptions: {
      plugins: [
        license({
          thirdParty: {
            output: {
              file: path.resolve(import.meta.dirname, '../docket/web/dist/THIRD_PARTY_LICENSES.txt'),
              // Some packages ship CRLF licence texts and the default joins with os.EOL;
              // CI compares this file byte for byte with the committed one.
              template: deps => [...deps.map(d => d.text()), ...fontLicenses].join('\n\n---\n\n').replace(/\r\n?/g, '\n'),
            },
          },
        }),
      ],
    },
  },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
})

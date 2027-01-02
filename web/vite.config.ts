import { readFileSync } from 'node:fs'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import Opening from './src/components/Opening.tsx'

// Emit the loading surface in the document so it does not depend on downloading React first.
const component = (file: string) => readFileSync(new URL('./src/components/' + file, import.meta.url), 'utf8')

export default defineConfig(({ mode }) => ({
  plugins: [
    react(),
    {
      name: 'strataward-startup',
      transformIndexHtml: {
        order: 'pre',
        handler(html) {
          const art = renderToStaticMarkup(createElement(Opening))
          return html.replace('<!-- startup -->', () =>
            [
              '<style>' + component('opening.css') + '</style>',
              '<template id="loading-art">' + art + '</template>',
              '<script>' + component('loading.js') + '</script>',
            ].join('\n'),
          )
        },
      },
    },
  ],
  build: mode === 'trial' ? { assetsInlineLimit: 5000000, outDir: 'dist-trial' } : {},
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/samples': 'http://127.0.0.1:8000',
    },
  },
}))

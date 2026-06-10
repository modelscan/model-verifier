import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  base: '/verify/',
  plugins: [
    {
      name: 'verify-trailing-slash-redirect',
      configureServer(server) {
        server.middlewares.use((req, res, next) => {
          if (req.url === '/verify') {
            res.statusCode = 301
            res.setHeader('Location', '/verify/')
            res.end()
            return
          }
          next()
        })
      },
    },
    react(),
  ],
  server: {
    port: 5173,
    proxy: {
      '/verify/api': 'http://127.0.0.1:7860',
    },
  },
})

import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 开发时的代理：前端写 /api/chat，Vite 转发到 FastAPI 的 /chat
// 好处：浏览器认为请求同源，不会有跨域问题
export default defineConfig({
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        // 框架和 markdown 渲染很少变，单独成块可以利用浏览器缓存
        manualChunks(id: string) {
          if (!id.includes('node_modules')) return
          if (
            id.includes('node_modules/react-markdown') ||
            id.includes('node_modules/remark') ||
            id.includes('node_modules/micromark') ||
            id.includes('node_modules/unified')
          ) {
            return 'markdown'
          }
          if (id.includes('node_modules/react')) return 'react'
        },
      },
    },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        // 把开头的 /api 去掉：/api/chat → /chat
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})

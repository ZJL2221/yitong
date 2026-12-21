import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/tokens.css'
import './index.css'
import App from './App.tsx'
import { applyTheme, cachedTheme, watchSystemTheme } from './theme'
import { applyFontSize, cachedFontSize } from './font'

// 页面加载时就应用缓存的主题与字号，避免先闪一下默认样式
applyTheme(cachedTheme(), false)
applyFontSize(cachedFontSize())
watchSystemTheme()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

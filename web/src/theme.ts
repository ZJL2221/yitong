/** 主题：浅色 / 深色 / 跟随系统。主题值同时缓存到 localStorage，未登录时也能生效。 */

export type Theme = 'light' | 'dark' | 'system'

const CACHE_KEY = 'yitong_theme'

function systemPrefersDark(): boolean {
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

export function applyTheme(theme: Theme, persist = true): void {
  const resolved = theme === 'system' ? (systemPrefersDark() ? 'dark' : 'light') : theme
  document.documentElement.dataset.theme = resolved
  if (persist) {
    localStorage.setItem(CACHE_KEY, theme)
  }
}

export function cachedTheme(): Theme {
  const value = localStorage.getItem(CACHE_KEY)
  return value === 'dark' || value === 'system' ? value : 'light'
}

/** 系统主题变化时，只有当前是「跟随系统」才需要重新应用。 */
export function watchSystemTheme(): () => void {
  const mq = window.matchMedia('(prefers-color-scheme: dark)')
  const handler = () => {
    if (localStorage.getItem(CACHE_KEY) === 'system') {
      applyTheme('system', false)
    }
  }
  mq.addEventListener('change', handler)
  return () => mq.removeEventListener('change', handler)
}

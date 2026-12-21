/** 字号缩放：15px 为 1 倍基准，写入 CSS 变量并缓存到本地。 */

/** 缩放基准：值为 15 时是 1 倍 */
const BASE_FONT_SIZE = 15
export const DEFAULT_FONT_SIZE = 18
export const MIN_FONT_SIZE = 12
export const MAX_FONT_SIZE = 24

const STORAGE_KEY = 'yitong.font_size'

export function applyFontSize(size: number): void {
  const value = Math.min(
    MAX_FONT_SIZE,
    Math.max(MIN_FONT_SIZE, Math.round(size || DEFAULT_FONT_SIZE)),
  )
  document.documentElement.style.setProperty(
    '--font-scale',
    String(value / BASE_FONT_SIZE),
  )
  localStorage.setItem(STORAGE_KEY, String(value))
}

export function cachedFontSize(): number {
  const raw = Number(localStorage.getItem(STORAGE_KEY))
  return Number.isFinite(raw) && raw >= MIN_FONT_SIZE && raw <= MAX_FONT_SIZE
    ? raw
    : DEFAULT_FONT_SIZE
}

/** 供应商预设标识到展示名的映射，模型管理与会话页共用。 */
const LABELS: Record<string, string> = {
  ollama: 'Ollama',
  openai: 'OpenAI',
  deepseek: 'DeepSeek',
  qwen: '通义千问',
  zhipu: '智谱',
  kimi: 'Kimi',
  custom: '自定义供应商',
}

export function providerLabel(key: string): string {
  return LABELS[key] ?? key
}

export function safeExternalUrl(value?: string): string {
  if (!value || /[\s\\]/.test(value)) return ''
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? value : ''
  } catch {
    return ''
  }
}

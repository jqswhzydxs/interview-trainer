export class ApiError extends Error {
  constructor(message: string, public status: number, public code = '', public retryable = false, public details: unknown = {}) {
    super(message)
  }
}
let restoreReadOnly = false
export function setRestoreReadOnly(value: boolean) { restoreReadOnly = value }
export async function api<T>(
  path: string,
  body?: unknown,
  method?: string,
  signal?: AbortSignal,
): Promise<T> {
  const verb = method || (body === undefined ? 'GET' : 'POST')
  if (restoreReadOnly && verb !== 'GET' && path !== '/review/restore/confirm')
    throw new ApiError('完整备份恢复待确认，当前仅可读取。请先确认本次恢复。', 423, 'RESTORE_PENDING')
  const response = await fetch('/api' + path, {
    method: verb,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  })
  if (!response.ok) {
    let message = `请求失败（${response.status}）`
    let code = '', retryable = false, details: unknown = {}
    try {
      const data = await response.json()
      message = typeof data.message === 'string' ? data.message : typeof data.detail === 'string' ? data.detail : message
      code = data.code || ''
      retryable = data.retryable === true
      details = data.details || {}
    } catch {}
    throw new ApiError(message, response.status, code, retryable, details)
  }
  return response.json() as Promise<T>
}

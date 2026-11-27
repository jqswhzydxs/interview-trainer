export const MAX_RESUME_BYTES = 2 * 1024 * 1024

export async function readResume(
  file: File,
): Promise<{ filename: string; content_base64: string }> {
  if (!file.name.endsWith('.md') || /[/\\:\u0000-\u001f]/.test(file.name) || file.name === '.md')
    throw new Error('请选择文件名以 .md 结尾的 Markdown 文件')
  if (file.size > MAX_RESUME_BYTES) throw new Error('Markdown 文件最大 2 MB')
  if (!file.size) throw new Error('Markdown 不能是空文件')
  const bytes = new Uint8Array(await file.arrayBuffer())
  let content: string
  try {
    content = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    throw new Error('只支持 UTF-8 / UTF-8 BOM 编码')
  }
  if (!content.trim()) throw new Error('Markdown 不能是空文件')
  if (content.includes('\0')) throw new Error('Markdown 不能包含 NUL 字符')
  let binary = ''
  for (let i = 0; i < bytes.length; i += 8192)
    binary += String.fromCharCode(...bytes.subarray(i, i + 8192))
  return { filename: file.name, content_base64: btoa(binary) }
}

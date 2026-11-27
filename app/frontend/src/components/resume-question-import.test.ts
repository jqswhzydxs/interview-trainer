import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ResumeQuestionImport from './ResumeQuestionImport.vue'
import { api } from '../api/client'
import { readResume } from '../resume/upload'
import type { QuestionImport, ResumeDetail } from '../resume/types'

vi.mock('../api/client', () => ({ api: vi.fn() }))
vi.mock('../resume/upload', () => ({ readResume: vi.fn() }))
let run: QuestionImport, failConfirm: boolean
const wrappers: ReturnType<typeof mount>[] = []
const current = { id: 'resume-a', display_name: '我的笔记' } as ResumeDetail
function setup(existing = true) {
  const w = mount(ResumeQuestionImport, { props: { current: existing ? current : null, directories: [] } })
  wrappers.push(w)
  return w
}
async function click(w: ReturnType<typeof mount>, name: string) {
  const button = w.findAll('button').find(b => b.text() === name)
  if (!button) throw new Error('Missing button: ' + name)
  await button.trigger('click')
  await flushPromises()
}
async function open(w: ReturnType<typeof mount>) {
  await flushPromises()
  await click(w, '面试题.md · ' + ({ ready: '待核对', failed: '识别失败', parsing: '识别中', imported: '已导入', needs_ai_config: '等待模型配置' }[run.status]))
}
beforeEach(() => {
  run = {
    id: 'draft-a', resume_id: 'resume-a', filename: '面试题.md', content: '# 原文', status: 'ready', progress: 100, error: null,
    items: [
      { id: 'item-a', title: '事务是什么？', answer: '**事务答案**', directory_path: ['Java'], source_start_line: 2, source_end_line: 4, source_excerpt: '### 事务是什么？\n**事务答案**', warnings: [] },
      { id: 'item-b', title: '怎样排查慢查询？', answer: '', directory_path: [], source_start_line: 5, source_end_line: 5, source_excerpt: '怎样排查慢查询？', warnings: ['未识别到可验证的答案，请核对原文'] },
    ],
  }
  failConfirm = false
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  vi.mocked(readResume).mockResolvedValue({ filename: '面试题.md', content_base64: 'dGVzdA==' })
  vi.mocked(api).mockImplementation(async (path, body, method) => {
    if (method === 'DELETE') return { ok: true } as any
    if (path.endsWith('/confirm')) {
      if (failConfirm) throw new Error('保存失败，可重试')
      return { ...current, questions: [] } as any
    }
    if (path.endsWith('/retry')) { run = { ...run, status: 'parsing', error: null }; return structuredClone(run) as any }
    if (path.startsWith('/resume-question-imports?') || path === '/resume-question-imports' && !body) return [run] as any
    return structuredClone(run) as any
  })
})
afterEach(() => { wrappers.splice(0).forEach(w => w.unmount()); vi.useRealTimers(); vi.restoreAllMocks() })

describe('resume question imports', () => {
  it('supports uploading to a new notebook without an existing resume', async () => {
    const w = setup(false)
    await flushPromises()
    expect(w.get('select').element.value).toBe('')
    const input = w.get<HTMLInputElement>('input[type=file]')
    Object.defineProperty(input.element, 'files', { value: [new File(['test'], '面试题.md')] })
    await input.trigger('change')
    await flushPromises()
    expect(api).toHaveBeenCalledWith('/resume-question-imports', { filename: '面试题.md', content_base64: 'dGVzdA==', resume_id: null })
    expect(w.text()).toContain('识别到 2 道题')
  })
  it('shows source evidence and warnings, then submits only selected edited questions', async () => {
    const w = setup()
    await open(w)
    expect(w.text()).toContain('核对上传原文 · 第 2–4 行')
    expect(w.text()).toContain('未识别到可验证的答案')
    await w.get('#import-title-item-a').setValue('我核对后的题目')
    await w.get('#import-answer-item-a').setValue('人工补充答案')
    await w.findAll('input[type=checkbox]')[1]!.setValue(false)
    await click(w, '确认导入 1 道题')
    expect(api).toHaveBeenCalledWith('/resume-question-imports/draft-a/confirm', { items: [{ id: 'item-a', title: '我核对后的题目', answer: '人工补充答案', directory_id: null }] })
    expect(w.emitted('imported')).toHaveLength(1)
  })
  it('requires at least one selected nonblank title and keeps the draft after save errors', async () => {
    const w = setup()
    await open(w)
    await click(w, '全不选')
    expect(w.findAll('button').filter(b => b.text() === '确认导入 0 道题').every(b => b.attributes('disabled') !== undefined)).toBe(true)
    await click(w, '全选')
    await w.get('#import-title-item-a').setValue(' ')
    expect(w.findAll('button').filter(b => b.text() === '确认导入 2 道题')[0]!.attributes('disabled')).toBeDefined()
    await w.get('#import-title-item-a').setValue('事务是什么？')
    failConfirm = true
    await click(w, '确认导入 2 道题')
    expect(w.get('[role=alert]').text()).toContain('保存失败')
    expect(w.findAll('article')).toHaveLength(2)
    expect(w.emitted('imported')).toBeUndefined()
  })
  it('guards unsaved edits and can discard persisted drafts explicitly', async () => {
    const w = setup()
    await open(w)
    vi.mocked(window.confirm).mockReturnValue(false)
    await click(w, '关闭')
    expect(w.emitted('close')).toBeUndefined()
    vi.mocked(window.confirm).mockReturnValue(true)
    await click(w, '丢弃导入草稿')
    expect(api).toHaveBeenCalledWith('/resume-question-imports/draft-a', undefined, 'DELETE')
    expect(w.findAll('article')).toHaveLength(0)
  })
  it('recovers failed parsing through retry and polls to review', async () => {
    vi.useFakeTimers()
    run.status = 'failed'; run.error = '连接失败'
    const w = setup()
    await open(w)
    await click(w, '重试识别')
    expect(w.text()).toContain('正在识别题目与答案')
    run = { ...run, status: 'ready', progress: 100 }
    await vi.advanceTimersByTimeAsync(1200)
    await flushPromises()
    expect(w.findAll('article')).toHaveLength(2)
  })
  it('shows completed imports without adding them again', async () => {
    run.status = 'imported'
    const w = setup()
    await open(w)
    expect(w.text()).toContain('此文件已经导入，不会重复添加')
    expect(w.findAll('button').some(b => b.text().includes('确认导入'))).toBe(false)
  })
})

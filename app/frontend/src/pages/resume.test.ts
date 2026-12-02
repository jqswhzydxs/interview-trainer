import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ResumeQuestionsPage from './ResumeQuestionsPage.vue'
import { api } from '../api/client'
import { readResume, MAX_RESUME_BYTES } from '../resume/upload'
import type { ResumeDetail } from '../resume/types'

vi.mock('../api/client', () => ({ api: vi.fn() }))
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v))
const make = (id = 'a'): ResumeDetail => ({
  id,
  display_name: `简历${id}`,
  filename: `${id}.md`,
  content: '# 商城\n使用事务。',
  sha256: 'abc',
  status: 'completed',
  error: null,
  progress: 100,
  analysis_version: 1,
  prompt_version: 'resume-analysis-v1',
  provider: 'fake',
  model: 'offline',
  warnings: [],
  created_at: '',
  updated_at: '',
  topics: [],
  directories: [
    {
      id: `${id}-d`,
      resume_id: id,
      parent_id: null,
      name: '项目问题',
      origin: 'generated',
      position: 0,
    },
  ],
  questions: [
    {
      id: `${id}-q`,
      resume_id: id,
      directory_id: `${id}-d`,
      source_question_id: 'global-q',
      origin: 'knowledge_base',
      title: '什么是事务？',
      answer: '原文答案',
      source_title_snapshot: '什么是事务？',
      source_answer_snapshot: '原文答案',
      source_metadata_snapshot: {
        file: 'Java.md',
        section_path: '数据库',
        start_line: 3,
        end_line: 4,
        verification: 'current_source',
        bank_version: 'v1',
      },
      match_reason: '项目使用事务',
      resume_evidence: { evidence: '使用事务', start_line: 2, end_line: 2, relation: 'direct' },
      match_method: 'llm_rerank',
      confidence: 0.95,
      user_modified: false,
      user_organized: false,
      position: 0,
      learning_state: { viewed: false, status: '' },
    },
  ],
})
let docs: ResumeDetail[], fail: string, serial: number
const wrappers: ReturnType<typeof mount>[] = []
function setup() {
  const w = mount(ResumeQuestionsPage)
  wrappers.push(w)
  return w
}
function button(w: ReturnType<typeof mount>, name: string) {
  const b = w
    .findAll('button')
    .find((b) => b.text() === name || b.attributes('aria-label') === name)
  if (!b) throw new Error('Missing button: ' + name)
  return b
}
async function click(w: ReturnType<typeof mount>, name: string) {
  await button(w, name).trigger('click')
  await flushPromises()
}
function file(name: string, bytes: Uint8Array) {
  return { name, size: bytes.length, arrayBuffer: async () => bytes.buffer } as File
}

beforeEach(() => {
  docs = [make()]
  fail = ''
  serial = 0
  localStorage.clear()
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  vi.mocked(api).mockImplementation(async (path, body, method) => {
    if (fail && path.includes(fail)) throw new Error('服务暂时不可用')
    const value = body as Record<string, any> | undefined
    if (path === '/resumes' && !body) return clone(docs) as any
    if (path === '/resumes' && body) {
      const d = make('uploaded')
      docs.push(d)
      return clone(d) as any
    }
    const id = path.split('/')[2]
    let doc =
      docs.find((d) => d.id === id) ||
      docs.find((d) => d.id === value?.resume_id) ||
      docs.find((d) => d.questions.some((q) => path.includes(q.id))) ||
      docs.find((d) => d.directories.some((q) => path.includes(q.id)))
    if (!doc) throw new Error('简历不存在')
    if (path.endsWith('/analysis-status')) return clone(doc) as any
    if (path.endsWith('/analyze')) {
      doc.status = 'analyzing'
      doc.progress = 5
    } else if (path.includes('/resume-directories/')) {
      const d = doc.directories.find((d) => path.includes(d.id))!
      if (method === 'DELETE') {
        doc.questions.forEach((q) => {
          if (q.directory_id === d.id) q.directory_id = d.parent_id
        })
        doc.directories = doc.directories.filter((row) => row.id !== d.id)
      } else Object.assign(d, value)
    } else if (path.endsWith('/directories'))
      doc.directories.push({
        id: `new-d-${++serial}`,
        resume_id: doc.id,
        name: value!.name,
        parent_id: value!.parent_id,
        position: 1,
        origin: 'user',
      })
    else if (path.endsWith('/questions'))
      doc.questions.push({
        ...clone(make(doc.id).questions[0]!),
        ...value,
        id: `new-q-${++serial}`,
        origin: 'user',
        source_question_id: null,
        user_modified: true,
      })
    else if (path.includes('/resume-questions/')) {
      const q = doc.questions.find((q) => path.includes(q.id))!
      if (path.endsWith('/restore-source')) {
        q.title = q.source_title_snapshot
        q.answer = q.source_answer_snapshot
        q.user_modified = false
      } else if (method === 'DELETE') doc.questions = doc.questions.filter((row) => row.id !== q.id)
      else Object.assign(q, value, { user_modified: true })
    } else if (method === 'PATCH') doc.display_name = value!.display_name
    return clone(doc) as any
  })
})
afterEach(() => {
  wrappers.splice(0).forEach((w) => w.unmount())
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('resume notebook', () => {
  it('opens knowledge management with the selected private owner only when enabled', async () => {
    const w = setup(); await flushPromises()
    expect(w.findAll('button').some(button => button.text() === '私有知识关系')).toBe(false)
    await w.setProps({ knowledgeEnabled: true })
    await click(w, '私有知识关系')
    expect(w.emitted('knowledge')).toEqual([['a']])
    expect(vi.mocked(api).mock.calls.some(([path]) => path.startsWith('/knowledge'))).toBe(false)
  })
  it('uses a collapsible directory tree with descendant counts and local question links', async () => {
    const doc = docs[0]!
    doc.directories.push(
      { ...doc.directories[0]!, id: 'child', parent_id: 'a-d', name: '事务专题', position: 1 },
      { ...doc.directories[0]!, id: 'empty', name: '待整理', position: 2 },
    )
    doc.questions.push(
      {
        ...clone(doc.questions[0]!),
        id: 'child-q',
        directory_id: 'child',
        title: '事务隔离级别？',
      },
      { ...clone(doc.questions[0]!), id: 'loose-q', directory_id: null, title: '未分类追问' },
    )
    const w = setup()
    await flushPromises()
    const catalog = w.get('#resume-directory-panel')
    expect(catalog.get('.catalog-heading').text()).toContain('3 题')
    expect(catalog.get('[data-node-id="a-d"] .branch-count').text()).toBe('2')
    expect(catalog.get('[data-node-id="empty"] .branch-count').text()).toBe('0')
    await click(w, '事务专题')
    expect(w.findAll('.resume-question h3').map((h) => h.text())).toEqual(['事务隔离级别？'])
    expect(catalog.get('[data-node-id="a-d"] > details').attributes('open')).toBeDefined()
    await catalog.get('[data-node-id="uncategorized"] .catalog-question').trigger('click')
    await flushPromises()
    expect(w.findAll('.resume-question h3').map((h) => h.text())).toEqual(['未分类追问'])
    expect(w.emitted('open')).toBeUndefined()
    await click(w, '全部题目')
    expect(w.findAll('.resume-question')).toHaveLength(3)
  })

  it('keeps directory and search navigation disabled until a question draft is closed', async () => {
    const w = setup()
    await flushPromises()
    await click(w, '编辑题目')
    expect(w.findAll('#resume-directory-panel .catalog-tree button').length).toBeGreaterThan(0)
    expect(
      w
        .findAll('#resume-directory-panel .catalog-tree nav button')
        .every((b) => b.attributes('disabled') !== undefined),
    ).toBe(true)
    expect(w.get('#resume-search').attributes('disabled')).toBeDefined()
    await click(w, '取消编辑')
    await click(w, '未分类')
    expect(w.findAll('.resume-question')).toHaveLength(0)
    await click(w, '全部题目')
    expect(w.findAll('.resume-question')).toHaveLength(1)
  })

  it('shows an empty state and Markdown-only upload control', async () => {
    docs = []
    const w = setup()
    await flushPromises()
    expect(w.text()).toContain('暂无简历笔记')
    expect(w.text()).not.toContain('查看内置简历索引')
    expect(w.get('input[type=file]').attributes('accept')).toBe('.md,text/markdown')
    expect(w.text()).toContain('最大 2 MB')
  })
  it('validates extension, size, empty content and UTF-8 before uploading', async () => {
    await expect(readResume(file('a.txt', new Uint8Array([65])))).rejects.toThrow('.md')
    await expect(readResume(file('../a.md', new Uint8Array([65])))).rejects.toThrow('.md')
    await expect(readResume(file('a.md', new Uint8Array(MAX_RESUME_BYTES + 1)))).rejects.toThrow(
      '2 MB',
    )
    await expect(readResume(file('a.md', new Uint8Array()))).rejects.toThrow('空文件')
    await expect(readResume(file('a.md', new Uint8Array([255])))).rejects.toThrow('UTF-8')
    await expect(readResume(file('a.md', new Uint8Array([65, 0])))).rejects.toThrow('NUL')
    expect(await readResume(file('a.md', new Uint8Array([239, 187, 191, 65])))).toEqual({
      filename: 'a.md',
      content_base64: '77u/QQ==',
    })
  })
  it('shows upload validation failures without creating a document', async () => {
    const w = setup()
    await flushPromises()
    const input = w.get('input[type=file]')
    Object.defineProperty(input.element, 'files', { value: [file('a.txt', new Uint8Array([65]))] })
    await input.trigger('change')
    await flushPromises()
    expect(w.get('[role=alert]').text()).toContain('.md')
    expect(vi.mocked(api).mock.calls.filter(([p, b]) => p === '/resumes' && b)).toHaveLength(0)
  })
  it('polls persisted analysis state and loads completed questions', async () => {
    vi.useFakeTimers()
    docs[0]!.status = 'retrieving'
    docs[0]!.progress = 60
    const w = setup()
    await flushPromises()
    expect(w.text()).toContain('检索知识库并重排 · 60%')
    docs[0]!.status = 'completed'
    docs[0]!.progress = 100
    await vi.advanceTimersByTimeAsync(1300)
    await flushPromises()
    expect(w.find('progress').exists()).toBe(false)
    expect(w.text()).toContain('什么是事务？')
  })
  it('keeps originals accessible when AI needs configuration', async () => {
    docs[0]!.status = 'needs_ai_config'
    docs[0]!.error = '模型未配置，请设置 LLM_API_KEY'
    const w = setup()
    await flushPromises()
    expect(w.text()).toContain('模型未配置')
    expect(w.text()).toContain('查看简历原文')
    expect(w.findAll('button').filter((b) => b.text() === '重新分析')).toHaveLength(2)
  })
  it('switches resumes without mixing private questions', async () => {
    const b = make('b')
    b.questions[0]!.title = '另一份简历的问题'
    docs.push(b)
    const w = setup()
    await flushPromises()
    await w.get('#resume-select').setValue('b')
    await flushPromises()
    expect(w.text()).toContain('另一份简历的问题')
    expect(w.get('.resume-question h3').text()).toBe('另一份简历的问题')
    expect(w.get('.resume-question').attributes('data-resume-question-id')).toBe('b-q')
    expect(localStorage.getItem('resume-notebook:selected')).toBe('b')
  })
  it('creates, renames and safely deletes a directory', async () => {
    const w = setup()
    await flushPromises()
    await click(w, '新建根目录')
    await w.get('#directory-name').setValue('复盘')
    await w
      .get('#directory-name')
      .element.closest('form')!
      .dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(w.text()).toContain('复盘')
    await click(w, '复盘')
    await click(w, '重命名或移动目录')
    await w.get('#directory-name').setValue('新目录')
    await w
      .get('#directory-name')
      .element.closest('form')!
      .dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(w.text()).toContain('新目录')
    await click(w, '删除目录')
    expect(w.text()).not.toContain('新目录')
    expect(
      vi
        .mocked(api)
        .mock.calls.some(([p, , m]) => p.includes('strategy=move_to_parent') && m === 'DELETE'),
    ).toBe(true)
  })
  it('adds a private question and edits Markdown with a safe preview', async () => {
    const w = setup()
    await flushPromises()
    await click(w, '新增自定义题目')
    const form = w.get('.resume-editor')
    await form.get('input').setValue('自定义追问')
    await form.get('textarea').setValue('# 手工答案\n<script>evil()</script>')
    await click(w, '预览答案')
    expect(w.get('.resume-preview').text()).toContain('手工答案')
    expect(w.find('script').exists()).toBe(false)
    await form.trigger('submit')
    await flushPromises()
    expect(w.text()).toContain('自定义追问')
    expect(w.text()).toContain('保存成功')
    const card = w.findAll('.resume-question').find((c) => c.text().includes('自定义追问'))!
    await card
      .findAll('button')
      .find((b) => b.text() === '编辑题目')!
      .trigger('click')
    await card.get('textarea').setValue('修改后的答案')
    await card.get('form').trigger('submit')
    await flushPromises()
    expect(card.text()).toContain('修改后的答案')
  })
  it('restores only the notebook copy from its original source', async () => {
    docs[0]!.questions[0]!.answer = '已修改'
    docs[0]!.questions[0]!.user_modified = true
    const w = setup()
    await flushPromises()
    await click(w, '恢复知识库原文')
    expect(docs[0]!.questions[0]!.answer).toBe('原文答案')
    expect(w.text()).toContain('恢复原文成功')
    expect(w.text()).toContain('Java.md')
    expect(w.text()).toContain('简历直接涉及')
  })
  it('keeps an editor draft on a failed save and reports the API failure', async () => {
    const w = setup()
    await flushPromises()
    await click(w, '编辑题目')
    await w.get('textarea').setValue('不要丢失这份编辑')
    fail = '/resume-questions/'
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(w.get('[role=alert]').text()).toContain('保存失败：服务暂时不可用')
    expect((w.get('textarea').element as HTMLTextAreaElement).value).toBe('不要丢失这份编辑')
  })
  it('requires discarding a draft before switching and can open the global source', async () => {
    docs.push(make('b'))
    const w = setup()
    await flushPromises()
    await click(w, '编辑题目')
    vi.mocked(window.confirm).mockReturnValue(false)
    await w.get('#resume-select').setValue('b')
    await flushPromises()
    expect(w.find('textarea').exists()).toBe(true)
    vi.mocked(window.confirm).mockReturnValue(true)
    await click(w, '取消编辑')
    await click(w, '打开全局题目')
    expect(w.emitted('open')).toEqual([['global-q']])
  })
  it('shows load failures and offers a retry', async () => {
    fail = '/resumes'
    const w = setup()
    await flushPromises()
    expect(w.get('[role=alert]').text()).toContain('加载失败')
    fail = ''
    await click(w, '重新加载')
    expect(w.text()).toContain('什么是事务？')
  })
})

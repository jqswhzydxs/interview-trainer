import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import ImportItemEditor from './ImportItemEditor.vue'
import AIImportPanel from './AIImportPanel.vue'
import AlgorithmAnswer from '../AlgorithmAnswer.vue'
import QuestionCard from '../QuestionCard.vue'
import MarkdownContent from '../MarkdownContent.vue'
import { safeExternalUrl } from '../../utils/links'
import type { DraftData, DraftItem, ImportRun } from '../../imports/types'
import type { QuestionDetail } from '../../types'

const data: DraftData = {
  local_id: 'a',
  type: 'algorithm',
  title: '42. 接雨水',
  scenario: '',
  answer: '',
  approach: '双指针。',
  complexity: 'O(n)',
  problem_number: '42',
  problem_url: 'https://leetcode.cn/problems/trapping-rain-water/',
  solution_url: 'https://solution.test/a',
  video_url: 'https://video.test/a',
  notes: '',
  project_name: '',
  module: '双指针',
  codes: [
    { language: 'python', content: 'return sum(water)', source: 'source' },
    { language: 'java', content: 'return water;', source: 'ai_generated' },
  ],
  directory_paths: [['算法题', '双指针']],
  source_start_line: 2,
  source_end_line: 4,
  source_excerpt: 'original',
  confidence: 0.98,
  warnings: ['代码需要审核'],
  field_sources: { approach: 'source', complexity: 'source', answer: 'missing' },
}
const item: DraftItem = {
  id: 'i',
  data,
  status: 'pending',
  resolution: {},
  generated_confirmed: false,
  warnings_confirmed: false,
  candidates: [{ question_uid: 'q', title: '接雨水（旧题）', score: 0.98, exact_url: true }],
  draft_duplicates: ['j'],
  blockers: ['AI 生成内容未经确认'],
}
const run: ImportRun = {
  id: 'r',
  document_id: 'd',
  filename: '算法.md',
  status: 'reviewing',
  revision: 2,
  content: '# 算法\n[42. 接雨水]\n思路\n代码',
  allow_generation: false,
  progress: 100,
  sha256: 'abc',
  base_version: 'old',
  items: [item],
  summary: { total: 1, accepted: 0, blocking: 1, can_publish: false },
}
const question = {
  id: 'q',
  title: data.title,
  kind: 'algorithm',
  details: data,
  module: 'algo',
  frequency: 'unrated',
  sources: [],
  topics: [],
  primary_source: 0,
  progress: { viewed: false, status: '' },
  review: {
    count: 0,
    nextDate: null,
    lastDate: null,
    firstDate: null,
    stage: 0,
    due: false,
    overdueDays: 0,
    checkedToday: false,
    forgottenToday: false,
    kinds: {},
  },
} as QuestionDetail
const card = (q = question) =>
  mount(QuestionCard, { props: { question: q, show: true, busy: false, module: '算法', index: 0 } })
const wrappers: ReturnType<typeof mount>[] = []
afterEach(() => {
  wrappers.splice(0).forEach((w) => w.unmount())
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('algorithm study cards', () => {
  it('uses the real problem URL, new tab and safe rel on its title', () => {
    const wrapper = card()
    const link = wrapper.get('h2 a')
    expect(link.attributes('href')).toBe(data.problem_url)
    expect(link.attributes('target')).toBe('_blank')
    expect(link.attributes('rel')).toBe('noopener noreferrer')
    expect(wrapper.text()).toContain('算法题 / 双指针')
  })
  it.each([
    '',
    'javascript:alert(1)',
    'data:text/html,test',
    'file:///a',
    'https://user:pass@example.com',
  ])('does not fabricate an unsafe or absent title URL: %s', (url) => {
    const wrapper = card({ ...question, details: { ...data, problem_url: url } })
    expect(wrapper.find('h2 a').exists()).toBe(false)
    expect(wrapper.get('h2').text()).toBe('42. 接雨水')
  })
  it('expands language-labelled code as escaped text with origin labels', () => {
    const wrapper = mount(AlgorithmAnswer, {
      props: {
        details: {
          ...data,
          codes: [{ language: 'html', content: '<script>evil()</script>', source: 'ai_generated' }],
        },
        show: true,
        busy: false,
      },
    })
    expect(wrapper.get('pre code').text()).toBe('<script>evil()</script>')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.text()).toContain('html · AI 生成，待审核')
    expect(wrapper.text()).toContain('复杂度分析')
    expect(wrapper.findAll('a').every((a) => a.attributes('rel') === 'noopener noreferrer')).toBe(
      true,
    )
  })
  it('hides solutions until expanded and emits a learning answer event', async () => {
    const wrapper = mount(AlgorithmAnswer, { props: { details: data, show: false, busy: false } })
    expect(wrapper.find('pre').exists()).toBe(false)
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('toggle')).toHaveLength(1)
  })
  it('shows missing content explicitly and skips unsafe external entries', () => {
    const wrapper = mount(AlgorithmAnswer, {
      props: { details: { solution_url: 'javascript:evil()' }, show: true, busy: false },
    })
    expect(wrapper.text()).toContain('原文未提供')
    expect(wrapper.find('a').exists()).toBe(false)
  })
  it('displays project scenario before the question and keeps answer expansion', () => {
    const wrapper = card({
      ...question,
      kind: 'project_scenario',
      details: { ...data, scenario: '医院按月分表。' },
    })
    expect(wrapper.get('.scenario-background').text()).toBe('医院按月分表。')
    expect(wrapper.find('.answer-toggle').text()).toContain('参考答案')
  })
  it('allows only http/https even inside rendered Markdown', () => {
    expect(safeExternalUrl('//example.com')).toBe('')
    const wrapper = mount(MarkdownContent, {
      props: {
        content: '[mail](mailto:example@example.com) [relative](/x) [safe](https://example.com)',
      },
    })
    expect(wrapper.findAll('a[href]')).toHaveLength(1)
  })
})


describe('import review editor', () => {
  it('accepts with one click and only sends the changed review fields', async () => {
    const wrapper = mount(ImportItemEditor, { props: { item, busy: false } })
    expect(wrapper.findAll('textarea[aria-label="解答"]')).toHaveLength(1)
    expect((wrapper.get('input[aria-label="题目名称"]').element as HTMLInputElement).value).toBe(
      '42. 接雨水',
    )
    expect(wrapper.find('select[aria-label="重复候选"]').exists()).toBe(true)
    expect(wrapper.findAll('input[type="checkbox"]')).toHaveLength(0)
    await wrapper.get('input[aria-label="模块"]').setValue('单调栈')
    await wrapper.get('textarea[aria-label="解答"]').setValue('维护左右最高柱。')
    await wrapper.get('textarea[aria-label="展示目录"]').setValue('算法题 / 单调栈\n算法题 / 双指针')
    await wrapper
      .findAll('button')
      .find((b) => b.text() === '确认并接受')!
      .trigger('click')
    expect(wrapper.emitted('save')?.[0]).toEqual([
      {
        fields: {
          module: '单调栈',
          answer: '维护左右最高柱。',
          directory_paths: [
            ['算法题', '单调栈'],
            ['算法题', '双指针'],
          ],
        },
        status: 'accepted',
        resolution: { action: 'same', question_uid: 'q' },
      },
    ])
  })
  it('preselects the only exact URL candidate and blocks a new identity', async () => {
    const wrapper = mount(ImportItemEditor, { props: { item, busy: false } })
    expect((wrapper.get('select[aria-label="重复候选"]').element as HTMLSelectElement).value).toBe(
      'q',
    )
    expect(wrapper.text()).toContain('必须合并到该题')
    await wrapper.get('select[aria-label="重复候选"]').setValue('')
    const accept = wrapper.findAll('button').find((b) => b.text() === '确认并接受')!
    expect(accept.attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('请先在上方选择这道题对应的已有题目')
  })
  it('locks a published draft', async () => {
    const wrapper = mount(ImportItemEditor, { props: { item, busy: false, readonly: true } })
    expect(wrapper.get('fieldset').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('原文未提供')
    expect(wrapper.text()).toContain('AI 生成内容未经确认')
  })
})

function panelFetch(configured: boolean, value = run) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    let payload: unknown = {}
    if (url.endsWith('/ai/status')) payload = { configured }
    else if (url.endsWith('/imports/documents'))
      payload = { registered: [{ key: 'java', name: 'Java.md' }], uploaded: [] }
    else if (url.endsWith('/imports')) payload = [value]
    else if (url.endsWith('/imports/r/preview'))
      payload = { ...value, preview: null, summary: { ...value.summary, plan_checked: true } }
    else if (url.endsWith('/imports/r')) payload = value
    else if (url.endsWith('/items/batch'))
      payload = { ...value, revision: 4, items: [{ ...item, status: 'accepted', blockers: [] }] }
    else if (url.includes('/items/i') && init?.method === 'PATCH')
      payload = { ...value, revision: 3, items: [{ ...item, status: 'accepted', blockers: [] }] }
    return { ok: true, json: async () => structuredClone(payload) }
  })
}
describe('AI import review queue', () => {
  it('shows a completed publication with its version and accepted questions instead of disabled publish controls', async () => {
    const published: ImportRun = {
      ...run,
      status: 'published',
      target_version: 'ai-published-version',
      items: [{ ...item, status: 'accepted', blockers: [] }],
      summary: { total: 1, accepted: 1, blocking: 0, can_publish: true, plan_checked: false },
    }
    const fetch = panelFetch(true, published)
    vi.stubGlobal('fetch', fetch)
    const wrapper = mount(AIImportPanel, { global: { plugins: [createPinia()] } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(wrapper.get('.import-publish h3').text()).toBe('发布结果')
    expect(wrapper.get('.import-publish [role="status"]').text()).toContain('已发布成功')
    expect(wrapper.get('.import-publish [role="status"]').text()).toContain('ai-published-version')
    expect(wrapper.findAll('.import-publish button')).toHaveLength(0)
    expect(wrapper.find('.import-publish input[type="checkbox"]').exists()).toBe(false)
    expect((wrapper.get('select[aria-label="审核状态筛选"]').element as HTMLSelectElement).value).toBe('accepted')
    expect(wrapper.findAll('.import-row')).toHaveLength(1)
    expect(fetch.mock.calls.some(([url]) => String(url).endsWith('/publish'))).toBe(false)
  })

  it('requires the final confirmation checkbox for a ready unpublished draft', async () => {
    vi.stubGlobal('fetch', panelFetch(true, {
      ...run,
      status: 'ready',
      items: [{ ...item, status: 'accepted', blockers: [] }],
      summary: { total: 1, accepted: 1, blocking: 0, can_publish: true },
    }))
    const wrapper = mount(AIImportPanel, { global: { plugins: [createPinia()] } })
    wrappers.push(wrapper)
    await flushPromises()
    const publish = wrapper.findAll('button').find(button => button.text() === '确认发布')!
    expect(publish.attributes('disabled')).toBeDefined()
    await wrapper.get('.import-publish input[type="checkbox"]').setValue(true)
    expect(publish.attributes('disabled')).toBeUndefined()
    expect(wrapper.findAll('button').some(button => button.text() === '生成发布预览')).toBe(true)
  })

  it('shows configuration guidance without exposing credentials and disables parsing', async () => {
    vi.stubGlobal('fetch', panelFetch(false))
    const wrapper = mount(AIImportPanel, { global: { plugins: [createPinia()] } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(wrapper.text()).toContain('未配置')
    expect(wrapper.find('.import-create').attributes('disabled')).toBeDefined()
    expect(wrapper.html()).not.toContain('sk-')
  })
  it('lists drafts as a queue and only builds the editor for the opened item', async () => {
    vi.stubGlobal('fetch', panelFetch(true))
    const wrapper = mount(AIImportPanel, { global: { plugins: [createPinia()] } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(wrapper.findAll('.import-row')).toHaveLength(1)
    expect(wrapper.get('.import-row-title').text()).toBe('42. 接雨水')
    expect(wrapper.find('.import-detail').exists()).toBe(false)
    const publish = wrapper.findAll('button').find((b) => b.text() === '确认发布')!
    expect(publish.attributes('disabled')).toBeDefined()
    await wrapper.get('.import-row-title').trigger('click')
    expect(wrapper.find('.import-detail textarea[aria-label="解答"]').exists()).toBe(true)
  })
  it('saves a decision with one PATCH and no plan preview request', async () => {
    const fetch = panelFetch(true)
    vi.stubGlobal('fetch', fetch)
    const wrapper = mount(AIImportPanel, { global: { plugins: [createPinia()] } })
    wrappers.push(wrapper)
    await flushPromises()
    await wrapper.get('.import-row-title').trigger('click')
    await wrapper.get('input[aria-label="模块"]').setValue('单调栈')
    await wrapper
      .findAll('button')
      .find((b) => b.text() === '确认并接受')!
      .trigger('click')
    await flushPromises()
    const patch = fetch.mock.calls.find(([, init]) => init?.method === 'PATCH')!
    expect(JSON.parse(patch[1]!.body as string)).toMatchObject({
      revision: 2,
      status: 'accepted',
      fields: { module: '单调栈' },
      confirm_generated: true,
      acknowledge_warnings: true,
      resolution: { action: 'same', question_uid: 'q' },
    })
    expect(fetch.mock.calls.some(([url]) => String(url).endsWith('/preview'))).toBe(false)
  })
  it('confirms a page of selected drafts with a single batch request', async () => {
    const fetch = panelFetch(true)
    vi.stubGlobal('fetch', fetch)
    const wrapper = mount(AIImportPanel, { global: { plugins: [createPinia()] } })
    wrappers.push(wrapper)
    await flushPromises()
    await wrapper.get('input[aria-label="全选本页"]').setValue(true)
    expect(wrapper.text()).toContain('已选择 1 条')
    await wrapper
      .findAll('button')
      .find((b) => b.text() === '批量确认 1 条')!
      .trigger('click')
    await flushPromises()
    const calls = fetch.mock.calls.filter(([url]) => String(url).endsWith('/items/batch'))
    expect(calls).toHaveLength(1)
    expect(JSON.parse(calls[0]![1]!.body as string)).toMatchObject({
      item_ids: ['i'],
      min_confidence: 0,
      status: 'accepted',
    })
  })
  it('explains why a batch confirm left drafts unprocessed', async () => {
    const fetch = vi.fn(async (url: string, init?: RequestInit) => {
      let payload: unknown = {}
      if (url.endsWith('/ai/status')) payload = { configured: true }
      else if (url.endsWith('/imports/documents'))
        payload = { registered: [{ key: 'java', name: 'Java.md' }], uploaded: [] }
      else if (url.endsWith('/imports')) payload = [run]
      else if (url.endsWith('/items/batch') && init?.method === 'POST')
        payload = {
          ...run,
          revision: 4,
          summary: {
            ...run.summary,
            batch: { requested: 1, accepted: 0, excluded: 0, blocked: { 重复候选需要人工决定: 1 } },
          },
        }
      else if (url.endsWith('/imports/r')) payload = run
      return { ok: true, json: async () => structuredClone(payload) }
    })
    vi.stubGlobal('fetch', fetch)
    const wrapper = mount(AIImportPanel, { global: { plugins: [createPinia()] } })
    wrappers.push(wrapper)
    await flushPromises()
    await wrapper.get('input[aria-label="全选本页"]').setValue(true)
    await wrapper
      .findAll('button')
      .find((b) => b.text() === '批量确认 1 条')!
      .trigger('click')
    await flushPromises()
    const status = wrapper
      .findAll('[role="status"]')
      .map((n) => n.text())
      .join('|')
    expect(status).toContain('所选 1 条都还需要处理')
    expect(status).toContain('重复候选需要人工决定')
  })
  it('accepts one row with a single click and opens detail when identity is unclear', async () => {
    let blocked = false
    const fetch = vi.fn(async (url: string, init?: RequestInit) => {
      let payload: unknown = {}
      if (url.endsWith('/ai/status')) payload = { configured: true }
      else if (url.endsWith('/imports/documents'))
        payload = { registered: [{ key: 'java', name: 'Java.md' }], uploaded: [] }
      else if (url.endsWith('/imports')) payload = [run]
      else if (url.endsWith('/items/batch') && init?.method === 'POST')
        payload = {
          ...run,
          revision: 4,
          summary: {
            ...run.summary,
            batch: blocked
              ? { requested: 1, accepted: 0, excluded: 0, blocked: { 重复候选需要人工决定: 1 } }
              : { requested: 1, accepted: 1, excluded: 0, blocked: {} },
          },
        }
      else if (url.endsWith('/imports/r')) payload = run
      return { ok: true, json: async () => structuredClone(payload) }
    })
    vi.stubGlobal('fetch', fetch)
    const wrapper = mount(AIImportPanel, { global: { plugins: [createPinia()] } })
    wrappers.push(wrapper)
    await flushPromises()
    await wrapper.get('button[aria-label="确认 42. 接雨水"]').trigger('click')
    await flushPromises()
    const calls = fetch.mock.calls.filter(([url]) => String(url).endsWith('/items/batch'))
    expect(calls).toHaveLength(1)
    expect(JSON.parse(calls[0]![1]!.body as string)).toMatchObject({
      item_ids: ['i'],
      status: 'accepted',
    })
    expect(wrapper.find('.import-detail').exists()).toBe(false)

    blocked = true
    await wrapper.get('button[aria-label="确认 42. 接雨水"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('.import-detail textarea[aria-label="解答"]').exists()).toBe(true)
    const status = wrapper
      .findAll('[role="status"]')
      .map((n) => n.text())
      .join('|')
    expect(status).toContain('重复候选需要人工决定')
  })
})

import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import MarkdownContent from './MarkdownContent.vue'
import CheckinPanel from './CheckinPanel.vue'
import MasteryActions from './MasteryActions.vue'
import AnswerViewer from './AnswerViewer.vue'
import StudyModeSwitcher from './StudyModeSwitcher.vue'
import CatalogTree from './CatalogTree.vue'
import type { ReviewSummary } from '../types'
const summary: ReviewSummary = {
  count: 1,
  nextDate: '2026-11-24',
  lastDate: '2026-11-23',
  firstDate: '2026-11-23',
  stage: 0,
  due: false,
  overdueDays: 0,
  checkedToday: false,
  forgottenToday: false,
  kinds: {},
}
describe('safe original Markdown', () => {
  it('renders headings, nested lists, emphasis, inline code, full code and wide tables', () => {
    const wrapper = mount(MarkdownContent, {
      props: {
        content:
          '# 标题\n\n段落 **重点** `inline`\n\n1. 第一层\n   - 第二层\n\n```java\nSystem.out.println("long code");\n```\n\n|字段|值|\n|---|---|\n|a|b|',
      },
    })
    expect(wrapper.find('h1').text()).toBe('标题')
    expect(wrapper.find('ol ul li').text()).toBe('第二层')
    expect(wrapper.find('strong').text()).toBe('重点')
    expect(wrapper.find('.code-block pre code').text()).toContain('System.out')
    expect(wrapper.find('.table-scroll table td').text()).toBe('a')
    expect(wrapper.find('button[data-copy]').text()).toBe('复制代码')
  })
  it('blocks scripts, dangerous URLs, raw images and all automatic external media', () => {
    const wrapper = mount(MarkdownContent, {
      props: {
        content:
          '<script>window.PWNED=1</script><img src="https://evil.test/track" onerror="alert(1)"><iframe src="https://evil.test"></iframe>\n\n[危险](javascript:alert(1))\n\n![插图](https://evil.test/a.png)',
      },
    })
    expect(wrapper.find('script,img,iframe').exists()).toBe(false)
    expect(wrapper.html()).not.toContain('javascript:')
    expect(wrapper.html()).not.toContain('onerror')
    expect(wrapper.text()).toContain('原文插图')
  })
  it('copies only its own code block', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const wrapper = mount(MarkdownContent, {
      props: { content: '```js\nfirst();\n```\n\n```js\nsecond();\n```' },
    })
    await wrapper.findAll('button[data-copy]')[1]!.trigger('click')
    expect(writeText).toHaveBeenCalledWith('second();\n')
  })
})
describe('independent learning states and navigation', () => {
  it('viewing answer does not emit checkin or mastery', async () => {
    const wrapper = mount(AnswerViewer, { props: { show: false, source: undefined, busy: false } })
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('toggle')).toHaveLength(1)
    expect(wrapper.emitted('review')).toBeUndefined()
    expect(wrapper.text()).toContain('查看完整参考答案')
  })
  it('checkin disables duplicate action and exposes undo and forgetting', async () => {
    const wrapper = mount(CheckinPanel, {
      props: { review: { ...summary, checkedToday: true }, busy: false },
    })
    expect(wrapper.find('.primary').attributes('disabled')).toBeDefined()
    await wrapper.findAll('button')[1]!.trigger('click')
    expect(wrapper.emitted('action')?.[0]).toEqual(['undo-checkin'])
  })
  it('mastery toggles independently', async () => {
    const wrapper = mount(MasteryActions, { props: { status: 'mastered', busy: false } })
    await wrapper.findAll('button')[1]!.trigger('click')
    expect(wrapper.emitted('change')?.[0]).toEqual(['clear'])
  })
  it('announces selected study mode accessibly', async () => {
    const wrapper = mount(StudyModeSwitcher, { props: { mode: 'sequential' } })
    expect(wrapper.findAll('button')[0]!.attributes('aria-pressed')).toBe('true')
    await wrapper.findAll('button')[1]!.trigger('click')
    expect(wrapper.emitted('change')?.[0]).toEqual(['random'])
  })
  it('changing mode does not submit a surrounding editor form', () => {
    const form = document.createElement('form')
    const host = document.createElement('div')
    form.append(host)
    document.body.append(form)
    const submit = vi.fn((event: Event) => event.preventDefault())
    form.addEventListener('submit', submit)
    const wrapper = mount(StudyModeSwitcher, { props: { mode: 'sequential' }, attachTo: host })
    try {
      wrapper.findAll('button')[1]!.element.click()
      expect(wrapper.emitted('change')?.[0]).toEqual(['random'])
      expect(submit).not.toHaveBeenCalled()
    } finally {
      wrapper.unmount()
      form.remove()
    }
  })
  it('catalog emits chosen node and keeps unique parent count supplied by service', async () => {
    const wrapper = mount(CatalogTree, {
      props: {
        nodes: [
          { id: 'module:java', name: 'Java', ids: ['q-one', 'q-two'], kind: 'node', children: [] },
        ],
        selected: '',
        current: null,
        total: 2,
        questions: [],
      },
      global: { plugins: [createPinia()] },
    })
    await wrapper.find('summary button').trigger('click')
    expect(wrapper.emitted('choose')?.[0]?.[0]).toMatchObject({ id: 'module:java' })
    expect(wrapper.find('.branch-count').text()).toBe('2')
  })
})

import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import CatalogTree from './CatalogTree.vue'
import { useCatalogStore } from '../stores/catalog'

const nodes = [
  {
    id: 'project',
    name: '项目',
    kind: 'node' as const,
    ids: ['local-a', 'local-b'],
    children: [
      { id: 'topic', name: '事务', kind: 'node' as const, ids: ['local-b'], children: [] },
    ],
  },
]
const questions = [
  { id: 'local-a', title: '项目追问', progress: { viewed: false, status: '' as const } },
  { id: 'local-b', title: '事务追问', progress: { viewed: true, status: 'mastered' as const } },
]

function setup(disabled = false) {
  const pinia = createPinia()
  setActivePinia(pinia)
  // A directory must render its supplied notebook, even if the global store has other data.
  useCatalogStore().data.questions = [
    { id: 'local-b', title: '全局题目', module: '', frequency: '' },
  ]
  return mount(CatalogTree, {
    props: { nodes, questions, selected: 'topic', current: 'local-b', total: 2, disabled },
    global: { plugins: [pinia] },
  })
}

describe('shared catalog', () => {
  it('renders local titles and learning counts without reading the global bank', () => {
    const w = setup()
    expect(
      w
        .findAll('.catalog-question')
        .map((b) => b.text())
        .sort(),
    ).toEqual(['事务追问', '项目追问'])
    expect(w.get('[data-node-id="project"] > details > summary button').attributes('title')).toBe(
      '已看 1 · 掌握 1',
    )
    expect(w.findAll('.branch-count').map((b) => b.text())).toEqual(['2', '1'])
    expect(w.get('.catalog-question.selected').text()).toBe('事务追问')
    expect(w.findAll('details[open]')).toHaveLength(2)
    w.unmount()
  })

  it('blocks scope changes and question navigation while an editor holds a draft', async () => {
    const w = setup(true)
    for (const button of w.findAll('button')) await button.trigger('click')
    expect(w.emitted('choose')).toBeUndefined()
    expect(w.emitted('question')).toBeUndefined()
    expect(w.emitted('reset')).toBeUndefined()
    await w.setProps({ disabled: false })
    await w.get('.catalog-all').trigger('click')
    await w.get('.catalog-question.selected').trigger('click')
    expect(w.emitted('reset')).toHaveLength(1)
    expect(w.emitted('question')).toEqual([['local-b']])
    w.unmount()
  })
})

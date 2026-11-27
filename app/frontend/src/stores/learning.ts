import { defineStore } from 'pinia'
import { computed, ref, nextTick } from 'vue'
import { api } from '../api/client'
import { useCatalogStore } from './catalog'
import type { View, Filters, Preference, QuestionDetail, Question, TreeNode } from '../types'
const defaults = (view: View): Preference => ({
  filters: {
    view,
    search: '',
    module: 'all',
    frequency: 'all',
    weak: false,
    node: '',
    topic: '',
    category: '',
    scope: view === 'review' ? '全部范围' : '全部简历',
    relation: '',
    due: view === 'review',
  },
  mode: 'sequential',
  current: null,
})
export const useLearningStore = defineStore('learning', () => {
  const view = ref<View>('all'),
    preferences = ref<Record<View, Preference>>({
      all: defaults('all'),
      resume: defaults('resume'),
      review: defaults('review'),
    })
  const current = ref<QuestionDetail | null>(null),
    pool = ref<Question[]>([]),
    showAnswer = ref(false),
    position = ref({ index: 0, total: 0, round: 0 })
  const pref = computed(() => preferences.value[view.value])
  let request = 0
  function restore(settings: Record<string, any>) {
    for (const v of ['all', 'resume', 'review'] as View[]) {
      const saved = settings['ui:' + v]
      if (saved?.filters)
        preferences.value[v] = {
          ...defaults(v),
          ...saved,
          filters: { ...defaults(v).filters, ...saved.filters, view: v },
        }
      else {
        const legacy = settings['migration-positions']?.[v]
        if (legacy) {
          preferences.value[v] = {
            ...defaults(v),
            mode: legacy.mode === 'random' ? 'random' : 'sequential',
            current: legacy.current || null,
            filters: {
              ...defaults(v).filters,
              search: legacy.search || '',
              module: legacy.module || 'all',
              frequency: legacy.frequency || 'all',
              weak: !!legacy.weak,
              topic: v === 'resume' ? legacy.topic || '' : '',
              scope: legacy.scope || '全部简历',
            },
          }
        }
      }
    }
  }
  async function persist() {
    await api('/learning/preferences/' + view.value, { value: pref.value }, 'PUT')
  }
  async function load(delta = 0, identity?: string) {
    const token = ++request,
      selection = structuredClone(JSON.parse(JSON.stringify(pref.value))) as Preference
    const questions = await api<Question[]>('/catalog/questions', selection.filters)
    const nav = identity
      ? {
          id: identity,
          index: questions.findIndex((q) => q.id === identity),
          total: questions.length,
          round: 0,
        }
      : await api<{ id: string | null; index: number; total: number; round: number }>(
          '/learning/navigate',
          { filters: selection.filters, mode: selection.mode, current: selection.current, delta },
        )
    const detail = nav.id ? await api<QuestionDetail>('/catalog/questions/' + nav.id) : null
    if (token !== request) return
    pool.value = questions
    position.value = nav
    current.value = detail
    pref.value.current = nav.id
    showAnswer.value = false
    await persist()
  }
  async function enter(value: View) {
    view.value = value
    await load()
  }
  async function filter(update: Partial<Filters>) {
    Object.assign(pref.value.filters, update)
    await load()
  }
  async function reset() {
    pref.value.filters = defaults(view.value).filters
    await load()
  }
  async function choose(node: TreeNode) {
    await filter(
      node.kind === 'node'
        ? { node: node.id }
        : node.kind === 'topic'
          ? { topic: node.id, category: '' }
          : { category: node.id, topic: '' },
    )
  }
  async function mode(value: 'sequential' | 'random') {
    pref.value.mode = value
    await load()
  }
  async function open(identity: string) {
    await load(0, identity)
  }
  async function toggleAnswer() {
    if (!current.value) return
    if (!showAnswer.value) {
      await api('/learning/' + current.value.id + '/progress', { action: 'view' })
      await useCatalogStore().refresh()
      current.value.progress.viewed = true
    }
    showAnswer.value = !showAnswer.value
  }
  async function progress(action: string) {
    if (!current.value) return
    const identity = current.value.id
    await api('/learning/' + identity + '/progress', { action })
    await useCatalogStore().refresh()
    current.value = await api('/catalog/questions/' + identity)
    if (pref.value.filters.weak && action !== 'weak') await load()
  }
  async function refreshCurrent() {
    if (current.value) current.value = await api('/catalog/questions/' + current.value.id)
    await useCatalogStore().refresh()
  }
  async function reloadCatalog() {
    const identity = current.value?.id,
      visible = showAnswer.value,
      previousState = current.value?.state
    const scroll = { x: window.scrollX, y: window.scrollY }
    const index = position.value.index
    await useCatalogStore().refresh()
    const data = useCatalogStore().data
    if (pref.value.filters.node && !data.nodes.some((n) => n.id === pref.value.filters.node))
      pref.value.filters.node = ''
    if (pref.value.filters.topic && !data.topics.some((t) => t.id === pref.value.filters.topic))
      pref.value.filters.topic = ''
    if (
      pref.value.filters.category &&
      !data.topics.some((t) => t.category === pref.value.filters.category)
    )
      pref.value.filters.category = ''
    if (
      pref.value.filters.relation &&
      !data.topics.some((t) => t.relation === pref.value.filters.relation)
    )
      pref.value.filters.relation = ''
    pool.value = await api<Question[]>('/catalog/questions', pref.value.filters)
    const retained = !!identity && data.questions.some((q) => q.id === identity)
    const nextId = retained
      ? identity
      : pool.value[Math.max(0, Math.min(index, pool.value.length - 1))]?.id
    current.value = nextId ? await api<QuestionDetail>('/catalog/questions/' + nextId) : null
    pref.value.current = nextId || null
    position.value = {
      ...position.value,
      index: pool.value.findIndex((q) => q.id === nextId),
      total: pool.value.length,
    }
    showAnswer.value = retained && visible
    await nextTick()
    window.scrollTo(scroll.x, scroll.y)
    if (identity && !retained) return '原题已归档，已显示当前范围内的可读题目。'
    if (retained && !pool.value.some((q) => q.id === identity))
      return '当前题目仍保留，但已不在原筛选范围；可重置筛选继续。'
    return previousState !== current.value?.state
      ? '当前题目的来源状态已变化，请查看原文来源。'
      : ''
  }
  return {
    view,
    preferences,
    current,
    pool,
    showAnswer,
    position,
    pref,
    restore,
    persist,
    load,
    enter,
    filter,
    reset,
    choose,
    mode,
    open,
    toggleAnswer,
    progress,
    refreshCurrent,
    reloadCatalog,
  }
})

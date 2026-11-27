import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import { useReviewStore } from './review'
import type { Bootstrap, TreeNode } from '../types'
export const useCatalogStore = defineStore('catalog', () => {
  const data = ref<Bootstrap>({
    questions: [],
    topics: [],
    nodes: [],
    progress: {},
    modules: [],
    report: {},
    todayViewed: 0,
    settings: {},
    review: { today: '', due: [], planned: [], history: {} },
  })
  const questions = computed(() => new Map(data.value.questions.map((q) => [q.id, q])))
  const mastered = computed(
    () =>
      data.value.questions.filter((q) => data.value.progress[q.id]?.status === 'mastered').length,
  )
  const viewed = computed(
    () => data.value.questions.filter((q) => data.value.progress[q.id]?.viewed).length,
  )
  async function refresh() {
    data.value = await api('/catalog/bootstrap')
    useReviewStore().data = data.value.review
  }
  function metrics(ids: string[]) {
    return {
      total: ids.length,
      viewed: ids.filter((i) => data.value.progress[i]?.viewed).length,
      mastered: ids.filter((i) => data.value.progress[i]?.status === 'mastered').length,
    }
  }
  function tree(view: 'all' | 'resume', scope: string): TreeNode[] {
    if (view === 'all') {
      const nodes = new Map<string, TreeNode>(
        data.value.nodes.map((n) => [n.id, { ...n, kind: 'node', children: [] }]),
      )
      for (const n of data.value.nodes)
        if (n.parent_id) nodes.get(n.parent_id)?.children.push(nodes.get(n.id)!)
      return data.value.nodes.filter((n) => !n.parent_id).map((n) => nodes.get(n.id)!)
    }
    const categories = new Map<string, TreeNode>()
    for (const t of data.value.topics) {
      if (scope !== '全部简历' && !t.projects.some((p) => p.project === scope)) continue
      if (!categories.has(t.category))
        categories.set(t.category, {
          id: t.category,
          name: t.category,
          ids: [],
          children: [],
          kind: 'category',
        })
      const category = categories.get(t.category)!
      category.children.push({
        id: t.id,
        name: t.id + ' ' + t.name,
        ids: t.ids,
        children: [],
        kind: 'topic',
        status: t.status,
      })
      category.ids = [...new Set([...category.ids, ...t.ids])]
    }
    return [...categories.values()]
  }
  return { data, questions, mastered, viewed, refresh, metrics, tree }
})

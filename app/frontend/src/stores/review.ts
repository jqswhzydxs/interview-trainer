import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { ReviewSnapshot } from '../types'
export const useReviewStore = defineStore('review', () => {
  const data = ref<ReviewSnapshot>({ today: '', due: [], planned: [], history: {} })
  async function refresh() {
    data.value = await api('/review')
  }
  async function act(identity: string, action: string) {
    await api('/review/' + identity, { action })
    await refresh()
  }
  return { data, refresh, act }
})

import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { Page } from '../types'
export const useUiStore = defineStore('ui', () => {
  const page = ref<Page>('all'),
    error = ref(''),
    notice = ref(''),
    busy = ref(false),
    ready = ref(false)
  async function run(work: () => Promise<unknown>) {
    error.value = ''
    busy.value = true
    try {
      return await work()
    } catch (e) {
      error.value = e instanceof Error ? e.message : '操作失败，请重试'
    } finally {
      busy.value = false
    }
  }
  async function changePage(value: Page) {
    page.value = value
    await api('/learning/preferences/app', { value: { page: value } }, 'PUT')
  }
  return { page, error, notice, busy, ready, run, changePage }
})

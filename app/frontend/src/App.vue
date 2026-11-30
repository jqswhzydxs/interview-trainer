<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { BookOpen } from 'lucide-vue-next'
import { useUiStore } from './stores/ui'
import { useCatalogStore } from './stores/catalog'
import { useLearningStore } from './stores/learning'
import { useReviewStore } from './stores/review'
import type { Page, View } from './types'
import AppNavigation from './components/AppNavigation.vue'
import DueReviewBanner from './components/DueReviewBanner.vue'
import LoadingState from './components/LoadingState.vue'
import ErrorState from './components/ErrorState.vue'
import AllQuestionsPage from './pages/AllQuestionsPage.vue'
import ResumeQuestionsPage from './pages/ResumeQuestionsPage.vue'
import ReviewPlanPage from './pages/ReviewPlanPage.vue'
import CheckinHistoryPage from './pages/CheckinHistoryPage.vue'
import DataManagementPage from './pages/DataManagementPage.vue'
import NoteSyncButton from './components/sync/NoteSyncButton.vue'
import RestoreConfirmation from './components/RestoreConfirmation.vue'
const ui = useUiStore(),
  catalog = useCatalogStore(),
  learning = useLearningStore(),
  review = useReviewStore()
const resumePage = ref<InstanceType<typeof ResumeQuestionsPage> | null>(null)
const dueEntries = computed(() => review.queues.due?.items || review.data.due)
const title = computed(
  () =>
    ({
      all: '全部题库',
      resume: '简历相关',
      review: '复习计划',
      history: '打卡历史',
      data: '数据管理',
    })[ui.page],
)
async function change(page: Page) {
  if (ui.page === 'resume' && page !== 'resume' && resumePage.value && !resumePage.value.canLeave())
    return false
  await ui.changePage(page)
  if (['all', 'resume', 'review'].includes(page)) await learning.enter(page as View)
  return true
}
async function open(id: string) {
  if (!(await change('all'))) return
  await learning.reset()
  await learning.open(id)
}
async function init() {
  await review.loadCapabilities()
  await catalog.refresh()
  await review.refresh()
  learning.restore(catalog.data.settings)
  const page = catalog.data.settings['ui:app']?.page
  if (['all', 'resume', 'review', 'history', 'data'].includes(page)) ui.page = page
  if (!review.readOnly) await learning.enter(['all', 'resume', 'review'].includes(ui.page) ? (ui.page as View) : 'all')
  ui.ready = true
}
onMounted(() => ui.run(init))
</script>
<template>
  <a href="#main-content" class="skip-link">跳到学习内容</a>
  <div class="app-shell">
    <header class="app-header">
      <a class="brand" href="#" @click.prevent="ui.run(() => change('all'))"
        ><span class="brand-icon"><BookOpen :size="23" /></span
        ><span>面试学习手记</span></a
      >
      <NoteSyncButton v-if="ui.ready && !review.readOnly" />
    </header>
    <AppNavigation
      :page="ui.page"
      :due="dueEntries.length"
      @change="ui.run(() => change($event))"
    />
    <section class="page-heading">
      <h1>{{ title }}</h1>
      <div v-if="ui.ready" class="today-summary">
        今日已看 {{ catalog.data.todayViewed }} 题
        <span>打卡 {{ review.data.history[review.data.today]?.length || 0 }} 题</span>
      </div>
    </section>
    <ErrorState
      v-if="ui.error"
      :message="ui.error"
      @dismiss="ui.error = ''"
      @retry="ui.run(ui.ready ? () => learning.load() : init)"
    />
    <div v-show="(ui.busy && ui.ready) || ui.notice" class="live-notice" role="status">
      {{ ui.busy && ui.ready ? '正在保存与更新…' : ui.notice }}
    </div>
    <RestoreConfirmation v-if="review.restore?.status === 'pending'" :context="review.restore" :busy="ui.busy" :pending="!!review.pendingRestore" @confirm="ui.run(async () => { await review.confirmRestore(); await init() })" />
    <p v-if="review.restore?.status === 'invalid'" role="alert">恢复上下文无效，保持只读。请保留备份并检查恢复记录。</p>
    <template v-if="ui.ready && !review.readOnly"
      ><DueReviewBanner
        :due="dueEntries"
        @start="ui.run(() => change('review'))"
        @open="ui.run(() => open($event))" />
      <div v-if="ui.page === 'all'" class="overview-strip">
        <span
          ><strong>{{
            ui.page === 'all'
              ? catalog.data.questions.length
              : catalog.data.report.actual?.questions
          }}</strong>
          道题</span
        ><span
          ><strong>{{ catalog.viewed }}</strong> 已查看</span
        ><span
          ><strong>{{ catalog.mastered }}</strong> 已掌握</span
        >
      </div>
      <AllQuestionsPage v-if="ui.page === 'all'" /><ResumeQuestionsPage
        v-else-if="ui.page === 'resume'"
        ref="resumePage"
        @open="ui.run(() => open($event))" /><ReviewPlanPage
        v-else-if="ui.page === 'review'" /><CheckinHistoryPage
        v-else-if="ui.page === 'history'"
        @open="ui.run(() => open($event))" /><DataManagementPage v-else /></template
    ><LoadingState v-else-if="!ui.error && !review.readOnly" />
  </div>
</template>

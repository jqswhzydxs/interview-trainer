<script setup lang="ts">
import { computed, watch } from 'vue'
import { useLearningStore } from '../stores/learning'
import { useCatalogStore } from '../stores/catalog'
import { useUiStore } from '../stores/ui'
import { useReviewStore } from '../stores/review'
import type { TreeNode } from '../types'
import type { Rating } from '../review/types'
import CatalogTree from './CatalogTree.vue'
import MobileCatalogDrawer from './MobileCatalogDrawer.vue'
import FilterBar from './FilterBar.vue'
import StudyModeSwitcher from './StudyModeSwitcher.vue'
import QuestionCard from './QuestionCard.vue'
import QuestionNavigation from './QuestionNavigation.vue'
import EmptyState from './EmptyState.vue'
const learning = useLearningStore(),
  catalog = useCatalogStore(),
  ui = useUiStore(),
  review = useReviewStore()
watch([() => learning.current?.id, () => review.capabilities?.policy.policy_revision], async () => {
  if (learning.current && review.capabilities?.typed_rating) {
    try { await review.loadState(learning.current.id) } catch (error) { ui.error = error instanceof Error ? error.message : '读取评分状态失败' }
  }
}, { immediate: true })
async function ratingAction(action: 'rate' | 'retract' | 'retry' | 'cancel', rating?: Rating) {
  if (!learning.current) return
  const id = learning.current.id
  if (action === 'rate') await review.submitRating(id, rating!)
  else if (action === 'retract') await review.retractRating(id)
  else if (action === 'retry') await review.retryRating(id)
  else await review.cancelRating(id)
  await learning.refreshCurrent()
  await review.refresh()
  ui.notice = '评分记录与复习安排已更新。'
}
const tree = computed(() =>
  catalog.tree(learning.view === 'resume' ? 'resume' : 'all', learning.pref.filters.scope),
)
const selected = computed(
  () => learning.pref.filters.node || learning.pref.filters.topic || learning.pref.filters.category,
)
const selectedTopic = computed(() =>
  catalog.data.topics.find((t) => t.id === learning.pref.filters.topic),
)
const projects = computed(() => [
  ...new Set(
    catalog.data.questions.map((q) => q.details?.project_name).filter((p): p is string => !!p),
  ),
])
const technicalModules = computed(() => [
  ...new Set(catalog.data.questions.map((q) => q.details?.module).filter((p): p is string => !!p)),
])
const total = computed(() => new Set(tree.value.flatMap((t) => t.ids)).size)
const catalogQuestions = computed(() =>
  catalog.data.questions.map((q) => ({
    id: q.id,
    title: q.title,
    progress: catalog.data.progress[q.id],
  })),
)
async function choose(n: TreeNode) {
  await learning.choose(n)
}
async function open(id: string) {
  if (!learning.pool.some((q) => q.id === id)) await learning.reset()
  await learning.open(id)
}
async function checkin(action: string) {
  if (!learning.current) return
  await review.act(learning.current.id, action)
  await learning.refreshCurrent()
  await review.loadState(learning.current.id)
  ui.notice =
    action === 'checkin' ? '今日打卡已保存，复习计划已更新。' : '学习记录与复习计划已更新。'
}
function drawerChoose(node: TreeNode, close: () => void) {
  close()
  return ui.run(() => choose(node))
}
function drawerQuestion(id: string, close: () => void) {
  close()
  return ui.run(() => open(id))
}
function drawerReset(close: () => void) {
  close()
  return ui.run(() => learning.filter({ node: '', topic: '', category: '' }))
}
const selectedLabel = computed(
  () =>
    selectedTopic.value?.name ||
    catalog.data.nodes.find((n) => n.id === selected.value)?.name ||
    learning.pref.filters.category ||
    '当前学习范围',
)
</script>
<template>
  <div class="study-layout catalog-layout" :class="{ single: learning.view === 'review' }">
    <aside v-if="learning.view !== 'review'" class="desktop-catalog catalog-panel">
      <CatalogTree
        :nodes="tree"
        :questions="catalogQuestions"
        :selected="selected"
        :current="learning.current?.id || null"
        :total="total"
        @choose="ui.run(() => choose($event))"
        @question="ui.run(() => open($event))"
        @reset="ui.run(() => learning.filter({ node: '', topic: '', category: '' }))"
      />
    </aside>
    <main tabindex="-1" id="main-content" class="study-main">
      <MobileCatalogDrawer v-if="learning.view !== 'review'" v-slot="{ close }"
        ><CatalogTree
          :nodes="tree"
          :questions="catalogQuestions"
          :selected="selected"
          :current="learning.current?.id || null"
          :total="total"
          @choose="drawerChoose($event, close)"
          @question="drawerQuestion($event, close)"
          @reset="drawerReset(close)"
      /></MobileCatalogDrawer>
      <div v-if="learning.view !== 'all'" class="resume-scopes">
        <label
          >学习范围
          <select
            aria-label="学习范围"
            :value="learning.pref.filters.scope"
            @change="
              ui.run(() =>
                learning.filter({
                  scope: ($event.target as HTMLSelectElement).value,
                  category: '',
                  topic: '',
                }),
              )
            "
          >
            <option v-if="learning.view === 'review'">全部范围</option>
            <option v-else>全部简历</option>
            <option>质管平台</option>
            <option>CoreCoder</option>
            <option>协同优化平台</option>
            <option>基础技能</option>
          </select></label
        ><label
          >关联程度
          <select
            aria-label="关联程度"
            :value="learning.pref.filters.relation"
            @change="
              ui.run(() =>
                learning.filter({ relation: ($event.target as HTMLSelectElement).value }),
              )
            "
          >
            <option value="">全部关联</option>
            <option>简历直接涉及</option>
            <option>必要前置知识</option>
          </select></label
        >
      </div>
      <FilterBar
        :filters="learning.pref.filters"
        :modules="catalog.data.modules"
        @change="ui.run(() => learning.filter($event))"
        @reset="ui.run(() => learning.reset())"
      >
        <div v-if="projects.length || technicalModules.length" class="import-filters">
          <label
            >题型<select
              :value="learning.pref.filters.kind || ''"
              @change="
                ui.run(() => learning.filter({ kind: ($event.target as HTMLSelectElement).value }))
              "
            >
              <option value="">全部题型</option>
              <option value="knowledge">八股题</option>
              <option value="project_scenario">项目场景题</option>
              <option value="algorithm">算法题</option>
            </select></label
          >
          <label
            >项目<select
              :value="learning.pref.filters.project_name || ''"
              @change="
                ui.run(() =>
                  learning.filter({ project_name: ($event.target as HTMLSelectElement).value }),
                )
              "
            >
              <option value="">全部项目</option>
              <option v-for="project in projects" :key="project">{{ project }}</option>
            </select></label
          >
          <label
            >技术模块<select
              :value="learning.pref.filters.technical_module || ''"
              @change="
                ui.run(() =>
                  learning.filter({ technical_module: ($event.target as HTMLSelectElement).value }),
                )
              "
            >
              <option value="">全部技术模块</option>
              <option v-for="name in technicalModules" :key="name">{{ name }}</option>
            </select></label
          >
        </div>
      </FilterBar>
      <div class="study-toolbar">
        <div>
          <p>
            {{ selectedLabel }}
            <span class="muted">· {{ learning.pool.length }} 题</span>
          </p>
        </div>
        <StudyModeSwitcher
          :mode="learning.pref.mode"
          @change="ui.run(() => learning.mode($event))"
        />
      </div>
      <section v-if="selectedTopic?.status === '部分覆盖' || selectedTopic?.gap" class="topic-note">
        <strong>{{ selectedTopic.status }} · {{ selectedTopic.name }}</strong>
        <p>{{ selectedTopic.gap || '现有原题仅覆盖部分知识，请结合简历与项目依据复习。' }}</p>
        <p>{{ selectedTopic.evidence }}</p>
        <div v-if="selectedTopic.prerequisites.length" class="prerequisite-links">
          <span>相关前置题入口：</span
          ><button
            v-for="id in selectedTopic.prerequisites"
            :key="id"
            @click="ui.run(() => learning.filter({ topic: id, category: '' }))"
          >
            {{ id }} {{ catalog.data.topics.find((t) => t.id === id)?.name }}
          </button>
        </div>
      </section>
      <QuestionCard
        v-if="learning.current"
        :question="learning.current"
        :show="learning.showAnswer"
        :busy="ui.busy"
        :review-state="review.states[learning.current.id]"
        :fsrs="review.isFsrs"
        :review-readonly="review.readOnly || review.states[learning.current.id]?.policy.policy_revision !== review.capabilities?.policy.policy_revision"
        :review-pending="!!review.pendingRatings[learning.current.id]"
        :module="catalog.data.modules.find((m) => m[0] === learning.current?.module)?.[1] || ''"
        @answer="ui.run(() => learning.toggleAnswer())"
        @progress="ui.run(() => learning.progress($event))"
        @review="ui.run(() => checkin($event))"
        @rate="ui.run(() => ratingAction('rate', $event))"
        @retract="ui.run(() => ratingAction('retract'))"
        @retry-rating="ui.run(() => ratingAction('retry'))"
        @cancel-rating="ui.run(() => ratingAction('cancel'))"
      /><EmptyState
        v-else
        :title="selectedTopic?.status === '暂无专属原题' ? '暂无专属原题' : '当前筛选下没有题目'"
        :description="
          selectedTopic?.status === '暂无专属原题'
            ? '这个知识点暂时没有可核验的专属原题，可以从上方前置题入口开始。'
            : ''
        "
        @reset="ui.run(() => learning.reset())"
      /><QuestionNavigation
        v-if="learning.current"
        v-bind="learning.position"
        :mode="learning.pref.mode"
        :busy="ui.busy"
        @go="ui.run(() => learning.load($event))"
      />
    </main>
  </div>
</template>

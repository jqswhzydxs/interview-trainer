<script setup lang="ts">
import { ref, watch } from 'vue'
import type { QuestionDetail } from '../types'
import QuestionMeta from './QuestionMeta.vue'
import AnswerViewer from './AnswerViewer.vue'
import SourcePanel from './SourcePanel.vue'
import ResumeRelationPanel from './ResumeRelationPanel.vue'
import MasteryActions from './MasteryActions.vue'
import CheckinPanel from './CheckinPanel.vue'
import RatingPanel from './RatingPanel.vue'
import type { QuestionReviewState, Rating } from '../review/types'
import AlgorithmAnswer from './AlgorithmAnswer.vue'
import { safeExternalUrl } from '../utils/links'
const props = defineProps<{
  question: QuestionDetail
  show: boolean
  busy: boolean
  module: string
  reviewState?: QuestionReviewState
  fsrs?: boolean
  reviewReadonly?: boolean
  reviewPending?: boolean
}>()
defineEmits<{ answer: []; progress: [action: string]; review: [action: string]; rate: [rating: Rating]; retract: []; retryRating: []; cancelRating: [] }>()
const source = ref(props.question.primary_source)
watch(
  () => [props.question.id, props.question.sources.map((s) => s.id).join(',')],
  ([id], [oldId]) =>
    (source.value =
      id === oldId
        ? Math.min(source.value, props.question.sources.length - 1)
        : props.question.primary_source),
)
</script>
<template>
  <article class="question-card" :data-question-id="question.id">
    <QuestionMeta
      :frequency="question.frequency"
      :module="module"
      :viewed="question.progress.viewed"
      :status="question.progress.status"
    />
    <p v-if="question.kind === 'project_scenario' && question.details?.scenario" class="scenario-background">{{ question.details.scenario }}</p>
    <h2 class="question-title"><a v-if="question.kind === 'algorithm' && safeExternalUrl(question.details?.problem_url)" :href="safeExternalUrl(question.details?.problem_url)" target="_blank" rel="noopener noreferrer">{{ question.title }}</a><template v-else>{{ question.title }}</template></h2>
    <p v-if="question.details?.directory_paths?.length" class="question-topic">{{ question.details.directory_paths.map(p => p.join(' / ')).join(' · ') }}</p>
    <p v-if="question.state === 'source_missing'" class="coverage" role="status">
      当前原文无法定位，保留最后有效答案与学习记录。请查看原文来源中的版本信息。
    </p>
    <p v-if="question.topics.length" class="question-topic">
      {{ question.topics.map((t) => t.name).join(' / ') }}
    </p>
    <AlgorithmAnswer v-if="question.kind === 'algorithm'" :image-scope="question.sources[source] ? 'source:' + question.sources[source]!.id : undefined" :details="question.details || {}" :show="show" :busy="busy" @toggle="$emit('answer')" />
    <AnswerViewer v-else
      :show="show"
      :source="question.sources[source]"
      :busy="busy"
      @toggle="$emit('answer')"
    />
    <div class="study-actions">
      <MasteryActions
        :status="question.progress.status"
        :busy="busy"
        @change="$emit('progress', $event)"
      />
    </div>
    <RatingPanel v-if="fsrs && reviewState" :state="reviewState" :busy="busy" :readonly="reviewReadonly" :pending="reviewPending" @rate="$emit('rate', $event)" @retract="$emit('retract')" @retry="$emit('retryRating')" @cancel="$emit('cancelRating')" />
    <p v-else-if="fsrs" role="status">正在读取本题评分状态…</p>
    <CheckinPanel v-else
      :review="question.review"
      :busy="busy"
      @action="$emit('review', $event)"
    /><p v-if="!fsrs && reviewState?.active_rating" class="muted">旧撤销会撤销当日标记的全部原因，包括相应四级评分；另一类独立旧记录保留。</p><ResumeRelationPanel :topics="question.topics" /><SourcePanel
      :sources="question.sources"
      :selected="source"
      @select="source = $event"
    />
  </article>
</template>

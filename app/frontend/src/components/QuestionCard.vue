<script setup lang="ts">
import { ref, watch } from 'vue'
import type { QuestionDetail } from '../types'
import QuestionMeta from './QuestionMeta.vue'
import AnswerViewer from './AnswerViewer.vue'
import SourcePanel from './SourcePanel.vue'
import ResumeRelationPanel from './ResumeRelationPanel.vue'
import MasteryActions from './MasteryActions.vue'
import CheckinPanel from './CheckinPanel.vue'
import AlgorithmAnswer from './AlgorithmAnswer.vue'
import { safeExternalUrl } from '../utils/links'
const props = defineProps<{
  question: QuestionDetail
  show: boolean
  busy: boolean
  module: string
}>()
defineEmits<{ answer: []; progress: [action: string]; review: [action: string] }>()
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
    <CheckinPanel
      :review="question.review"
      :busy="busy"
      @action="$emit('review', $event)"
    /><ResumeRelationPanel :topics="question.topics" /><SourcePanel
      :sources="question.sources"
      :selected="source"
      @select="source = $event"
    />
  </article>
</template>

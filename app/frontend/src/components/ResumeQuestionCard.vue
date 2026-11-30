<script setup lang="ts">
import { ref, watch } from 'vue'
import MarkdownContent from './MarkdownContent.vue'
import ResumeQuestionEditor from './ResumeQuestionEditor.vue'
import type { DirectoryOption, ResumeQuestion } from '../resume/types'
const props = defineProps<{
  question: ResumeQuestion
  directories: DirectoryOption[]
  busy: boolean
  first: boolean
  last: boolean
}>()
const emit = defineEmits<{
  save: [value: { title: string; answer: string; directory_id: string | null }, done: () => void]
  remove: []
  restore: []
  shift: [offset: number]
  open: [id: string]
  editing: [active: boolean]
}>()
const editing = ref(false)
watch(editing, (value) => emit('editing', value))
</script>
<template>
  <article
    :id="'resume-question-' + question.id"
    class="resume-question"
    :data-resume-question-id="question.id"
    tabindex="-1"
  >
    <h3>{{ question.title }}</h3>
    <ResumeQuestionEditor
      :image-scope="'resume-question:' + question.id"
      v-if="editing"
      :title="question.title"
      :answer="question.answer"
      :directory-id="question.directory_id"
      :directories="directories"
      :busy="busy"
      @save="(value) => emit('save', value, () => (editing = false))"
      @cancel="editing = false"
    />
    <template v-else>
      <MarkdownContent
        :content="question.answer || '暂未填写答案。可以编辑补充。'"
        :image-scope="'resume-question:' + question.id"
      />
      <div class="resume-actions">
        <button :disabled="busy" @click="editing = true">编辑题目</button>
        <button :disabled="busy || first" aria-label="题目上移" @click="emit('shift', -1)">
          上移
        </button>
        <button :disabled="busy || last" aria-label="题目下移" @click="emit('shift', 1)">
          下移
        </button>
        <button :disabled="busy" @click="emit('remove')">删除题目</button>
      </div>
    </template>
    <details v-if="question.origin === 'knowledge_base'" class="resume-source">
      <summary>知识库原文与来源</summary>
      <p class="resume-source-location">
        {{ question.source_metadata_snapshot.file }}<br />{{
          question.source_metadata_snapshot.section_path
        }}
        · 第 {{ question.source_metadata_snapshot.start_line }}–{{
          question.source_metadata_snapshot.end_line
        }}
        行<br />题库版本：{{ question.source_metadata_snapshot.bank_version }}
      </p>
      <p v-if="question.source_metadata_snapshot.unlocated" class="muted">
        此来源是历史快照，当前文件中未定位。
      </p>
      <strong>{{ question.source_title_snapshot }}</strong>
      <MarkdownContent
        :content="question.source_answer_snapshot || '原知识库未提供文字答案'"
        :image-scope="'resume-question:' + question.id"
      />
      <div class="resume-actions">
        <button :disabled="busy || editing" @click="emit('restore')">恢复知识库原文</button>
        <button
          v-if="question.source_question_id"
          :disabled="busy || editing"
          @click="emit('open', question.source_question_id)"
        >
          打开全局题目
        </button>
        <span class="muted"
          >学习状态：{{
            question.learning_state?.status === 'mastered'
              ? '已掌握'
              : question.learning_state?.status === 'weak'
                ? '待巩固'
                : question.learning_state?.viewed
                  ? '已查看'
                  : '未学习'
          }}</span
        >
      </div>
    </details>
    <details v-if="question.origin === 'uploaded'" class="resume-source">
      <summary>上传原文与来源</summary>
      <p class="resume-source-location">
        {{ question.source_metadata_snapshot.file }} · 第
        {{ question.source_metadata_snapshot.start_line }}–{{
          question.source_metadata_snapshot.end_line
        }}
        行
      </p>
      <strong>{{ question.source_title_snapshot }}</strong>
      <MarkdownContent
        :content="question.source_answer_snapshot || '上传原文未识别到答案'"
        :image-scope="'resume-question:' + question.id"
      />
      <details>
        <summary>查看原文片段</summary>
        <MarkdownContent
          :content="question.source_metadata_snapshot.excerpt || ''"
          :image-scope="'resume-question:' + question.id"
        />
      </details>
      <button :disabled="busy || editing" @click="emit('restore')">恢复上传原文</button>
    </details>
    <details v-if="question.match_reason" class="resume-source">
      <summary>匹配理由与简历证据</summary>
      <p class="muted">
        {{ question.match_method === 'deterministic' ? '确定性匹配' : '模型重排' }} ·
        {{ Math.round(question.confidence * 100) }}%
      </p>
      <p>{{ question.match_reason }}</p>
      <p class="muted">
        {{
          question.resume_evidence.relation === 'extended'
            ? '延伸追问，依据以下原文推断'
            : '简历直接涉及'
        }}
        · 第 {{ question.resume_evidence.start_line }}–{{ question.resume_evidence.end_line }} 行
      </p>
      <blockquote>{{ question.resume_evidence.evidence }}</blockquote>
    </details>
  </article>
</template>
<style scoped>
.resume-upload-excerpt {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 360px;
  overflow-y: auto;
}
</style>

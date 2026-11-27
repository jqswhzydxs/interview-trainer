<script setup lang="ts">
import { computed, ref } from 'vue'
import type { SyncAnomaly, SyncDecision } from '../../sync/types'
import { kindLabels } from '../../sync/types'
const props = defineProps<{ anomaly: SyncAnomaly; busy: boolean }>()
const emit = defineEmits<{ resolve: [decision: SyncDecision] }>()
const old = computed<any[]>(
  () =>
    props.anomaly.details.old_questions ||
    (props.anomaly.details.old_question ? [props.anomaly.details.old_question] : []),
)
const selected = ref(old.value.length === 1 ? old.value[0].question_uid : '')
const positions = ref<string[]>(props.anomaly.details.decision?.candidate_ids || [])
const match = computed(() =>
  ['title_matching', 'identity_conflict', 'multiple_locations', 'resume_conflict'].includes(
    props.anomaly.kind,
  ),
)
const removable = computed(() => props.anomaly.kind === 'source_missing')
const acceptable = computed(() =>
  ['answer_removed', 'file_split', 'file_merged'].includes(props.anomaly.kind),
)
function decide(action: string) {
  emit('resolve', {
    anomaly_key: props.anomaly.key,
    action,
    question_uid: selected.value || undefined,
    candidate_ids: positions.value,
  })
}
</script>
<template>
  <article
    class="sync-anomaly"
    :class="{ 'sync-blocking': anomaly.blocking && !anomaly.resolved }"
    :data-anomaly-key="anomaly.key"
  >
    <h4>
      {{ kindLabels[anomaly.kind] || anomaly.kind }}
      <span class="badge">{{
        anomaly.resolved ? '已处理' : anomaly.blocking ? '需处理' : '保留提示'
      }}</span>
    </h4>
    <p v-if="anomaly.details.message">{{ anomaly.details.message }}</p>
    <p v-if="anomaly.details.question">{{ anomaly.details.question }}</p>
    <p v-if="anomaly.details.file" class="sync-path">
      {{ anomaly.details.file }} · 历史行 {{ anomaly.details.old_line }}
    </p>
    <div v-if="old.length" class="sync-candidates">
      <section v-for="item in old" :key="item.question_uid" class="sync-candidate">
        <label v-if="match" class="sync-choice"
          ><input
            v-model="selected"
            type="radio"
            :name="anomaly.key"
            :value="item.question_uid"
          />旧题：{{ item.title }}</label
        >
        <strong v-else>旧题：{{ item.title }}</strong>
        <p v-if="item.score">相似度 {{ Math.round(item.score * 100) }}%（待人工确认）</p>
        <details v-for="(source, i) in item.sources" :key="i">
          <summary class="sync-path">
            {{ source.file }} · L{{ source.line }} · {{ source.section }}
          </summary>
          <pre>{{ source.answer || source.raw || '（无独立答案）' }}</pre>
        </details>
      </section>
    </div>
    <section v-if="anomaly.details.candidate" class="sync-candidate">
      <strong>新候选：{{ anomaly.details.candidate.title }}</strong>
      <p class="sync-path">
        {{ anomaly.details.candidate.source.file }} · L{{ anomaly.details.candidate.source.line
        }}<br />{{ anomaly.details.candidate.source.section }}
      </p>
      <details>
        <summary>查看候选答案与上下文</summary>
        <pre>{{ anomaly.details.candidate.source.raw }}</pre>
      </details>
    </section>
    <section
      v-for="item in anomaly.details.candidates || []"
      :key="item.candidate_id"
      class="sync-candidate"
    >
      <label class="sync-choice"
        ><input v-model="positions" type="checkbox" :value="item.candidate_id" />{{
          item.title
        }}</label
      >
      <p class="sync-path">
        {{ item.source.file }} · L{{ item.source.line }} · {{ item.source.section }}
      </p>
      <details>
        <summary>查看候选原文</summary>
        <pre>{{ item.source.raw }}</pre>
      </details>
    </section>
    <details v-if="anomaly.details.diff">
      <summary>查看删除前后差异</summary>
      <pre>{{ anomaly.details.diff }}</pre>
    </details>
    <p v-if="anomaly.kind === 'file_split' || anomaly.kind === 'file_merged'">
      原题在多个文件间移动，请核对来源移动明细后确认文件拆分或合并。
    </p>
    <div v-if="anomaly.blocking || anomaly.resolved" class="sync-action-row">
      <template v-if="match">
        <button
          :disabled="
            busy || !selected || (anomaly.kind === 'multiple_locations' && !positions.length)
          "
          @click="decide('same')"
        >
          同一道题
        </button>
        <button v-if="anomaly.kind !== 'resume_conflict'" :disabled="busy" @click="decide('new')">
          新题
        </button>
        <button
          v-if="!['identity_conflict', 'resume_conflict'].includes(anomaly.kind)"
          :disabled="busy || !selected"
          @click="decide('deleted')"
        >
          原题已删除
        </button>
      </template>
      <template v-if="removable"
        ><button :disabled="busy" @click="decide('keep_snapshot')">保留旧快照</button
        ><button :disabled="busy" @click="decide('deleted')">原题已删除</button></template
      >
      <button v-if="acceptable" :disabled="busy" @click="decide('accept')">确认此变化</button>
      <button v-if="match || removable || acceptable" :disabled="busy" @click="decide('defer')">
        暂不处理
      </button>
      <p v-else>请修正原笔记或配置后重新扫描，此异常不能直接发布。</p>
    </div>
    <p v-if="anomaly.blocking && !anomaly.resolved" class="coverage">
      此项未解决前不能发布；暂不处理会继续保留在预览中。
    </p>
  </article>
</template>

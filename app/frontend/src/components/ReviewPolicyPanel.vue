<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useReviewStore } from '../stores/review'
import { useUiStore } from '../stores/ui'
const review = useReviewStore(), ui = useUiStore()
const acknowledged = ref(false)
watch(() => review.preview?.preview_token, () => { acknowledged.value = false })
const expired = computed(() => !!review.preview && Date.parse(review.preview.expires_at) <= Date.now())
function label(id: string) { return id === review.capabilities?.profiles.fsrs.id ? 'FSRS 自适应复习' : id === review.capabilities?.profiles.fixed.id ? '固定间隔' : id }
</script>
<template>
  <section v-if="review.capabilities" class="content-panel review-policy-panel" aria-label="复习策略">
    <div class="panel-heading">
      <div><h3>复习策略：{{ label(review.capabilities.policy.profile_id) }}</h3>
        <p class="muted">策略版本 {{ review.capabilities.policy.policy_revision }} · 与顺序 / 随机浏览独立</p></div>
      <button type="button" :disabled="ui.busy || review.readOnly || !!review.pendingPolicy" @click="ui.run(() => review.previewPolicy(review.isFsrs ? 'fixed' : 'fsrs'))">预览切换到{{ review.isFsrs ? '固定间隔' : 'FSRS' }}</button>
    </div>
    <details><summary>查看当前算法与配置版本</summary><p><code>{{ review.capabilities.policy.profile_id }}</code></p><p class="review-hash">配置哈希：{{ review.capabilities.policy.profile_hash }}</p></details>
    <section v-if="review.preview" class="import-preview" aria-label="策略切换预览">
      <h3>{{ label(review.preview.source_policy.profile_id) }} → {{ label(review.preview.target_policy.profile_id) }}</h3>
      <p>{{ review.preview.changes.length }} 道题的计划变化；{{ review.preview.unconverted }} 道题尚未获得可用的明确评分，继续沿用旧计划。</p>
      <p>首次“忘记”若没有旧成功记录，固定间隔侧无法建立计划；切回固定间隔可能失去这些题的到期安排。评分事实仍保留。</p>
      <div v-if="review.preview.losses.length" class="coverage" role="status">
        <strong>需要确认的固定计划损失：{{ review.preview.losses.length }} 道题</strong>
        <ul><li v-for="id in review.preview.losses" :key="id">{{ id }}</li></ul>
      </div>
      <details open><summary>逐题日期差异（{{ review.preview.changes.length }}）</summary>
        <div class="table-scroll"><table><thead><tr><th>题目 ID</th><th>当前到期日</th><th>切换后</th><th>计划来源</th></tr></thead>
          <tbody><tr v-for="item in review.preview.changes" :key="item.question_uid"><td>{{ item.question_uid }}</td><td>{{ item.before || '无计划' }}</td><td>{{ item.after || '无计划' }}</td><td>{{ item.converted ? '明确评分' : '旧计划过渡' }}</td></tr></tbody>
        </table></div>
      </details>
      <details><summary>切换后的到期分布</summary><ul><li v-for="(count, day) in review.preview.due_distribution" :key="day">{{ day }}：{{ count }} 道题</li></ul></details>
      <p class="muted">预览有效期至 {{ review.preview.expires_at }}；数据或日期变化后需要重新预览。</p>
      <label class="review-confirm-label"><input v-model="acknowledged" type="checkbox" :disabled="ui.busy || review.readOnly" />我已核对日期差异及固定计划损失，确认切换策略</label>
      <p v-if="expired && !review.pendingPolicy" role="status">预览已过期，请重新预览。</p>
      <div class="checkin-actions">
        <button class="primary" type="button" data-action="confirm-policy" :disabled="ui.busy || review.readOnly || !acknowledged || (expired && !review.pendingPolicy)" @click="ui.run(() => review.confirmPolicy())">{{ review.pendingPolicy ? '重试原切换请求' : '确认切换复习策略' }}</button>
        <button type="button" :disabled="ui.busy" @click="review.cancelPreview()">{{ review.pendingPolicy ? '关闭并保留当前策略' : '取消' }}</button>
      </div>
      <p v-if="review.pendingPolicy" role="status">上次请求结果尚未确认。重试会复用同一请求；重新操作前请刷新当前策略。</p>
    </section>
  </section>
</template>
<style scoped>
.table-scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: .65rem .8rem; text-align: left; border-bottom: 1px solid var(--line, #dce3d6); }
.review-confirm-label { display: flex; align-items: flex-start; gap: .4rem; margin-block: .8rem; }
.review-hash { overflow-wrap: anywhere; }
</style>

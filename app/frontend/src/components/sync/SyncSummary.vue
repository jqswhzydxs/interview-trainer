<script setup lang="ts">
import type { SyncSummary } from '../../sync/types'
defineProps<{ summary: Partial<SyncSummary> }>()
const counts: [keyof SyncSummary, string][] = [
  ['scannedFiles', '扫描文件'],
  ['changedFiles', '变更文件'],
  ['newQuestions', '新增题目'],
  ['modifiedQuestions', '修改题目'],
  ['answersAdded', '新增答案'],
  ['answersChanged', '修改答案'],
  ['answersRemoved', '答案移除'],
  ['sourcesMoved', '来源移动'],
  ['unlocated', '无法定位'],
  ['ambiguities', '未决匹配'],
  ['resumeChanges', '简历关联变化'],
]
const gaps = [
  ['questions', '去重题目'],
  ['zeroTopics', '无专属原题知识点'],
  ['partialTopics', '部分覆盖知识点'],
  ['missingAnswers', '缺独立文字答案'],
  ['unlocated', '原文无法定位题目'],
  ['linkOnly', '只有链接题名'],
]
</script>
<template>
  <div class="sync-counts">
    <div v-for="[key, label] in counts" :key="key">
      <strong>{{ summary[key] ?? '—' }}</strong><span>{{ label }}</span>
    </div>
  </div>
  <div v-if="summary.before && summary.after" class="sync-gap-table">
    <table>
      <caption>
        题库覆盖变化（按题目身份去重，分类之间可能重叠）
      </caption>
      <thead>
        <tr>
          <th scope="col">统计项</th>
          <th scope="col">当前版本</th>
          <th scope="col">候选版本</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="[key, label] in gaps" :key="key">
          <th scope="row">{{ label }}</th>
          <td>{{ summary.before[key!] }}</td>
          <td>{{ summary.after[key!] }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

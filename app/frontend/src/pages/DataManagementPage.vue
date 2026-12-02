<script setup lang="ts">
import { ref } from 'vue'
import { Download, Upload } from 'lucide-vue-next'
import { api } from '../api/client'
import { download } from '../utils/download'
import { useUiStore } from '../stores/ui'
import { useCatalogStore } from '../stores/catalog'
import { useLearningStore } from '../stores/learning'
import type { ImportPreview } from '../types'
import AIImportPanel from '../components/sync/AIImportPanel.vue'
const ui = useUiStore(),
  catalog = useCatalogStore(),
  learning = useLearningStore()
const payload = ref<Record<string, unknown> | null>(null),
  preview = ref<ImportPreview | null>(null),
  result = ref<ImportPreview | null>(null),
  filename = ref('')
const imageReport = ref<{ success: number; existing: number; missing: number; failed: number; details: unknown[] } | null>(null)
async function backfillImages() {
  imageReport.value = await api('/images/backfill', {})
  ui.notice = '图片补录完成；已保存原文与现有学习数据。'
}
async function choose(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  ;(event.target as HTMLInputElement).value = ''
  preview.value = null
  result.value = null
  payload.value = null
  if (file.size > 512 * 1024 * 1024) throw new Error('JSON 备份超过 512 MB，请使用完整 ZIP 备份的离线恢复工具')
  preview.value = null
  result.value = null
  payload.value = JSON.parse(await file.text())
  filename.value = file.name
  preview.value = await api('/backup/preview', { payload: payload.value })
}
async function confirm() {
  if (!preview.value || !payload.value) return
  result.value = await api('/backup/import', {
    payload: payload.value,
    digest: preview.value.digest,
    target_digest: preview.value.target_digest,
  })
  preview.value = null
  await learning.reloadCatalog()
  ui.notice = '备份导入完成，学习记录已合并。'
}
async function exportData() {
  download(await api('/backup/export'), '面试学习记录-' + catalog.data.review.today + '.json')
}
</script>
<template>
  <main tabindex="-1" id="main-content" class="data-page">
    <AIImportPanel />
    <section class="content-panel">
      <h2>原文图片管理</h2>
      <p>补录题库与简历题目中的本地图片，保留原文和原始图片。重复执行会复用资源；缺失图片不会反复请求。</p>
      <button :disabled="ui.busy" @click="ui.run(backfillImages)">补录已有图片</button>
      <template v-if="imageReport">
        <p role="status">成功 {{ imageReport.success }} · 已存在 {{ imageReport.existing }} · 缺失 {{ imageReport.missing }} · 失败或未支持 {{ imageReport.failed }}（按来源引用统计）</p>
        <button @click="download(imageReport, '图片补录报告.json')">下载补录统计与原因</button>
        <details v-if="imageReport.details.length"><summary>查看缺失和失败原因</summary><pre>{{ JSON.stringify(imageReport.details, null, 2) }}</pre></details>
      </template>
    </section>
    <section class="content-panel">
      <div class="panel-heading">
        <div>
          <h2>学习备份</h2>
        </div>
      </div>
      <div class="data-actions">
        <a class="button" href="/api/backup/full/export" download>下载完整备份（数据库与图片 ZIP）</a>
        <button class="primary" :disabled="ui.busy" @click="ui.run(exportData)">
          <Download :size="18" />导出学习备份</button
        ><label class="button upload-button"
          ><Upload :size="18" />选择备份并预览<input
            type="file"
            accept=".json,application/json"
            :disabled="ui.busy"
            @change="ui.run(() => choose($event))"
        /></label>
      </div>
      <p class="muted">完整 ZIP 包含所有数据与图片，也包含私有知识关系、来源摘录、审核及版本历史，请妥善保存。学习 JSON 不含知识关系；在图片合计不超过 20 MB 时附带图片，超过时仅导出学习记录，并在文件中注明。兼容旧版无图 JSON。迁移整套题库、简历、目录、草稿和知识关系请使用完整备份；在新目录离线恢复后启动应用。删除应用内的私有数据不会清除已导出的 ZIP 和既有自动 SQLite 快照。</p>
      <details class="migration-guide">
        <summary>从旧 HTML 页面迁移进度</summary>
        <ol>
          <li>在原来使用的浏览器中打开旧的“面试随机刷题.html”。</li>
          <li>点击旧页面的“导出学习记录”，保存 JSON 文件。</li>
          <li>在这里选择该文件，检查预览，再点击“确认导入”。</li>
        </ol>
        <p>
          旧页面的 file:// 存储与 localhost 独立。请在验证新应用记录正确后继续保留旧文件和备份。
        </p>
      </details>
      <section v-if="preview" class="import-preview">
        <h3>导入预览 · {{ filename }}</h3>
        <div class="import-stats">
          <div>
            <strong>{{ preview.matched.length }}</strong
            >可匹配题目
          </div>
          <div>
            <strong>{{ preview.duplicates }}</strong
            >重复打卡记录
          </div>
          <div>
            <strong>{{ preview.newLearning }}</strong
            >新增或合并学习记录
          </div>
          <div>
            <strong>{{ preview.newCheckins }}</strong
            >新增打卡记录
          </div>
        </div>
        <p>
          另有 {{ preview.dailyViews }} 条每日查看记录，{{
            preview.anomalies.length
          }}
          条格式异常。已有掌握标记优先保留。
        </p>
        <details v-if="preview.unmatched.length">
          <summary>{{ preview.unmatched.length }} 道题当前题库不存在，历史记录仍会保留</summary>
          <ul>
            <li v-for="id in preview.unmatched" :key="id">{{ id }}</li>
          </ul>
        </details>
        <details v-if="preview.anomalies.length">
          <summary>查看格式异常</summary>
          <pre>{{ JSON.stringify(preview.anomalies, null, 2) }}</pre>
        </details>
        <button class="primary" :disabled="ui.busy" @click="ui.run(confirm)">确认导入并合并</button>
      </section>
      <section v-if="result" role="status" class="import-result">
        <p v-if="result.imageRestore">图片资源 {{ result.imageRestore.resources }} 个，已恢复关联 {{ result.imageRestore.contextsRestored }} 处；{{ result.imageRestore.contextsSkipped }} 处来源与当前数据库不匹配，已保留为未绑定资源。迁移整库请使用完整 ZIP。</p>
        <h3>{{ result.repeated ? '备份已导入过' : '导入完成' }}</h3>
        <p>{{ result.message }}</p>
        <p>
          新增打卡 {{ result.newCheckins }} 条，未匹配历史题目 {{ result.unmatched.length }} 道。
        </p>
        <button @click="download(result, '学习记录导入报告.json')">下载结果报告</button>
      </section>
    </section>
    <details class="content-panel bank-status">
      <summary>题库与来源</summary>
      <div class="import-stats">
        <div>
          <strong>{{ catalog.data.report.allQuestions }}</strong
          >去重原题
        </div>
        <div>
          <strong>{{ catalog.data.report.catalogNodes }}</strong
          >完整目录节点
        </div>
        <div>
          <strong>{{ catalog.data.report.actual?.topics }}</strong
          >简历知识点
        </div>
        <div>
          <strong>{{ catalog.data.report.actual?.questions }}</strong
          >简历相关题目
        </div>
      </div>
      <p>
        {{ catalog.data.report.zeroTopics?.length }} 个知识点暂无专属原题；{{
          catalog.data.report.partialTopics?.length
        }}
        个部分覆盖；{{ catalog.data.report.missingAnswers }} 道题缺少独立文字答案。
      </p>
      <p>
        当前题库版本 <code>{{ catalog.data.report.version }}</code>
      </p>
      <h3>当前原文无法定位</h3>
      <ul>
        <li v-for="item in catalog.data.report.unlocated" :key="item.question_id">
          {{ item.question }}
          <p>{{ item.message }}</p>
        </li>
      </ul>
      <button @click="download(catalog.data.report, '题库导入报告.json')">下载完整题库报告</button>
    </details>
  </main>
</template>

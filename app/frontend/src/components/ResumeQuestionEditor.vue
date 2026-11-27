<script setup lang="ts">
import { onMounted, ref, useId } from 'vue'
import MarkdownContent from './MarkdownContent.vue'
import type { DirectoryOption } from '../resume/types'
const props = defineProps<{
  title?: string
  answer?: string
  directoryId?: string | null
  directories: DirectoryOption[]
  busy: boolean
  imageScope?: string
}>()
const emit = defineEmits<{
  save: [value: { title: string; answer: string; directory_id: string | null }]
  cancel: []
}>()
const title = ref(props.title || ''),
  answer = ref(props.answer || ''),
  directory = ref(props.directoryId || ''),
  preview = ref(false)
const id = useId()
const titleInput = ref<HTMLInputElement>()
onMounted(() => titleInput.value?.focus())
</script>
<template>
  <form
    class="resume-editor"
    @submit.prevent="emit('save', { title: title.trim(), answer, directory_id: directory || null })"
  >
    <label :for="id + '-title'">题目标题</label>
    <input
      :id="id + '-title'"
      ref="titleInput"
      v-model="title"
      required
      maxlength="3000"
      :disabled="busy"
    />
    <label :for="id + '-directory'">所属目录</label>
    <select :id="id + '-directory'" v-model="directory" :disabled="busy">
      <option value="">未分类</option>
      <option v-for="d in directories" :key="d.id" :value="d.id">{{ d.path }}</option>
    </select>
    <div class="resume-actions" aria-label="Markdown 编辑模式">
      <button type="button" :aria-pressed="!preview" @click="preview = false">编辑答案</button>
      <button type="button" :aria-pressed="preview" @click="preview = true">预览答案</button>
    </div>
    <label :for="id + '-answer'">Markdown 答案</label>
    <textarea
      v-show="!preview"
      :id="id + '-answer'"
      v-model="answer"
      rows="12"
      :disabled="busy"
      spellcheck="false"
    />
    <div v-if="preview" class="resume-preview">
      <MarkdownContent :content="answer || '暂无答案内容'" :image-scope="imageScope" />
    </div>
    <div class="resume-actions">
      <button class="primary" type="submit" :disabled="busy || !title.trim()">
        {{ busy ? '保存中…' : '保存题目' }}
      </button>
      <button type="button" :disabled="busy" @click="emit('cancel')">取消编辑</button>
    </div>
  </form>
</template>

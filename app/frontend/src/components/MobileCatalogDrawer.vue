<script setup lang="ts">
import { ref } from 'vue'
import { ListTree, X } from 'lucide-vue-next'
const dialog = ref<HTMLDialogElement>()
function close() {
  dialog.value?.close()
}
defineExpose({ close })
</script>
<template>
  <button class="mobile-catalog-button" @click="dialog?.showModal()">
    <ListTree :size="18" />浏览知识目录
  </button>
  <dialog ref="dialog" class="catalog-dialog" aria-label="知识目录">
    <div class="drawer-header">
      <strong>选择学习范围</strong
      ><button aria-label="关闭知识目录" @click="close"><X :size="20" /></button>
    </div>
    <slot :close="close" />
  </dialog>
</template>

<script setup lang="ts">
defineProps<{ message: string }>()
defineEmits<{ retry: []; dismiss: [] }>()
</script>
<template>
  <div role="alert" class="error-box">
    <span>{{ message }}</span
    ><button @click="$emit('retry')">重试</button
    ><button aria-label="关闭错误提示" @click="$emit('dismiss')">关闭</button>
  </div>
</template>

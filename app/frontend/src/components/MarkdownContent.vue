<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount, nextTick } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { safeExternalUrl } from '../utils/links'
const props = defineProps<{ content: string; imageScope?: string }>()
const copied = ref('')
type ImageInfo = { status: string; reason?: string; url?: string; width?: number; height?: number }
const images = ref<Record<string, ImageInfo>>({}),
  definitions = ref(''),
  loading = ref(false)
const failedUrls = ref(new Set<string>())
const zoom = ref<{ url: string; alt: string } | null>(null),
  closeButton = ref<HTMLButtonElement>()
let previousFocus: HTMLElement | null = null,
  oldOverflow = ''
const key = (value: string) => {
  try {
    return decodeURIComponent(value).replaceAll('\\', '/')
  } catch {
    return value
  }
}
const escape = (text: string) =>
  text
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
watch(
  () => props.imageScope,
  async (scope, _, onCleanup) => {
    images.value = {}
    definitions.value = ''
    loading.value = !!scope
    failedUrls.value = new Set()
    if (!scope) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    try {
      const response = await fetch('/api/images/resolve?scope=' + encodeURIComponent(scope), {
        signal: controller.signal,
      })
      if (!response.ok) throw new Error('图片关联暂不可用')
      const data = (await response.json()) as {
        references: Record<string, ImageInfo>
        definitions: string
      }
      if (controller.signal.aborted) return
      images.value = Object.fromEntries(
        Object.entries(data.references).map(([ref, value]) => [key(ref), value]),
      )
      definitions.value = data.definitions || ''
    } catch {
      /* A compact state is shown; no automatic retry loop. */
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  },
  { immediate: true },
)
const html = computed(() => {
  const renderer = new marked.Renderer()
  // Untrusted HTML never contains a live img src, even in detached parsing.
  renderer.image = ({ text, href }) =>
    `<span data-image-node="1" data-image-ref="${escape(href)}" data-image-alt="${escape(text)}"></span>`
  renderer.html = ({ text }) =>
    text.replace(/<img\b(?:[^"'<>]|"[^"]*"|'[^']*')*\/?>/gi, (tag) =>
      tag
        .replace(/^<img/i, '<span data-image-node="1"')
        .replace(/\bsrc\s*=/gi, 'data-image-ref=')
        .replace(/\balt\s*=/gi, 'data-image-alt=')
        .replace(/\/?\s*>$/, '></span>'),
    )
  const rendered = marked.parse(props.content + '\n\n' + definitions.value, {
    renderer,
    gfm: true,
    breaks: false,
    async: false,
  }) as string
  const clean = DOMPurify.sanitize(rendered, {
    FORBID_TAGS: [
      'script',
      'style',
      'iframe',
      'object',
      'embed',
      'form',
      'input',
      'button',
      'video',
      'audio',
      'img',
      'svg',
      'math',
      'picture',
      'source',
      'link',
      'meta',
    ],
    FORBID_ATTR: ['style', 'srcset', 'autofocus', 'id', 'name'],
  })
  const doc = new DOMParser().parseFromString(clean, 'text/html')
  doc.querySelectorAll<HTMLElement>('[data-image-node]').forEach((node) => {
    const reference = node.getAttribute('data-image-ref') || ''
    const alt = node.getAttribute('data-image-alt') || ''
    const info = images.value[key(reference)]
    if (
      info?.status === 'ready' &&
      info.url &&
      !failedUrls.value.has(info.url) &&
      /^\/api\/images\/img-[a-f0-9]{64}$/.test(info.url)
    ) {
      const img = doc.createElement('img')
      img.src = info.url
      img.alt = alt
      img.setAttribute('loading', 'lazy')
      img.setAttribute('decoding', 'async')
      if (info.width && info.height) {
        img.width = info.width
        img.height = info.height
      }
      const button = doc.createElement('button')
      button.type = 'button'
      button.className = 'markdown-image-button'
      button.setAttribute('aria-label', '放大图片：' + (alt || '原文插图'))
      button.append(img)
      node.replaceWith(button)
    } else {
      const note = doc.createElement('span')
      note.className = 'image-note'
      note.textContent =
        '原文插图' +
        (alt ? '（' + alt + '）' : '') +
        ' · ' +
        (info?.url && failedUrls.value.has(info.url)
          ? '图片加载失败，请恢复备份或重新补录'
          : loading.value
            ? '正在读取图片关联…'
            : info?.reason ||
              (/^(https?:|\/\/)/i.test(reference)
                ? '远程图片未导入'
                : '缺少随文图片，请导入带图 ZIP 或执行图片补录'))
      note.title = reference
      node.replaceWith(note)
    }
  })
  doc.querySelectorAll('a').forEach((a) => {
    if (!safeExternalUrl(a.getAttribute('href') || '')) a.removeAttribute('href')
    a.target = '_blank'
    a.rel = 'noopener noreferrer'
  })
  doc.querySelectorAll('pre').forEach((pre, i) => {
    const wrapper = doc.createElement('div')
    wrapper.className = 'code-block'
    pre.replaceWith(wrapper)
    const button = doc.createElement('button')
    button.textContent = '复制代码'
    button.dataset.copy = String(i)
    button.type = 'button'
    wrapper.append(button, pre)
  })
  doc.querySelectorAll('table').forEach((table) => {
    const wrapper = doc.createElement('div')
    wrapper.className = 'table-scroll'
    wrapper.tabIndex = 0
    wrapper.setAttribute('role', 'region')
    wrapper.setAttribute('aria-label', '表格，可横向滚动')
    table.replaceWith(wrapper)
    wrapper.append(table)
  })
  return doc.body.innerHTML
})
async function copy(event: MouseEvent) {
  const picture = (event.target as HTMLElement)
    .closest<HTMLButtonElement>('.markdown-image-button')
    ?.querySelector('img')
  if (picture) {
    previousFocus = document.activeElement as HTMLElement
    oldOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    zoom.value = { url: picture.getAttribute('src')!, alt: picture.alt }
    await nextTick()
    closeButton.value?.focus()
    return
  }
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('button[data-copy]')
  if (!button) return
  try {
    await navigator.clipboard.writeText(
      button.parentElement?.querySelector('code')?.textContent || '',
    )
    copied.value = '代码已复制'
  } catch {
    copied.value = '复制失败，请选择代码后手动复制'
  }
}
function closeZoom() {
  if (!zoom.value) return
  zoom.value = null
  document.body.style.overflow = oldOverflow
  previousFocus?.focus()
}
function keydown(event: KeyboardEvent) {
  if (!zoom.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    closeZoom()
  }
  if (event.key === 'Tab') {
    event.preventDefault()
    closeButton.value?.focus()
  }
}
document.addEventListener('keydown', keydown)
onBeforeUnmount(() => {
  closeZoom()
  document.removeEventListener('keydown', keydown)
})
function imageError(event: Event) {
  const img = event.target
  if (!(img instanceof HTMLImageElement)) return
  failedUrls.value = new Set([...failedUrls.value, img.getAttribute('src') || ''])
}
</script>
<template>
  <div class="markdown" v-html="html" @click="copy" @error.capture="imageError" />
  <span class="sr-only" role="status">{{ copied }}</span>
  <div
    v-if="zoom"
    class="image-lightbox"
    role="dialog"
    aria-modal="true"
    aria-label="图片放大预览"
    @click.self="closeZoom"
  >
    <button ref="closeButton" type="button" class="image-lightbox-close" @click="closeZoom">
      关闭预览（Esc）
    </button>
    <img :src="zoom.url" :alt="zoom.alt" @click.stop />
  </div>
</template>

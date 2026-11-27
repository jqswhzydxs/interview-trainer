import { mount, flushPromises } from '@vue/test-utils'
import { describe, it, expect, vi, afterEach } from 'vitest'
import MarkdownContent from './MarkdownContent.vue'

afterEach(() => vi.unstubAllGlobals())
const url = '/api/images/img-' + 'a'.repeat(64)
function resolver() {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        references: {
          '目录%20空格/图.png': { status: 'ready', url, width: 120, height: 60 },
          'missing.png': { status: 'missing', reason: '未找到本地图片' },
        },
        definitions: '[图]: <目录%20空格/图.png>',
      }),
    }),
  )
}
describe('managed markdown images', () => {
  it('renders inline, reference and HTML images only via a resolved resource', async () => {
    resolver()
    const wrapper = mount(MarkdownContent, {
      props: {
        imageScope: 'source:1',
        content:
          '前\n\n![一](<目录%20空格/图.png>)\n\n![二][图]\n\n<img src="目录 空格/图.png" onerror="alert(1)" width="99999">\n\n后',
      },
    })
    await flushPromises()
    expect(wrapper.findAll('.markdown img')).toHaveLength(3)
    for (const im of wrapper.findAll('.markdown img')) {
      expect(im.attributes('src')).toBe(url)
      expect(im.attributes('loading')).toBe('lazy')
      expect(im.attributes('onerror')).toBeUndefined()
      expect(im.attributes('width')).toBe('120')
    }
    await wrapper.find('img').trigger('click')
    expect(wrapper.find('[role="dialog"]').exists()).toBe(true)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    wrapper.unmount()
  })
  it('does not issue missing or third party image requests and handles load errors once', async () => {
    resolver()
    const wrapper = mount(MarkdownContent, {
      props: {
        imageScope: 'source:1',
        content:
          '![缺图](missing.png) ![远程](https://evil.test/x.png) ![坏](<目录%20空格/图.png>)',
      },
    })
    await flushPromises()
    expect(wrapper.findAll('.markdown img')).toHaveLength(1)
    expect(wrapper.text()).toContain('未找到本地图片')
    await wrapper.find('img').trigger('error')
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text()).toContain('图片加载失败')
    wrapper.unmount()
  })
})

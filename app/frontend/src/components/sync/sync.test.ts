import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { useSyncStore } from '../../stores/sync'
import MarkdownDiffViewer from './MarkdownDiffViewer.vue'
import MatchingResolutionPanel from './MatchingResolutionPanel.vue'
import SyncDialog from './SyncDialog.vue'
import type { SyncAnomaly, SyncRun } from '../../sync/types'

describe('sync decisions and safe diffs', () => {
  it('keeps the pending index notice visible after reopening the catalog', async () => {
    setActivePinia(createPinia())
    const sync = useSyncStore()
    sync.version = {
      version: 'published',
      status: 'latest',
      run_id: null,
      busy: false,
      last_sync_at: null,
      rag_index_status: 'pending',
    }
    const wrapper = mount(SyncDialog)
    expect(wrapper.find('.sync-rag-notice').text()).toBe('题库已更新，AI 索引待重建。')
    sync.version.rag_index_status = 'not_indexed'
    await wrapper.vm.$nextTick()
    expect(wrapper.find('.sync-rag-notice').exists()).toBe(false)
  })
  it('shows the finished current run without masking later file changes or historical selection', () => {
    setActivePinia(createPinia())
    const sync = useSyncStore()
    sync.version = {
      version: 'v',
      status: 'failed',
      run_id: 'r',
      busy: false,
      last_sync_at: null,
      rag_index_status: 'pending',
    }
    sync.run = { id: 'r', status: 'ready' } as SyncRun
    expect(sync.status).toBe('ready')
    sync.run.status = 'no_changes'
    sync.version.status = 'changed'
    expect(sync.status).toBe('changed')
    sync.run = { id: 'historical', status: 'failed' } as SyncRun
    sync.version.status = 'latest'
    expect(sync.status).toBe('latest')
  })
  it('renders HTML and scripts as literal diff text', () => {
    const diff = '+<script>window.pwned=true</script>\n+<img src=x onerror=alert(1)>'
    const wrapper = mount(MarkdownDiffViewer, { props: { diff } })
    expect(wrapper.text()).toContain('<script>window.pwned=true</script>')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.findAll('.diff-added')).toHaveLength(2)
  })
  it('requires an explicit old UID when several identities are plausible', async () => {
    const anomaly: SyncAnomaly = {
      id: 1,
      key: 'matching:x',
      kind: 'title_matching',
      blocking: true,
      resolved: false,
      details: {
        old_questions: [
          { question_uid: 'q-a', title: '旧题 A', sources: [] },
          { question_uid: 'q-b', title: '旧题 B', sources: [] },
        ],
        candidate: {
          candidate_id: 'c-new',
          title: '新题干',
          source: { file: 'Java.md', line: 10, section: 'Java', raw: '原文' },
        },
      },
    }
    const wrapper = mount(MatchingResolutionPanel, { props: { anomaly, busy: false } })
    const same = wrapper.findAll('button').find((b) => b.text() === '同一道题')!
    expect(same.attributes('disabled')).toBeDefined()
    await wrapper.findAll('input[type=radio]')[1]!.setValue()
    await same.trigger('click')
    expect(wrapper.emitted('resolve')![0]![0]).toMatchObject({
      anomaly_key: 'matching:x',
      action: 'same',
      question_uid: 'q-b',
    })
  })
  it('requires selecting the candidate source positions and preserves defer', async () => {
    const anomaly: SyncAnomaly = {
      id: 2,
      key: 'locations:x',
      kind: 'multiple_locations',
      blocking: true,
      resolved: false,
      details: {
        old_question: { question_uid: 'q-a', title: '旧题', sources: [] },
        candidates: [
          {
            candidate_id: 'c1',
            title: '候选 1',
            source: { file: 'Java.md', line: 1, raw: '原文 1' },
          },
          {
            candidate_id: 'c2',
            title: '候选 2',
            source: { file: 'Java.md', line: 5, raw: '原文 2' },
          },
        ],
      },
    }
    const wrapper = mount(MatchingResolutionPanel, { props: { anomaly, busy: false } })
    const same = wrapper.findAll('button').find((b) => b.text() === '同一道题')!
    expect(same.attributes('disabled')).toBeDefined()
    await wrapper.findAll('input[type=checkbox]')[1]!.setValue(true)
    await same.trigger('click')
    expect(wrapper.emitted('resolve')![0]![0]).toMatchObject({
      candidate_ids: ['c2'],
      question_uid: 'q-a',
    })
    await wrapper
      .findAll('button')
      .find((b) => b.text() === '暂不处理')!
      .trigger('click')
    expect(wrapper.emitted('resolve')![1]![0]).toMatchObject({ action: 'defer' })
  })
})

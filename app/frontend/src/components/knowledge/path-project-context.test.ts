import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { projectFixture } from '../../knowledge/path-project-test-fixture'
import PathProjectContext from './PathProjectContext.vue'

describe('project context renders published source DTOs', () => {
  for (const scope of ['public', 'resume:owner-a']) for (const state of ['current', 'unavailable', 'withdrawn']) for (const merged of [false, true]) {
    it(`${scope} ${state} merged=${merged}: preserves sources/status and has no practice action`, () => {
      const dag = projectFixture(scope, state, merged), original = JSON.stringify(dag)
      const wrapper = mount(PathProjectContext, { props: { dag } })
      expect(wrapper.get('[data-project-state]').attributes('data-project-state')).toBe(state)
      expect(wrapper.text()).toContain('不计入题目覆盖或掌握证据')
      expect(wrapper.text()).toContain('项目通过事务处理重试（合成关系说明）')
      expect(wrapper.text()).toContain('合成项目原文：处理事务与重试。')
      expect(wrapper.text()).toContain('合成关系来源原句')
      expect(wrapper.text()).toContain('review-项目P'); expect(wrapper.text()).toContain('review-P-K')
      expect(wrapper.text()).toContain('项目P@1'); expect(wrapper.text()).toContain('P-K@1')
      expect(wrapper.text()).toContain(scope)
      if (state === 'unavailable') expect(wrapper.text()).toContain('失效原因：SOURCE_STALE')
      if (state === 'withdrawn') {
        expect(wrapper.text()).toContain('不作为当前有效的项目涉及')
        expect(wrapper.find('[data-project-state="current"]').exists()).toBe(false)
      }
      if (merged) { expect(wrapper.text()).toContain('原始终点 合成旧知识'); expect(wrapper.text()).toContain('合并后对应 合成知识K') }
      expect(wrapper.findAll('button, a').length).toBe(0)
      expect(JSON.stringify(dag)).toBe(original)
      wrapper.unmount()
    })
  }
  it('renders no section without a project context', () => {
    const dag = projectFixture(); dag.nodes = dag.nodes.filter(n => n.kind !== 'project'); dag.relations = []
    const wrapper = mount(PathProjectContext, { props: { dag } })
    expect(wrapper.find('section').exists()).toBe(false); wrapper.unmount()
  })
})

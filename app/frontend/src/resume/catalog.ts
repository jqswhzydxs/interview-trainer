import type { TreeNode } from '../types'
import { directoryOptions, type ResumeDirectory, type ResumeQuestion } from './types'

// Adapt the private notebook to the same display tree without using global question IDs.
export function resumeCatalog(
  directories: ResumeDirectory[],
  questions: ResumeQuestion[],
): TreeNode[] {
  const ordered = directoryOptions(directories)
  const nodes = new Map<string, TreeNode>(
    ordered.map((d) => [
      d.id,
      {
        id: d.id,
        name: d.name,
        ids: [],
        children: [],
        kind: 'node',
      },
    ]),
  )
  const uncategorized: TreeNode = {
    id: 'uncategorized',
    name: '未分类',
    ids: [],
    children: [],
    kind: 'node',
  }
  const roots = [uncategorized]
  for (const d of ordered) {
    const node = nodes.get(d.id)!
    const parent = d.parent_id ? nodes.get(d.parent_id) : undefined
    if (parent) parent.children.push(node)
    else roots.push(node)
  }
  for (const q of [...questions].sort(
    (a, b) => a.position - b.position || a.id.localeCompare(b.id),
  )) {
    const node = q.directory_id ? nodes.get(q.directory_id) : undefined
    ;(node || uncategorized).ids.push(q.id)
  }
  // Children appear after their parents in directoryOptions; accumulate counts from the leaves.
  for (const d of [...ordered].reverse()) {
    if (d.parent_id) nodes.get(d.parent_id)?.ids.push(...nodes.get(d.id)!.ids)
  }
  return roots
}

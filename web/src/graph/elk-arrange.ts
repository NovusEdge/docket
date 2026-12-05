import type { ElkNode } from 'elkjs/lib/elk-api'
import { areaGroups } from './areas'
import { spanningTree } from './arrange'
import { CARD, edgeId, layered, type GraphInput } from './elk-input'

export const AREA_PREFIX = 'area:'
const AREA_PADDING = '[top=48,left=16,bottom=16,right=16]'

/**
 * Each area is laid out on its own and the boxes are packed. A single layered run over compound nodes
 * (INCLUDE_CHILDREN) interleaved the boxes into one sprawling stack, so it was dropped; edges between areas
 * are left to the caller to draw.
 */
export function toElkAreas(input: GraphInput, dir: 'RIGHT' | 'DOWN', aspect: number): ElkNode {
  const groups = areaGroups(input).sort((a, b) => b.ids.length - a.ids.length)
  const areaOfId = new Map(groups.flatMap(g => g.ids.map(id => [id, g.label] as const)))
  return {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'rectpacking',
      'elk.aspectRatio': String(aspect),
      'elk.spacing.nodeNode': '40',
      'elk.hierarchyHandling': 'SEPARATE_CHILDREN',
      'elk.rectpacking.packing.compaction.iterative': 'true',
    },
    children: groups.map(g => ({
      id: AREA_PREFIX + g.label,
      layoutOptions: { ...layered(dir, 1.6), 'elk.padding': AREA_PADDING },
      children: g.ids.map(id => ({ id, width: CARD.w, height: CARD.h })),
      edges: input.links
        .filter(l => areaOfId.get(l.from) === g.label && areaOfId.get(l.to) === g.label)
        .map(l => ({ id: edgeId(l), sources: [l.to], targets: [l.from] })),
    })),
  }
}

/** ELK's radial layout takes a tree, so it gets a spanning tree rooted at `root`; the other links are drawn afterwards. */
export function toElkRadial(input: GraphInput, root: string): ElkNode {
  const ids = [root, ...input.nodes.map(r => r.id).filter(id => id !== root)]
  return {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'radial',
      'elk.radial.radius': '300',
      'elk.spacing.nodeNode': '24',
      'elk.radial.compactor': 'WEDGE_COMPACTION',
      'elk.radial.centerOnRoot': 'true',
      'elk.radial.optimizeCrossings': 'true',
    },
    children: ids.map(id => ({ id, width: CARD.w, height: CARD.h })),
    edges: spanningTree(input, root).map(e => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  }
}

/**
 * Components are laid out separately and packed to the window's aspect ratio. ELK's force engine was tried and
 * spread this ledger over 13000 px with the same clusters, so stress stays.
 */
export function toElkOrganic(input: GraphInput, aspect: number): ElkNode {
  return {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'stress',
      'elk.separateConnectedComponents': 'true',
      'elk.spacing.componentComponent': '60',
      'elk.aspectRatio': String(aspect),
      'elk.spacing.nodeNode': '40',
      // At the default of 100 the cards, which stress treats as points, land on top of each other.
      'elk.stress.desiredEdgeLength': '300',
    },
    children: input.nodes.map(r => ({ id: r.id, width: CARD.w, height: CARD.h })),
    edges: input.links.map(l => ({ id: edgeId(l), sources: [l.to], targets: [l.from] })),
  }
}

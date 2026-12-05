import type { ElkNode } from 'elkjs/lib/elk-api'
import { CARD, edgeId, type GraphInput } from './elk-input'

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

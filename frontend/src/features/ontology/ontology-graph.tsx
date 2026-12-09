import '@xyflow/react/dist/style.css'
import {
  Background, BackgroundVariant, BaseEdge, Controls, EdgeLabelRenderer, Handle, MarkerType, Position, ReactFlow,
  getBezierPath, useEdgesState, useNodesState,
  type Connection, type Edge, type EdgeProps, type Node, type NodeProps,
} from '@xyflow/react'
import { KeyRound, Link2 } from 'lucide-react'
import { useEffect, useMemo } from 'react'
import type { Concept, Relationship } from '@/lib/api/client'
import { cn } from '@/lib/utils'
import { cardinalityLabel } from './cardinality'

type ConceptNodeData = { concept: Concept; selected: boolean }
type RelEdgeData = { relationship: Relationship; selected: boolean }
type ConceptNode = Node<ConceptNodeData, 'concept'>
type RelEdge = Edge<RelEdgeData, 'relationship'>

function ConceptNodeView({ data }: NodeProps<ConceptNode>) {
  const c = data.concept
  const key = c.properties.find((p) => p.is_key)
  const approved = c.mapped_fields?.filter((f) => f.status === 'approved').length ?? 0
  const sources = new Set(c.mapped_fields?.filter((f) => f.status === 'approved').map((f) => f.connector_name))
  return (
    <div className={cn('w-60 rounded-2xl border bg-white/95 shadow-soft backdrop-blur transition-all', data.selected ? 'border-primary/60 shadow-glow ring-4 ring-primary/15' : 'border-border hover:border-primary/30 hover:shadow-lift')}>
      <Handle type="target" position={Position.Left} className="!h-3 !w-3 !border-2 !border-white !bg-primary" />
      <div className="rounded-t-2xl bg-[linear-gradient(135deg,var(--color-obsidian-2),var(--color-obsidian))] px-4 py-3">
        <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#A9B6F2]">Concept</p>
        <p className="mt-0.5 text-[15px] font-semibold text-white">{c.name}</p>
      </div>
      <div className="space-y-2.5 px-4 py-3">
        {c.aliases.length > 0 && (
          <div className="flex flex-wrap gap-1">{c.aliases.map((a) => <span key={a} className="rounded-full bg-secondary px-2 py-0.5 text-[10px] font-medium text-secondary-foreground">{a}</span>)}</div>
        )}
        <ul className="space-y-0.5 font-mono text-[11px] text-muted-foreground">
          {c.properties.slice(0, 5).map((p) => (
            <li key={p.name} className="flex items-center justify-between gap-2">
              <span className={cn('flex items-center gap-1 truncate', p.is_key && 'font-semibold text-foreground')}>{p.is_key && <KeyRound className="h-3 w-3 text-primary" />}{p.name}</span>
              <span className="text-[10px] text-muted-foreground/70">{p.type}</span>
            </li>
          ))}
          {c.properties.length > 5 && <li className="text-[10px]">+{c.properties.length - 5} more</li>}
        </ul>
        <div className="flex items-center gap-1.5 border-t border-border/70 pt-2 text-[10.5px] text-muted-foreground">
          <Link2 className="h-3 w-3" />
          {approved ? `${approved} approved fields from ${sources.size} source${sources.size === 1 ? '' : 's'}` : key ? 'No approved mappings yet' : 'No key property'}
        </div>
      </div>
      <Handle type="source" position={Position.Right} className="!h-3 !w-3 !border-2 !border-white !bg-primary" />
    </div>
  )
}

function RelationshipEdgeView({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data, markerEnd }: EdgeProps<RelEdge>) {
  const [path, labelX, labelY] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition })
  const r = data?.relationship
  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} style={{ stroke: data?.selected ? 'var(--color-primary)' : '#9aa5cf', strokeWidth: data?.selected ? 2.5 : 1.75 }} />
      <EdgeLabelRenderer>
        <div style={{ transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)` }}
          className={cn('nodrag nopan pointer-events-auto absolute cursor-pointer rounded-full border bg-white px-2.5 py-1 text-[11px] font-medium shadow-soft', data?.selected ? 'border-primary text-primary' : 'border-border text-foreground')}>
          {r?.name}<span className="ml-1.5 text-[10px] text-muted-foreground">{r ? cardinalityLabel(r.cardinality) : ''}</span>
        </div>
      </EdgeLabelRenderer>
    </>
  )
}

const nodeTypes = { concept: ConceptNodeView }
const edgeTypes = { relationship: RelationshipEdgeView }

export type Selection = { kind: 'concept' | 'relationship'; id: string } | null

export function OntologyGraph({ concepts, relationships, selection, onSelect, onConnect, onMoved, editable }: {
  concepts: Concept[]; relationships: Relationship[]; selection: Selection; onSelect: (s: Selection) => void
  onConnect: (sourceId: string, targetId: string) => void; onMoved: (positions: { id: string; x: number; y: number }[]) => void; editable: boolean
}) {
  const initialNodes = useMemo<ConceptNode[]>(() => concepts.map((c) => ({
    id: c.id, type: 'concept', position: { x: c.position_x, y: c.position_y },
    data: { concept: c, selected: selection?.kind === 'concept' && selection.id === c.id },
  })), [concepts, selection])
  const initialEdges = useMemo<RelEdge[]>(() => relationships.map((r) => ({
    id: r.id, source: r.source_concept_id, target: r.target_concept_id, type: 'relationship',
    markerEnd: { type: MarkerType.ArrowClosed, color: '#7d89bd', width: 18, height: 18 },
    data: { relationship: r, selected: selection?.kind === 'relationship' && selection.id === r.id },
  })), [relationships, selection])
  const [nodes, setNodes, onNodesChange] = useNodesState<ConceptNode>(initialNodes)
  const [edges, setEdges, onEdgesChange] = useEdgesState<RelEdge>(initialEdges)
  useEffect(() => setNodes(initialNodes), [initialNodes, setNodes])
  useEffect(() => setEdges(initialEdges), [initialEdges, setEdges])

  return (
    <ReactFlow
      nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
      onNodesChange={onNodesChange} onEdgesChange={onEdgesChange}
      nodesDraggable={editable} nodesConnectable={editable} elementsSelectable
      onNodeClick={(_, n) => onSelect({ kind: 'concept', id: n.id })}
      onEdgeClick={(_, e) => onSelect({ kind: 'relationship', id: e.id })}
      onPaneClick={() => onSelect(null)}
      onConnect={(c: Connection) => c.source && c.target && onConnect(c.source, c.target)}
      onNodeDragStop={(_, __, moved) => onMoved(moved.map((n) => ({ id: n.id, x: n.position.x, y: n.position.y })))}
      deleteKeyCode={null}
      fitView fitViewOptions={{ padding: 0.25 }} minZoom={0.3} maxZoom={1.6}
      proOptions={{ hideAttribution: true }}
    >
      <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} color="#c9cfe6" />
      <Controls showInteractive={false} className="!rounded-xl !border !border-border !shadow-soft" />
    </ReactFlow>
  )
}

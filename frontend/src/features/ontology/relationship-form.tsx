import { Save, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Field } from '@/components/common/field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import type { Concept, Relationship } from '@/lib/api/client'
import { useApiMutation } from '@/lib/api/hooks'
import { CARDINALITY } from './cardinality'

type Draft = { source_concept_id: string; target_concept_id: string; name: string; cardinality: string; description: string; source_property: string; target_property: string }

export function RelationshipForm({ concepts, relationship, initial, isAdmin, onDone }: {
  concepts: Concept[]; relationship?: Relationship; initial?: Partial<Draft>; isAdmin: boolean; onDone: () => void
}) {
  const [d, setD] = useState<Draft>({
    source_concept_id: relationship?.source_concept_id ?? initial?.source_concept_id ?? concepts[0]?.id ?? '',
    target_concept_id: relationship?.target_concept_id ?? initial?.target_concept_id ?? concepts[1]?.id ?? '',
    name: relationship?.name ?? '', cardinality: relationship?.cardinality ?? 'one_to_many', description: relationship?.description ?? '',
    source_property: relationship?.source_property ?? '', target_property: relationship?.target_property ?? '',
  })
  const src = concepts.find((c) => c.id === d.source_concept_id)
  const tgt = concepts.find((c) => c.id === d.target_concept_id)
  const join = d.source_property && d.target_property ? { source_property: d.source_property, target_property: d.target_property } : { source_property: null, target_property: null }
  const save = useApiMutation<void, Relationship>(
    () => relationship
      ? { path: `/ontology/relationships/${relationship.id}`, method: 'PATCH', body: { name: d.name, cardinality: d.cardinality, description: d.description, ...join } }
      : { path: '/ontology/relationships', body: { ...d, ...join } },
    { success: (r) => `Relationship "${r.name}" saved.`, onSuccess: onDone },
  )
  const del = useApiMutation<void>(() => ({ path: `/ontology/relationships/${relationship?.id}`, method: 'DELETE' }), { success: () => 'Relationship deleted.', onSuccess: onDone })
  const set = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setD((x) => ({ ...x, [k]: e.target.value, ...(k === 'source_concept_id' ? { source_property: '' } : k === 'target_concept_id' ? { target_property: '' } : {}) }))
  const ro = !isAdmin

  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
      <div className="grid grid-cols-2 gap-3">
        <Field label="From" htmlFor="rel-src"><Select id="rel-src" disabled={!!relationship || ro} value={d.source_concept_id} onChange={set('source_concept_id')}>{concepts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
        <Field label="To" htmlFor="rel-tgt"><Select id="rel-tgt" disabled={!!relationship || ro} value={d.target_concept_id} onChange={set('target_concept_id')}>{concepts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Name" htmlFor="rel-name"><Input id="rel-name" required disabled={ro} value={d.name} onChange={set('name')} placeholder="has orders" /></Field>
        <Field label="Cardinality" htmlFor="rel-card"><Select id="rel-card" disabled={ro} value={d.cardinality} onChange={set('cardinality')}>{Object.entries(CARDINALITY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
      </div>
      <Field label="Joined on" hint={`Records relate when ${src?.name ?? 'source'}.${d.source_property || '…'} equals ${tgt?.name ?? 'target'}.${d.target_property || '…'}. Leave both empty for a conceptual link.`}>
        <div className="grid grid-cols-2 gap-3">
          <Select aria-label="Source property" disabled={ro} value={d.source_property} onChange={set('source_property')}><option value="">—</option>{src?.properties.map((p) => <option key={p.name}>{p.name}</option>)}</Select>
          <Select aria-label="Target property" disabled={ro} value={d.target_property} onChange={set('target_property')}><option value="">—</option>{tgt?.properties.map((p) => <option key={p.name}>{p.name}</option>)}</Select>
        </div>
      </Field>
      <Field label="Description" htmlFor="rel-desc"><Input id="rel-desc" disabled={ro} value={d.description} onChange={set('description')} /></Field>
      {isAdmin && (
        <div className="flex items-center justify-between border-t border-border/70 pt-4">
          {relationship ? <Button type="button" variant="ghost" size="sm" className="text-destructive hover:bg-destructive/10" disabled={del.isPending} onClick={() => { if (window.confirm(`Delete "${relationship.name}"?`)) del.mutate() }}><Trash2 />Delete</Button> : <span />}
          <Button type="submit" variant="brand" size="sm" disabled={save.isPending || !d.name.trim() || (!relationship && d.source_concept_id === d.target_concept_id && !d.name)}><Save />{relationship ? 'Save changes' : 'Add relationship'}</Button>
        </div>
      )}
    </form>
  )
}

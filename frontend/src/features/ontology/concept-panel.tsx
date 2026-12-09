import { KeyRound, Plus, Save, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { Field } from '@/components/common/field'
import { ConnectorIcon } from '@/components/common/status'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import type { Concept, ConceptProperty, Relationship } from '@/lib/api/client'
import { useApiMutation } from '@/lib/api/hooks'

const PROPERTY_TYPES = ['identifier', 'string', 'number', 'integer', 'boolean', 'datetime'] as const

export function AliasEditor({ value, onChange, disabled }: { value: string[]; onChange: (v: string[]) => void; disabled?: boolean }) {
  const [text, setText] = useState('')
  const add = () => {
    const t = text.trim()
    if (t && !value.some((a) => a.toLowerCase() === t.toLowerCase())) onChange([...value, t])
    setText('')
  }
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1.5">
        {value.length === 0 && <span className="text-xs text-muted-foreground">No aliases</span>}
        {value.map((a) => (
          <Badge key={a} variant="secondary" className="gap-1 pr-1">
            {a}
            {!disabled && <button type="button" aria-label={`Remove alias ${a}`} onClick={() => onChange(value.filter((x) => x !== a))} className="rounded-full p-0.5 hover:bg-primary/15"><X className="h-3 w-3" /></button>}
          </Badge>
        ))}
      </div>
      {!disabled && (
        <div className="flex gap-2">
          <Input aria-label="New alias" className="h-8 text-xs" value={text} placeholder="Add an alias, e.g. Client" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add() } }} />
          <Button type="button" variant="outline" size="sm" onClick={add} disabled={!text.trim()}><Plus />Add</Button>
        </div>
      )}
    </div>
  )
}

export function PropertyEditor({ value, onChange, disabled }: { value: ConceptProperty[]; onChange: (v: ConceptProperty[]) => void; disabled?: boolean }) {
  const set = (i: number, patch: Partial<ConceptProperty>) => onChange(value.map((p, j) => (i === j ? { ...p, ...patch } : patch.is_key ? { ...p, is_key: false } : p)))
  return (
    <div className="space-y-2">
      {value.map((p, i) => (
        <div key={i} className="grid grid-cols-[1fr_110px_auto] items-center gap-2 rounded-lg border border-border/80 bg-white/70 p-2">
          <Input aria-label="Property name" className="h-8 font-mono text-xs" disabled={disabled} value={p.name} pattern="[a-z][a-z0-9_]*" title="lowercase letters, digits and underscores" onChange={(e) => set(i, { name: e.target.value })} />
          <Select aria-label="Property type" className="h-8 text-xs" disabled={disabled} value={p.type} onChange={(e) => set(i, { type: e.target.value as ConceptProperty['type'] })}>
            {PROPERTY_TYPES.map((t) => <option key={t}>{t}</option>)}
          </Select>
          <div className="flex items-center gap-1">
            <button type="button" disabled={disabled} title={p.is_key ? 'Key property' : 'Make key property'} aria-pressed={p.is_key} onClick={() => set(i, { is_key: !p.is_key })}
              className={`rounded-md p-1.5 ${p.is_key ? 'bg-primary/10 text-primary' : 'text-muted-foreground/50 hover:text-foreground'}`}><KeyRound className="h-3.5 w-3.5" /></button>
            <button type="button" disabled={disabled} title={p.required ? 'Required' : 'Optional'} aria-pressed={p.required} onClick={() => set(i, { required: !p.required })}
              className={`rounded-md px-1.5 py-1 text-[10px] font-semibold ${p.required ? 'bg-primary/10 text-primary' : 'text-muted-foreground/60 hover:text-foreground'}`}>REQ</button>
            {!disabled && <button type="button" aria-label={`Remove ${p.name}`} onClick={() => onChange(value.filter((_, j) => j !== i))} className="rounded-md p-1.5 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"><Trash2 className="h-3.5 w-3.5" /></button>}
          </div>
        </div>
      ))}
      {!disabled && <Button type="button" variant="outline" size="sm" onClick={() => onChange([...value, { name: '', type: 'string', description: '', required: false, is_key: false }])}><Plus />Add property</Button>}
    </div>
  )
}

export function ConceptPanel({ concept, relationships, isAdmin, onDeleted }: { concept: Concept; relationships: Relationship[]; isAdmin: boolean; onDeleted: () => void }) {
  const [name, setName] = useState(concept.name)
  const [description, setDescription] = useState(concept.description)
  const [aliases, setAliases] = useState<string[]>(concept.aliases)
  const [props, setProps] = useState<ConceptProperty[]>(concept.properties)
  const save = useApiMutation<void, Concept>(
    () => ({ path: `/ontology/concepts/${concept.id}`, method: 'PATCH', body: { name, description, aliases, properties: props } }),
    { success: (c) => `${c.name} saved.` },
  )
  const del = useApiMutation<void>(() => ({ path: `/ontology/concepts/${concept.id}`, method: 'DELETE' }), { success: () => `${concept.name} deleted.`, onSuccess: onDeleted })
  const relCount = relationships.filter((r) => r.source_concept_id === concept.id || r.target_concept_id === concept.id).length
  const approvedCount = concept.mapped_fields?.filter((f) => f.status === 'approved').length ?? 0
  const deleteBlock = relCount ? 'Delete its relationships first.' : approvedCount ? 'Revoke its approved mappings first.' : null
  const dirty = name !== concept.name || description !== concept.description || JSON.stringify(aliases) !== JSON.stringify(concept.aliases) || JSON.stringify(props) !== JSON.stringify(concept.properties)

  return (
    <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
      <div>
        <p className="eyebrow text-primary">Concept</p>
        {isAdmin ? <Input aria-label="Concept name" className="mt-1.5 text-base font-semibold" required value={name} onChange={(e) => setName(e.target.value)} />
          : <h3 className="mt-1 text-lg font-semibold">{concept.name}</h3>}
      </div>
      <Field label="Description" htmlFor="concept-desc">
        {isAdmin ? <Textarea id="concept-desc" className="min-h-16" value={description} onChange={(e) => setDescription(e.target.value)} /> : <p className="text-sm text-muted-foreground">{concept.description || '—'}</p>}
      </Field>
      <Field label="Aliases" hint="Other names for this concept in source systems or questions."><AliasEditor value={aliases} onChange={setAliases} disabled={!isAdmin} /></Field>
      <Field label="Properties" hint="The key property identifies a record. Required properties must be present for a record to count as complete.">
        <PropertyEditor value={props} onChange={setProps} disabled={!isAdmin} />
      </Field>
      <div className="space-y-2">
        <p className="text-sm font-medium">Mapped source fields</p>
        {!concept.mapped_fields?.length && <p className="text-xs text-muted-foreground">No source fields are mapped to {concept.name} yet.</p>}
        <ul className="space-y-1.5">
          {concept.mapped_fields?.map((f) => (
            <li key={f.mapping_id} className="flex items-center justify-between gap-2 rounded-lg border border-border/70 bg-white/70 px-2.5 py-1.5 text-xs">
              <span className="flex min-w-0 items-center gap-1.5"><ConnectorIcon type={f.connector_type as never} className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                <span className="truncate font-mono">{f.dataset}.{f.source_field}</span><span className="text-muted-foreground">→ {f.property_name}</span></span>
              <Badge variant={f.status === 'approved' ? 'success' : 'warning'} className="px-1.5 text-[10px]">{f.status}</Badge>
            </li>
          ))}
        </ul>
      </div>
      {isAdmin && (
        <div className="flex items-center justify-between gap-2 border-t border-border/70 pt-4">
          <Button type="button" variant="ghost" size="sm" className="text-destructive hover:bg-destructive/10" disabled={!!deleteBlock || del.isPending} title={deleteBlock ?? undefined}
            onClick={() => { if (window.confirm(`Delete ${concept.name}? Its pending mapping suggestions are removed too.`)) del.mutate() }}><Trash2 />Delete</Button>
          <Button type="submit" variant="brand" size="sm" disabled={!dirty || save.isPending}><Save />Save changes</Button>
        </div>
      )}
      {isAdmin && deleteBlock && <p className="text-[11px] text-muted-foreground">Delete is unavailable: {deleteBlock}</p>}
    </form>
  )
}

export function NewConceptForm({ onCreated }: { onCreated: (c: Concept) => void }) {
  const [name, setName] = useState('')
  const [aliases, setAliases] = useState<string[]>([])
  const [props, setProps] = useState<ConceptProperty[]>([{ name: '', type: 'identifier', description: '', required: true, is_key: true }])
  const create = useApiMutation<void, Concept>(
    () => ({ path: '/ontology/concepts', body: { name, aliases, properties: props.filter((p) => p.name), position_x: 300 + Math.random() * 120, position_y: 520 } }),
    { success: (c) => `${c.name} added.`, onSuccess: onCreated },
  )
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
      <Field label="Name" htmlFor="new-concept-name"><Input id="new-concept-name" required autoFocus pattern="[A-Za-z][A-Za-z0-9 _\-]*" value={name} onChange={(e) => setName(e.target.value)} placeholder="Product" /></Field>
      <Field label="Aliases"><AliasEditor value={aliases} onChange={setAliases} /></Field>
      <Field label="Properties"><PropertyEditor value={props} onChange={setProps} /></Field>
      <p className="text-xs text-muted-foreground">New concepts start without mappings. Map source fields to them on the Mappings tab.</p>
      <div className="flex justify-end"><Button type="submit" variant="brand" disabled={create.isPending || !name}>Add concept</Button></div>
    </form>
  )
}

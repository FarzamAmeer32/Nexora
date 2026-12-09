import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Check, CheckCheck, GitPullRequestArrow, Pencil, Plus, Undo2, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Field } from '@/components/common/field'
import { EmptyState, ErrorState } from '@/components/common/states'
import { ConnectorIcon } from '@/components/common/status'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { api, type Concept, type Mapping, type SchemaDetail, type SchemaSummary } from '@/lib/api/client'
import { useApiMutation } from '@/lib/api/hooks'
import { cn, formatDateTime } from '@/lib/utils'

type StatusFilter = 'suggested' | 'approved' | 'rejected' | 'all'

function TargetPicker({ concepts, conceptId, property, onChange }: { concepts: Concept[]; conceptId: string; property: string; onChange: (c: string, p: string) => void }) {
  const concept = concepts.find((c) => c.id === conceptId)
  return (
    <div className="flex items-center gap-1.5">
      <Select aria-label="Concept" className="h-8 w-32 text-xs" value={conceptId} onChange={(e) => onChange(e.target.value, concepts.find((c) => c.id === e.target.value)?.properties[0]?.name ?? '')}>
        {concepts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </Select>
      <Select aria-label="Property" className="h-8 w-36 text-xs" value={property} onChange={(e) => onChange(conceptId, e.target.value)}>
        {concept?.properties.map((p) => <option key={p.name}>{p.name}</option>)}
      </Select>
    </div>
  )
}

function MappingRow({ m, concepts, isAdmin }: { m: Mapping; concepts: Concept[]; isAdmin: boolean }) {
  const [editing, setEditing] = useState(false)
  const [target, setTarget] = useState({ concept: m.concept_id, property: m.property_name })
  const approve = useApiMutation<void, Mapping>(() => ({ path: `/mappings/${m.id}/approve`, body: {} }), { success: (r) => `Approved ${r.source_field} → ${r.concept_name}.${r.property_name}.` })
  const reject = useApiMutation<void, Mapping>(() => ({ path: `/mappings/${m.id}/reject`, body: {} }), { success: () => (m.status === 'approved' ? 'Mapping revoked.' : 'Suggestion rejected.') })
  const edit = useApiMutation<void, Mapping>(() => ({ path: `/mappings/${m.id}`, method: 'PATCH', body: { concept_id: target.concept, property_name: target.property } }), {
    success: () => 'Mapping changed. Approve it to put it into use.', onSuccess: () => setEditing(false),
  })
  const busy = approve.isPending || reject.isPending || edit.isPending
  return (
    <TableRow className={cn(m.status === 'rejected' && 'opacity-60')}>
      <TableCell>
        <div className="flex items-center gap-2">
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-muted"><ConnectorIcon type={m.connector_type as never} className="h-3.5 w-3.5 text-muted-foreground" /></span>
          <div className="min-w-0">
            <p className="font-mono text-[13px] font-medium">{m.dataset}.<span className="text-primary">{m.source_field}</span></p>
            <p className="truncate text-[11px] text-muted-foreground">{m.connector_name} · {m.source_type ?? 'unknown type'}{m.sample_values?.length ? ` · e.g. ${m.sample_values.slice(0, 2).map((v) => JSON.stringify(v)).join(', ')}` : ''}</p>
            {!m.field_in_current_schema && <p className="text-[11px] text-warning">Field is missing from the latest schema version</p>}
            <p className="mt-1 max-w-xl text-[11px] leading-snug text-muted-foreground/90">{m.rationale}</p>
          </div>
        </div>
      </TableCell>
      <TableCell className="text-muted-foreground"><ArrowRight className="h-4 w-4" /></TableCell>
      <TableCell>
        {editing ? <TargetPicker concepts={concepts} conceptId={target.concept} property={target.property} onChange={(c, p) => setTarget({ concept: c, property: p })} />
          : <p className="text-[13px]"><span className="font-semibold">{m.concept_name}</span>.<span className="font-mono">{m.property_name}</span></p>}
      </TableCell>
      <TableCell className="tabular text-xs">{m.confidence == null ? <span className="text-muted-foreground">manual</span> : `${Math.round(m.confidence * 100)}%`}</TableCell>
      <TableCell>
        <Badge variant={m.status === 'approved' ? 'success' : m.status === 'rejected' ? 'muted' : 'warning'} className="px-2 text-[10px]">{m.status}</Badge>
        {m.reviewed_by && <p className="mt-1 whitespace-nowrap text-[10.5px] text-muted-foreground" title={formatDateTime(m.reviewed_at)}>by {m.reviewed_by.split('@')[0]}</p>}
      </TableCell>
      {isAdmin && (
        <TableCell className="text-right">
          <div className="flex justify-end gap-1.5 whitespace-nowrap">
            {editing ? (
              <>
                <Button variant="ghost" size="sm" onClick={() => setEditing(false)}>Cancel</Button>
                <Button variant="default" size="sm" disabled={busy} onClick={() => edit.mutate()}>Save</Button>
              </>
            ) : (
              <>
                {m.status !== 'approved' && <Button variant="brand" size="sm" disabled={busy} onClick={() => approve.mutate()}><Check />Approve</Button>}
                {m.status === 'suggested' && <Button variant="outline" size="sm" disabled={busy} onClick={() => reject.mutate()}><X />Reject</Button>}
                {m.status === 'approved' && <Button variant="outline" size="sm" disabled={busy} onClick={() => reject.mutate()}><Undo2 />Revoke</Button>}
                <Button variant="ghost" size="icon" aria-label="Edit mapping" disabled={busy} onClick={() => setEditing(true)}><Pencil /></Button>
              </>
            )}
          </div>
        </TableCell>
      )}
    </TableRow>
  )
}

function AddMappingDialog({ open, onOpenChange, concepts }: { open: boolean; onOpenChange: (v: boolean) => void; concepts: Concept[] }) {
  const schemas = useQuery({ queryKey: ['schemas'], queryFn: () => api<SchemaSummary[]>('/schemas'), enabled: open })
  const [schemaId, setSchemaId] = useState('')
  const sid = schemaId || schemas.data?.[0]?.id || ''
  const detail = useQuery({ queryKey: ['schema', sid], queryFn: () => api<SchemaDetail>(`/schemas/${sid}`), enabled: open && !!sid })
  const unmapped = detail.data?.fields.filter((f) => !f.mapping) ?? []
  const [field, setField] = useState('')
  const [target, setTarget] = useState({ concept: concepts[0]?.id ?? '', property: concepts[0]?.properties[0]?.name ?? '' })
  const f = field || unmapped[0]?.name || ''
  const create = useApiMutation<void, Mapping>(
    () => ({ path: '/mappings', body: { connector_id: detail.data?.connector_id, dataset: detail.data?.dataset, source_field: f, concept_id: target.concept, property_name: target.property } }),
    { success: () => 'Mapping added. Approve it to put it into use.', onSuccess: () => onOpenChange(false) },
  )
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle>Map a source field</DialogTitle><DialogDescription>Pick a field that has no mapping yet and the concept property it represents.</DialogDescription></DialogHeader>
        <DialogBody>
          <Field label="Dataset" htmlFor="am-ds">
            <Select id="am-ds" value={sid} onChange={(e) => { setSchemaId(e.target.value); setField('') }}>
              {schemas.data?.map((s) => <option key={s.id} value={s.id}>{s.connector_name} · {s.dataset}</option>)}
            </Select>
          </Field>
          <Field label="Source field" htmlFor="am-f" hint={detail.data && unmapped.length === 0 ? 'Every field in this dataset already has a mapping.' : undefined}>
            <Select id="am-f" value={f} onChange={(e) => setField(e.target.value)} disabled={!unmapped.length}>
              {unmapped.map((x) => <option key={x.name} value={x.name}>{x.name} ({x.type})</option>)}
            </Select>
          </Field>
          <Field label="Maps to"><TargetPicker concepts={concepts} conceptId={target.concept} property={target.property} onChange={(c, p) => setTarget({ concept: c, property: p })} /></Field>
        </DialogBody>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="brand" disabled={!f || !target.property || create.isPending} onClick={() => create.mutate()}>Add mapping</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export function MappingsTab({ concepts, isAdmin }: { concepts: Concept[]; isAdmin: boolean }) {
  const [status, setStatus] = useState<StatusFilter>('suggested')
  const [addOpen, setAddOpen] = useState(false)
  const q = useQuery({ queryKey: ['mappings'], queryFn: () => api<Mapping[]>('/mappings') })
  const counts = useMemo(() => {
    const c = { suggested: 0, approved: 0, rejected: 0, all: q.data?.length ?? 0 }
    q.data?.forEach((m) => { c[m.status as keyof typeof c] += 1 })
    return c
  }, [q.data])
  const rows = (q.data ?? []).filter((m) => status === 'all' || m.status === status)
  const highConfidence = rows.filter((m) => m.status === 'suggested' && (m.confidence ?? 0) >= 0.9)
  const bulk = useApiMutation<void>(() => ({ path: '/mappings/suggest', body: {} }), { success: () => null })
  const [approvingAll, setApprovingAll] = useState(false)
  const approveHigh = async () => {
    setApprovingAll(true)
    try {
      for (const m of highConfidence) await api(`/mappings/${m.id}/approve`, { method: 'POST', body: '{}' })
    } finally {
      setApprovingAll(false)
      bulk.mutate() // refreshes data; suggest is a no-op for reviewed fields
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs value={status} onValueChange={(v) => setStatus(v as StatusFilter)}>
          <TabsList>
            <TabsTrigger value="suggested">Awaiting review ({counts.suggested})</TabsTrigger>
            <TabsTrigger value="approved">Approved ({counts.approved})</TabsTrigger>
            <TabsTrigger value="rejected">Rejected ({counts.rejected})</TabsTrigger>
            <TabsTrigger value="all">All ({counts.all})</TabsTrigger>
          </TabsList>
        </Tabs>
        {isAdmin && (
          <div className="flex gap-2">
            {status === 'suggested' && highConfidence.length > 0 && (
              <Button variant="outline" size="sm" disabled={approvingAll} onClick={approveHigh} title="Approves every suggestion with 90% or higher confidence">
                <CheckCheck />Approve {highConfidence.length} high-confidence
              </Button>
            )}
            <Button variant="default" size="sm" onClick={() => setAddOpen(true)}><Plus />Map a field</Button>
          </div>
        )}
      </div>
      <p className="text-xs text-muted-foreground">Suggestions come from matching dataset and field names against concept names, aliases and properties. Only approved mappings are used to build canonical records and, from v0.3, by the AI agent.</p>
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      {q.isLoading && <Skeleton className="h-64" />}
      {q.data && rows.length === 0 && (
        <EmptyState icon={GitPullRequestArrow} title={status === 'suggested' ? 'Nothing awaiting review' : 'No mappings here'}
          description={q.data.length === 0 ? 'Discover a data source on the Integrations page. Nexora then suggests how its fields map to the ontology.' : 'Switch tabs to see the other mappings.'} />
      )}
      {rows.length > 0 && (
        <Card className="overflow-hidden">
          <Table>
            <TableHeader><TableRow><TableHead>Source field</TableHead><TableHead className="w-6" /><TableHead>Concept property</TableHead><TableHead>Confidence</TableHead><TableHead>Status</TableHead>{isAdmin && <TableHead className="text-right">Review</TableHead>}</TableRow></TableHeader>
            <TableBody>{rows.map((m) => <MappingRow key={m.id} m={m} concepts={concepts} isAdmin={isAdmin} />)}</TableBody>
          </Table>
        </Card>
      )}
      {addOpen && <AddMappingDialog open={addOpen} onOpenChange={setAddOpen} concepts={concepts} />}
    </div>
  )
}

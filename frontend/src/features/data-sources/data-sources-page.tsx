import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Database, FileJson, Loader2, Pencil, Play, Save, ScanSearch, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { JsonView } from '@/components/common/json-view'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { CONNECTOR_LABEL, ConnectorIcon } from '@/components/common/status'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { api, type Preview, type RecordPage, type SchemaDetail, type SchemaSummary, type SourceRecord } from '@/lib/api/client'
import { useApiMutation, useCan } from '@/lib/api/hooks'
import { cn, formatDateTime } from '@/lib/utils'

const FIELD_TYPES = ['string', 'integer', 'number', 'boolean', 'datetime', 'object', 'array'] as const
const KIND_LABEL: Record<string, string> = { table: 'Table', collection: 'Collection', endpoint: 'Endpoint' }

function ValidityBar({ valid, invalid }: { valid: number; invalid: number }) {
  const total = valid + invalid
  const pct = total ? (valid / total) * 100 : 0
  return (
    <div className="space-y-1">
      <div className="flex h-1.5 overflow-hidden rounded-full bg-muted">
        <div className="h-full bg-success" style={{ width: `${pct}%` }} />
        <div className="h-full bg-warning" style={{ width: `${total ? 100 - pct : 0}%` }} />
      </div>
      <p className="tabular text-[11px] text-muted-foreground">{total ? `${valid} valid · ${invalid} invalid` : 'Not synced yet'}</p>
    </div>
  )
}

function DatasetList({ items, selected, onSelect }: { items: SchemaSummary[]; selected?: string; onSelect: (id: string) => void }) {
  const groups = useMemo(() => {
    const m = new Map<string, SchemaSummary[]>()
    items.forEach((s) => m.set(s.connector_name, [...(m.get(s.connector_name) ?? []), s]))
    return [...m.entries()]
  }, [items])
  return (
    <nav aria-label="Datasets" className="space-y-5">
      {groups.map(([name, list]) => (
        <div key={name} className="space-y-2">
          <p className="eyebrow flex items-center gap-1.5 text-muted-foreground"><ConnectorIcon type={list[0].connector_type as never} className="h-3 w-3" />{name}</p>
          {list.map((s) => (
            <button key={s.id} type="button" onClick={() => onSelect(s.id)}
              className={cn('w-full rounded-xl border p-3.5 text-left transition-all', selected === s.id ? 'border-primary/40 bg-white shadow-soft ring-2 ring-primary/15' : 'border-border/80 bg-white/60 hover:border-primary/25 hover:bg-white')}>
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-mono text-[13px] font-semibold">{s.dataset}</span>
                <Badge variant="muted" className="px-2 font-mono text-[10px]">v{s.version}</Badge>
              </div>
              <p className="mt-1 text-[11px] text-muted-foreground">{KIND_LABEL[s.kind] ?? s.kind} · {s.field_count} fields{s.concept_name ? ` · ${s.concept_name}` : ''}</p>
              <div className="mt-2.5"><ValidityBar valid={s.stats.valid} invalid={s.stats.invalid} /></div>
            </button>
          ))}
        </div>
      ))}
    </nav>
  )
}

function SchemaTab({ schema, isAdmin }: { schema: SchemaDetail; isAdmin: boolean }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState<Record<string, { type: string; required: boolean }>>({})
  const [showJson, setShowJson] = useState(false)
  const save = useApiMutation<void, SchemaDetail>(
    () => ({ path: `/schemas/${schema.id}`, method: 'PATCH', body: { fields: Object.entries(draft).map(([name, v]) => ({ name, ...v })) } }),
    { success: (r) => `Saved as version ${r.version}. Stored records were re-validated.`, onSuccess: () => { setEditing(false); setDraft({}) } },
  )
  const startEdit = () => {
    setDraft(Object.fromEntries(schema.fields.map((f) => [f.name, { type: f.type, required: f.required }])))
    setEditing(true)
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">
          Version {schema.version} · {schema.origin === 'edited' ? 'edited' : 'discovered'} by {schema.created_by} on {formatDateTime(schema.created_at)}
          {schema.key_fields.length > 0 && <> · key <span className="font-mono">{schema.key_fields.join(', ')}</span></>}
        </p>
        <div className="flex gap-2">
          <Button variant="ghost" size="sm" onClick={() => setShowJson((v) => !v)}><FileJson />{showJson ? 'Hide' : 'Show'} JSON Schema</Button>
          {isAdmin && !editing && <Button variant="outline" size="sm" onClick={startEdit}><Pencil />Edit rules</Button>}
          {editing && <>
            <Button variant="ghost" size="sm" onClick={() => setEditing(false)}><X />Cancel</Button>
            <Button variant="brand" size="sm" disabled={save.isPending} onClick={() => save.mutate()}><Save />Save as v{schema.version + 1}</Button>
          </>}
        </div>
      </div>
      {showJson && <JsonView value={schema.json_schema} />}
      <Card className="overflow-hidden">
        <Table>
          <TableHeader><TableRow><TableHead>Field</TableHead><TableHead>Type</TableHead><TableHead>Required</TableHead><TableHead>Seen in</TableHead><TableHead>Mapped to</TableHead></TableRow></TableHeader>
          <TableBody>
            {schema.fields.map((f) => (
              <TableRow key={f.name}>
                <TableCell className="font-mono text-[13px]">{f.name}{schema.key_fields.includes(f.name) && <Badge variant="secondary" className="ml-2 px-1.5 text-[10px]">key</Badge>}</TableCell>
                <TableCell>
                  {editing
                    ? <Select aria-label={`Type of ${f.name}`} className="h-8 w-32 text-xs" value={draft[f.name]?.type} onChange={(e) => setDraft((d) => ({ ...d, [f.name]: { ...d[f.name], type: e.target.value } }))}>{FIELD_TYPES.map((t) => <option key={t}>{t}</option>)}</Select>
                    : <span className="font-mono text-xs text-muted-foreground">{f.type}</span>}
                </TableCell>
                <TableCell>
                  {editing
                    ? <input type="checkbox" aria-label={`${f.name} required`} className="h-4 w-4 accent-[var(--color-primary)]" checked={draft[f.name]?.required ?? false} onChange={(e) => setDraft((d) => ({ ...d, [f.name]: { ...d[f.name], required: e.target.checked } }))} />
                    : f.required ? <Badge variant="outline" className="px-2 text-[10px]">Required</Badge> : <span className="text-xs text-muted-foreground">Optional</span>}
                </TableCell>
                <TableCell className="tabular text-xs text-muted-foreground">{f.presence == null ? '—' : `${Math.round(f.presence * 100)}% of sample`}</TableCell>
                <TableCell>
                  {f.mapping
                    ? <span className="inline-flex items-center gap-1.5 text-xs"><span className="font-medium">{f.mapping.concept_name}.{f.mapping.property_name}</span>
                      <Badge variant={f.mapping.status === 'approved' ? 'success' : 'warning'} className="px-1.5 text-[10px]">{f.mapping.status}</Badge></span>
                    : <span className="text-xs text-muted-foreground">Unmapped</span>}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
      <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
        <span>Versions:</span>
        {schema.versions.map((v) => <Badge key={v.id} variant={v.is_active ? 'secondary' : 'muted'} className="font-mono text-[10px]">v{v.version} · {v.origin} · {formatDateTime(v.created_at)}</Badge>)}
      </div>
    </div>
  )
}

function RecordRow({ r }: { r: SourceRecord }) {
  const [open, setOpen] = useState(false)
  const valid = r.validation_status === 'valid'
  return (
    <>
      <TableRow className="cursor-pointer" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <TableCell className="font-mono text-xs">{r.source_key}</TableCell>
        <TableCell>{valid ? <Badge variant="success" className="px-2 text-[10px]"><CheckCircle2 className="h-3 w-3" />Valid</Badge> : <Badge variant="warning" className="px-2 text-[10px]"><AlertTriangle className="h-3 w-3" />Invalid</Badge>}</TableCell>
        <TableCell className="text-xs text-muted-foreground">{valid ? '—' : r.validation_errors.map((e) => e.message).join(' ')}</TableCell>
        <TableCell><Badge variant={r.normalization_status === 'normalized' ? 'secondary' : 'muted'} className="px-2 text-[10px]">{r.normalization_status}</Badge></TableCell>
      </TableRow>
      {open && (
        <TableRow className="hover:bg-transparent">
          <TableCell colSpan={4} className="bg-muted/30">
            <div className="grid gap-4 lg:grid-cols-2">
              <div><p className="mb-1.5 text-xs font-medium">Original source record (schema v{r.schema_version})</p><JsonView value={r.payload} /></div>
              <div>
                <p className="mb-1.5 text-xs font-medium">Normalized entity</p>
                {r.normalized ? <JsonView value={{ properties: r.normalized.properties, lineage: r.normalized.lineage }} /> : <p className="rounded-lg border border-dashed p-4 text-xs text-muted-foreground">{String(r.normalization_issues[0]?.message ?? 'No approved mappings for this dataset yet.')}</p>}
                {r.normalized && r.normalization_issues.length > 0 && <ul className="mt-2 space-y-1 text-xs text-warning">{r.normalization_issues.map((i, k) => <li key={k}>{String(i.message)}</li>)}</ul>}
              </div>
            </div>
          </TableCell>
        </TableRow>
      )}
    </>
  )
}

function RecordsTab({ schema }: { schema: SchemaDetail }) {
  const [filter, setFilter] = useState<'all' | 'invalid'>(schema.stats.invalid ? 'invalid' : 'all')
  const [offset, setOffset] = useState(0)
  const limit = 25
  const q = useQuery({
    queryKey: ['records', schema.connector_id, schema.dataset, filter, offset],
    queryFn: () => api<RecordPage>(`/records?connector_id=${schema.connector_id}&dataset=${encodeURIComponent(schema.dataset)}&limit=${limit}&offset=${offset}${filter === 'invalid' ? '&validation_status=invalid' : ''}`),
  })
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <Tabs value={filter} onValueChange={(v) => { setFilter(v as 'all' | 'invalid'); setOffset(0) }}>
          <TabsList><TabsTrigger value="all">All ({schema.stats.total})</TabsTrigger><TabsTrigger value="invalid">Invalid ({schema.stats.invalid})</TabsTrigger></TabsList>
        </Tabs>
        <p className="text-xs text-muted-foreground">Click a row to compare the original and normalized record.</p>
      </div>
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      {q.isLoading && <Skeleton className="h-48" />}
      {q.data && q.data.total === 0 && <EmptyState icon={Database} title={filter === 'invalid' ? 'No invalid records' : 'No records yet'} description={filter === 'invalid' ? 'Every synced record matches the schema.' : 'Run Sync records on the Integrations page to pull and validate records.'} />}
      {q.data && q.data.total > 0 && (
        <Card className="overflow-hidden">
          <Table>
            <TableHeader><TableRow><TableHead>Source key</TableHead><TableHead>Validation</TableHead><TableHead>Problems</TableHead><TableHead>Normalization</TableHead></TableRow></TableHeader>
            <TableBody>{q.data.items.map((r) => <RecordRow key={r.id} r={r} />)}</TableBody>
          </Table>
          <div className="flex items-center justify-between border-t border-border/70 px-5 py-3 text-xs text-muted-foreground">
            <span className="tabular">{offset + 1}–{Math.min(offset + limit, q.data.total)} of {q.data.total}</span>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset((o) => Math.max(0, o - limit))}>Previous</Button>
              <Button variant="outline" size="sm" disabled={offset + limit >= q.data.total} onClick={() => setOffset((o) => o + limit)}>Next</Button>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}

function PreviewTab({ schema }: { schema: SchemaDetail }) {
  const q = useQuery({
    queryKey: ['preview', schema.connector_id, schema.dataset],
    queryFn: () => api<Preview>(`/connectors/${schema.connector_id}/datasets/${encodeURIComponent(schema.dataset)}/preview?limit=10`),
    enabled: false,
  })
  const cols = useMemo(() => schema.fields.map((f) => f.name).slice(0, 8), [schema])
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">Reads up to 10 records straight from {CONNECTOR_LABEL[schema.connector_type as keyof typeof CONNECTOR_LABEL]}. Nothing is stored.</p>
        <Button variant="outline" size="sm" onClick={() => q.refetch()} disabled={q.isFetching}>{q.isFetching ? <Loader2 className="animate-spin" /> : <Play />}Fetch preview</Button>
      </div>
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      {q.data && (
        <Card className="overflow-hidden">
          <Table>
            <TableHeader><TableRow>{cols.map((c) => <TableHead key={c} className="font-mono normal-case tracking-normal">{c}</TableHead>)}</TableRow></TableHeader>
            <TableBody>
              {q.data.records.map((r, i) => (
                <TableRow key={i}>{cols.map((c) => <TableCell key={c} className="max-w-48 truncate font-mono text-xs">{r[c] === undefined ? <span className="text-muted-foreground/60">missing</span> : r[c] === null ? <span className="text-muted-foreground/60">null</span> : String(typeof r[c] === 'object' ? JSON.stringify(r[c]) : r[c])}</TableCell>)}</TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="border-t border-border/70 px-5 py-2.5 text-[11px] text-muted-foreground">Fetched {formatDateTime(q.data.fetched_at)}</p>
        </Card>
      )}
    </div>
  )
}

function ValidateTab({ schema }: { schema: SchemaDetail }) {
  const sample = useMemo(() => JSON.stringify(Object.fromEntries(schema.fields.slice(0, 5).map((f) => [f.name, null])), null, 2), [schema])
  const [text, setText] = useState(sample)
  const [parseError, setParseError] = useState<string | null>(null)
  const check = useApiMutation<Record<string, unknown>, { valid: boolean; errors: { field: string | null; message: string }[] }>((record) => ({ path: `/schemas/${schema.id}/validate`, body: { record } }))
  const run = () => {
    try {
      const v = JSON.parse(text)
      if (typeof v !== 'object' || Array.isArray(v) || v === null) throw new Error('Enter one JSON object.')
      setParseError(null)
      check.mutate(v)
    } catch (e) { setParseError((e as Error).message) }
  }
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="space-y-2">
        <Textarea aria-label="Sample record (JSON)" className="min-h-56 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} />
        <Button variant="brand" size="sm" onClick={run} disabled={check.isPending}><ScanSearch />Validate against v{schema.version}</Button>
        {parseError && <p className="text-xs text-destructive">{parseError}</p>}
      </div>
      <div>
        {!check.data && <p className="rounded-lg border border-dashed p-4 text-xs text-muted-foreground">Paste a record to check it against this schema version. Nothing is stored.</p>}
        {check.data?.valid && <p className="flex items-center gap-2 rounded-lg border border-success/25 bg-success/5 p-4 text-sm text-success"><CheckCircle2 className="h-4 w-4" />The record is valid.</p>}
        {check.data && !check.data.valid && (
          <ul className="space-y-2">{check.data.errors.map((e, i) => <li key={i} className="flex gap-2 rounded-lg border border-warning/25 bg-warning/5 p-3 text-xs"><AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warning" />{e.message}</li>)}</ul>
        )}
      </div>
    </div>
  )
}

export function DataSourcesPage() {
  const isAdmin = useCan('schemas:manage')
  const canRecords = useCan('records:read')
  const canPreview = useCan('connectors:manage')
  const [params, setParams] = useSearchParams()
  const list = useQuery({ queryKey: ['schemas'], queryFn: () => api<SchemaSummary[]>('/schemas') })
  const selectedId = params.get('schema') ?? list.data?.[0]?.id
  const detail = useQuery({ queryKey: ['schema', selectedId], queryFn: () => api<SchemaDetail>(`/schemas/${selectedId}`), enabled: !!selectedId })
  const totals = list.data?.reduce((a, s) => ({ valid: a.valid + s.stats.valid, invalid: a.invalid + s.stats.invalid }), { valid: 0, invalid: 0 })

  return (
    <div className="space-y-8">
      <PageHeader eyebrow="Data" title="Data Sources"
        description="Every discovered table, collection and endpoint, with its registered schema, validation results and records."
        actions={totals && <span className="rounded-full border border-border bg-white/70 px-3 py-1.5 font-mono text-[11px] text-muted-foreground">{list.data?.length} datasets · {totals.valid} valid · {totals.invalid} invalid</span>} />
      {list.isError && <ErrorState message={(list.error as Error).message} onRetry={() => list.refetch()} />}
      {list.isLoading && <div className="grid gap-6 lg:grid-cols-[280px_1fr]"><Skeleton className="h-80" /><Skeleton className="h-80" /></div>}
      {list.data?.length === 0 && (
        <EmptyState icon={Database} title="No datasets discovered yet"
          description={isAdmin ? 'Configure a connector, test it, then run Discover schema. Its tables, collections or endpoints will appear here.' : 'An administrator needs to connect and discover a data source first.'}
          action={isAdmin && <Button asChild variant="brand"><Link to="/integrations">Go to Integrations</Link></Button>} />
      )}
      {list.data && list.data.length > 0 && (
        <div className="grid items-start gap-6 lg:grid-cols-[280px_1fr]">
          <DatasetList items={list.data} selected={selectedId} onSelect={(id) => setParams({ schema: id })} />
          <div className="min-w-0 space-y-5">
            {detail.isError && <ErrorState message={(detail.error as Error).message} onRetry={() => detail.refetch()} />}
            {detail.isLoading && <Skeleton className="h-96" />}
            {detail.data && (
              <>
                <Card>
                  <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <CardTitle className="flex items-center gap-2 font-mono text-lg">{detail.data.dataset}<Badge variant="secondary" className="font-sans text-[11px]">v{detail.data.version}</Badge></CardTitle>
                      <CardDescription>{KIND_LABEL[detail.data.kind]} in {detail.data.connector_name} ({CONNECTOR_LABEL[detail.data.connector_type as keyof typeof CONNECTOR_LABEL]}){detail.data.concept_name ? ` · represents ${detail.data.concept_name}` : ' · not mapped to a concept yet'}</CardDescription>
                    </div>
                    {(detail.data.mappings.suggested ?? 0) > 0 && <Button asChild variant="outline" size="sm"><Link to="/ontology?tab=mappings">Review {detail.data.mappings.suggested} mapping(s)</Link></Button>}
                  </CardHeader>
                  <CardContent>
                    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      {[['Records', detail.data.stats.total], ['Valid', detail.data.stats.valid], ['Invalid', detail.data.stats.invalid], ['Normalized', detail.data.stats.normalized]].map(([k, v]) => (
                        <div key={k} className="rounded-xl border border-border/80 bg-muted/40 p-3"><dt className="text-xs text-muted-foreground">{k}</dt><dd className={cn('tabular mt-1 text-xl font-semibold', k === 'Invalid' && Number(v) > 0 && 'text-warning')}>{v}</dd></div>
                      ))}
                    </dl>
                  </CardContent>
                </Card>
                <Tabs defaultValue="schema" key={detail.data.id}>
                  <TabsList>
                    <TabsTrigger value="schema">Schema</TabsTrigger>
                    {canRecords && <TabsTrigger value="records">Records</TabsTrigger>}
                    {canPreview && <TabsTrigger value="preview">Live preview</TabsTrigger>}
                    <TabsTrigger value="validate">Validate a record</TabsTrigger>
                  </TabsList>
                  <TabsContent value="schema" className="mt-4"><SchemaTab schema={detail.data} isAdmin={isAdmin} /></TabsContent>
                  {canRecords && <TabsContent value="records" className="mt-4"><RecordsTab schema={detail.data} /></TabsContent>}
                  {canPreview && <TabsContent value="preview" className="mt-4"><PreviewTab schema={detail.data} /></TabsContent>}
                  <TabsContent value="validate" className="mt-4"><ValidateTab schema={detail.data} /></TabsContent>
                </Tabs>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

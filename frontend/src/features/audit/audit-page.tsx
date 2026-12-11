import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Download, Loader2, ScrollText, X } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { JsonView } from '@/components/common/json-view'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { RunView } from '@/features/agent/run-view'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, apiRaw, type AgentRun, type AuditEvent, type AuditFacets, type AuditPage } from '@/lib/api/client'
import { formatDateTime } from '@/lib/utils'

const PAGE = 25
const FILTERS = ['action', 'status', 'actor', 'since', 'until', 'run_id'] as const
type Filter = (typeof FILTERS)[number]

// Group prefixes offered first in the action menu, then every exact action seen in this organization.
const GROUPS: [string, string][] = [
  ['auth.', 'Sign-ins and sessions'], ['connector.', 'Connectors'], ['mapping.', 'Mappings'], ['schema.', 'Schemas'],
  ['ontology.', 'Ontology'], ['agent.', 'Agent runs'], ['mcp.', 'Tool calls'], ['tool.', 'Tool governance'],
  ['workflow.', 'Workflows'], ['audit.', 'Audit exports'],
]

function badgeFor(status: string) {
  if (status === 'success') return 'success'
  if (status === 'denied') return 'warning'
  return 'destructive'
}

function toQuery(params: URLSearchParams): string {
  const q = new URLSearchParams()
  for (const k of FILTERS) {
    const v = params.get(k)
    if (!v) continue
    // Date inputs give a day; send the whole day in the user's time zone.
    if (k === 'since') q.set(k, new Date(`${v}T00:00:00`).toISOString())
    else if (k === 'until') q.set(k, new Date(`${v}T23:59:59.999`).toISOString())
    else q.set(k, v)
  }
  return q.toString()
}

function EventDetail({ event, onClose }: { event: AuditEvent | null; onClose: () => void }) {
  const run = useQuery({
    queryKey: ['agent', 'run', event?.run_id],
    queryFn: () => api<AgentRun>(`/agent/runs/${event!.run_id}`),
    enabled: Boolean(event?.run_id),
  })
  return (
    <Dialog open={event !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent side="right" className="sm:max-w-2xl">
        {event && (
          <>
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2"><code className="font-mono text-sm">{event.action}</code><Badge variant={badgeFor(event.status)} className="capitalize">{event.status}</Badge></DialogTitle>
              <DialogDescription>{event.actor_label} · {formatDateTime(event.created_at)}{event.duration_ms != null && ` · ${event.duration_ms} ms`}</DialogDescription>
            </DialogHeader>
            <DialogBody className="space-y-5">
              <dl className="grid grid-cols-[120px_1fr] gap-x-3 gap-y-1.5 text-sm">
                <dt className="text-muted-foreground">Target</dt><dd>{event.target_type ?? '—'} {event.target_id && <code className="ml-1 font-mono text-xs text-muted-foreground">{event.target_id}</code>}</dd>
                {event.tool_name && <><dt className="text-muted-foreground">Tool</dt><dd><code className="font-mono text-xs">{event.tool_name}</code></dd></>}
                {event.run_id && <><dt className="text-muted-foreground">Agent run</dt><dd><code className="font-mono text-xs">{event.run_id}</code></dd></>}
              </dl>
              <div className="space-y-1.5"><p className="eyebrow text-muted-foreground">Details</p><JsonView value={event.details} className="whitespace-pre-wrap break-words" /></div>
              {event.run_id && (
                <div className="space-y-2">
                  <p className="eyebrow text-muted-foreground">The agent run</p>
                  {run.isLoading && <Skeleton className="h-40" />}
                  {run.isError && <ErrorState message={(run.error as Error).message} />}
                  {run.data && <RunView run={run.data} showQuestion />}
                </div>
              )}
            </DialogBody>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

export function AuditPageView() {
  const [params, setParams] = useSearchParams()
  const [offset, setOffset] = useState(0)
  const [picked, setPicked] = useState<AuditEvent | null>(null)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState<string | null>(null)
  const query = toQuery(params)
  const q = useQuery({ queryKey: ['audit', query, offset], queryFn: () => api<AuditPage>(`/audit?limit=${PAGE}&offset=${offset}${query ? `&${query}` : ''}`) })
  const facets = useQuery({ queryKey: ['audit', 'facets'], queryFn: () => api<AuditFacets>('/audit/facets') })
  const total = q.data?.total ?? 0
  const active = FILTERS.filter((k) => params.get(k))

  function setFilter(k: Filter, v: string) {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    setParams(next, { replace: true })
    setOffset(0)
  }

  async function exportCsv() {
    setExporting(true)
    setExportError(null)
    try {
      const res = await apiRaw(`/audit/export.csv${query ? `?${query}` : ''}`, { headers: { Accept: 'text/csv' } })
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.error?.message ?? 'Export failed.')
      const url = URL.createObjectURL(await res.blob())
      const a = Object.assign(document.createElement('a'), { href: url, download: `nexora-audit-${new Date().toISOString().slice(0, 10)}.csv` })
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      setExportError((e as Error).message)
    } finally {
      setExporting(false)
    }
  }

  const groups = GROUPS.filter(([p]) => facets.data?.actions.some((a) => a.startsWith(p)))

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Governance" title="Audit Logs"
        actions={<>
          {q.data && <span className="rounded-full border border-border bg-white/70 px-3 py-1.5 font-mono text-[11px] text-muted-foreground">{total.toLocaleString()} events</span>}
          <Button variant="outline" onClick={() => void exportCsv()} disabled={exporting || total === 0}>{exporting ? <Loader2 className="animate-spin" /> : <Download />}Export CSV</Button>
        </>}
        description="An append-only record of sign-ins, configuration changes, agent runs and tool calls in this organization. Click an event to see its details and, for agent activity, the full run." />
      {exportError && <ErrorState message={exportError} />}

      <Card className="p-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1.2fr_1fr_1fr_auto] lg:items-end">
          <div className="space-y-1.5"><Label htmlFor="f-action">Action</Label>
            <Select id="f-action" value={params.get('action') ?? ''} onChange={(e) => setFilter('action', e.target.value)}>
              <option value="">All actions</option>
              {groups.length > 0 && <optgroup label="Groups">{groups.map(([p, label]) => <option key={p} value={p}>{label}</option>)}</optgroup>}
              {facets.data && <optgroup label="Exact action">{facets.data.actions.map((a) => <option key={a} value={a}>{a}</option>)}</optgroup>}
            </Select>
          </div>
          <div className="space-y-1.5"><Label htmlFor="f-status">Result</Label>
            <Select id="f-status" value={params.get('status') ?? ''} onChange={(e) => setFilter('status', e.target.value)}>
              <option value="">Any result</option><option value="success">Success</option><option value="failure">Failure</option><option value="denied">Denied</option><option value="error">Error</option>
            </Select>
          </div>
          <div className="space-y-1.5"><Label htmlFor="f-actor">User</Label>
            <Select id="f-actor" value={params.get('actor') ?? ''} onChange={(e) => setFilter('actor', e.target.value)}>
              <option value="">Everyone</option>
              {facets.data?.actors.map((a) => <option key={a} value={a}>{a}</option>)}
            </Select>
          </div>
          <div className="space-y-1.5"><Label htmlFor="f-since">From</Label><Input id="f-since" type="date" value={params.get('since') ?? ''} onChange={(e) => setFilter('since', e.target.value)} /></div>
          <div className="space-y-1.5"><Label htmlFor="f-until">To</Label><Input id="f-until" type="date" value={params.get('until') ?? ''} onChange={(e) => setFilter('until', e.target.value)} /></div>
          <Button variant="ghost" disabled={active.length === 0} onClick={() => { setParams({}, { replace: true }); setOffset(0) }}><X />Clear</Button>
        </div>
        {params.get('run_id') && (
          <p className="mt-3 text-xs text-muted-foreground">Showing events for agent run <code className="font-mono">{params.get('run_id')}</code>. <button type="button" className="text-primary underline-offset-2 hover:underline" onClick={() => setFilter('run_id', '')}>Show all</button></p>
        )}
      </Card>

      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      <Card className="overflow-hidden">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Time</TableHead><TableHead>User</TableHead><TableHead>Action</TableHead><TableHead>Target</TableHead><TableHead>Status</TableHead><TableHead>Agent run</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {q.isLoading && Array.from({ length: 5 }).map((_, i) => (
              <TableRow key={i}><TableCell colSpan={6}><Skeleton className="h-5" /></TableCell></TableRow>
            ))}
            {q.data?.items.map((e) => (
              <TableRow key={e.id} className="cursor-pointer" tabIndex={0} onClick={() => setPicked(e)} onKeyDown={(k) => (k.key === 'Enter' || k.key === ' ') && setPicked(e)}>
                <TableCell className="tabular whitespace-nowrap font-mono text-xs text-muted-foreground">{formatDateTime(e.created_at)}</TableCell>
                <TableCell><span className="flex items-center gap-2.5 font-medium"><span className="flex h-6 w-6 items-center justify-center rounded-full bg-[linear-gradient(135deg,#6377cc,#3f50a0)] text-[10px] font-semibold uppercase text-white">{e.actor_label.charAt(0)}</span>{e.actor_label}</span></TableCell>
                <TableCell><code className="rounded-md border border-primary/15 bg-secondary/70 px-2 py-0.5 font-mono text-[11px] text-secondary-foreground">{e.action}</code>{e.tool_name && <span className="ml-1.5 font-mono text-[11px] text-muted-foreground">{e.tool_name}</span>}</TableCell>
                <TableCell className="text-muted-foreground">{e.target_type ?? '—'}</TableCell>
                <TableCell><Badge variant={badgeFor(e.status)} className="capitalize"><span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />{e.status}</Badge></TableCell>
                <TableCell className="font-mono text-xs">
                  {e.run_id
                    ? <button type="button" className="text-primary underline-offset-2 hover:underline" onClick={(ev) => { ev.stopPropagation(); setFilter('run_id', e.run_id!) }} title="Show every event of this run">{e.run_id.slice(0, 8)}…</button>
                    : <span className="text-muted-foreground">—</span>}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {q.data && q.data.items.length === 0 && <div className="p-6"><EmptyState icon={ScrollText} title={active.length ? 'No events match these filters' : 'No audit events'} description={active.length ? 'Try a wider date range or clear the filters.' : 'Events appear here as people use the workspace.'} /></div>}
        <div className="flex items-center justify-between border-t border-border/70 bg-muted/40 px-5 py-3 text-sm text-muted-foreground">
          <span className="tabular font-mono text-xs">{total === 0 ? '0 events' : `${offset + 1}–${Math.min(offset + PAGE, total)} of ${total}`}</span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}><ChevronLeft />Previous</Button>
            <Button variant="outline" size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next<ChevronRight /></Button>
          </div>
        </div>
      </Card>
      <EventDetail event={picked} onClose={() => setPicked(null)} />
    </div>
  )
}

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Loader2, Play, Save, Workflow as WorkflowIcon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, ApiError, type AgentRun, type RunSummary, type Workflow } from '@/lib/api/client'
import { useApiMutation, useCan } from '@/lib/api/hooks'
import { cn, formatDateTime } from '@/lib/utils'
import { RunStatusBadge, RunView } from '@/features/agent/run-view'

const PIPELINE = [
  { label: 'Customer database', tool: 'lookup_customers' },
  { label: 'Order store', tool: 'lookup_orders' },
  { label: 'Invoice service', tool: 'lookup_invoices' },
]

function WorkflowCard({ wf }: { wf: Workflow }) {
  const isAdmin = useCan('workflows:manage')
  const qc = useQueryClient()
  const saved = Number(wf.parameters.purchase_threshold ?? 0)
  const [threshold, setThreshold] = useState(String(saved))
  const [unpaid, setUnpaid] = useState(Boolean(wf.parameters.require_unpaid))
  const [picked, setPicked] = useState<string | null>(null)

  const value = Number(threshold)
  const valid = threshold.trim() !== '' && Number.isFinite(value) && value >= 0
  const params = { purchase_threshold: value, require_unpaid: unpaid }

  const runs = useQuery({ queryKey: ['workflows', wf.key, 'runs'], queryFn: () => api<RunSummary[]>(`/workflows/${wf.key}/runs`) })
  // Default to the newest run this user can see (managers only see their own runs).
  const selected = picked ?? runs.data?.[0]?.id ?? null
  const run = useQuery({ queryKey: ['agent', 'run', selected], queryFn: () => api<AgentRun>(`/agent/runs/${selected}`), enabled: !!selected })

  const execute = useMutation<AgentRun, ApiError>({
    mutationFn: () => api<AgentRun>(`/workflows/${wf.key}/run`, { method: 'POST', body: JSON.stringify(params) }),
    onSuccess: (r) => {
      qc.setQueryData(['agent', 'run', r.id], r)
      setPicked(r.id)
      qc.invalidateQueries({ queryKey: ['workflows'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      toast.success(r.status === 'failed' ? 'The workflow ran but could not answer. See the details below.' : 'Workflow finished.')
    },
    onError: (e) => toast.error(e.message),
  })
  const save = useApiMutation<void, Workflow>(() => ({ path: `/workflows/${wf.key}`, method: 'PATCH', body: { parameters: params } }),
    { success: () => 'Saved as the default parameters.' })
  const changed = valid && (value !== saved || unpaid !== Boolean(wf.parameters.require_unpaid))

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">{wf.name}{!wf.is_active && <Badge variant="muted">Off</Badge>}</CardTitle>
            <CardDescription className="max-w-2xl">{wf.description}</CardDescription>
          </div>
          <Badge variant="outline" className="tabular">{wf.run_count} run{wf.run_count === 1 ? '' : 's'}{wf.last_run_at ? ` · last ${formatDateTime(wf.last_run_at)}` : ''}</Badge>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {PIPELINE.map((p, i) => (
              <span key={p.tool} className="flex items-center gap-2">
                <span className="rounded-lg border border-border/80 bg-white px-2.5 py-1.5 shadow-soft">{p.label} <span className="font-mono text-muted-foreground">· {p.tool}</span></span>
                {i < PIPELINE.length - 1 && <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" />}
              </span>
            ))}
            <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" />
            <span className="rounded-lg border border-primary/25 bg-secondary px-2.5 py-1.5 text-primary">Join on approved customer_id, total, filter</span>
          </div>
          <form className="flex flex-wrap items-end gap-4" onSubmit={(e) => { e.preventDefault(); if (valid) execute.mutate() }}>
            <div className="space-y-1.5">
              <Label htmlFor={`${wf.key}-threshold`}>Purchased more than (Rs.)</Label>
              <Input id={`${wf.key}-threshold`} inputMode="numeric" value={threshold} onChange={(e) => setThreshold(e.target.value.replace(/[^\d.]/g, ''))}
                className={cn('w-48 tabular', !valid && 'border-destructive')} aria-invalid={!valid} />
            </div>
            <label className="flex h-9 items-center gap-2 text-sm">
              <input type="checkbox" className="h-4 w-4 accent-[var(--color-primary)]" checked={unpaid} onChange={(e) => setUnpaid(e.target.checked)} />
              Only customers with unpaid invoices
            </label>
            <div className="flex gap-2">
              <Button type="submit" variant="brand" disabled={!valid || execute.isPending || !wf.is_active}>{execute.isPending ? <Loader2 className="animate-spin" /> : <Play />}Run workflow</Button>
              {isAdmin && <Button type="button" variant="outline" disabled={!changed || save.isPending} onClick={() => save.mutate()}><Save />Save as default</Button>}
            </div>
          </form>
          {!isAdmin && <p className="text-xs text-muted-foreground">You can run this workflow with your own threshold. Only administrators can change its saved default.</p>}
        </CardContent>
      </Card>

      {execute.isPending && <Card><CardContent className="flex items-center gap-2 p-5 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin text-primary" />Reading the three sources and calculating totals…</CardContent></Card>}
      {run.data && !execute.isPending && (
        <Card>
          <CardHeader className="pb-3"><CardTitle className="text-base">Result</CardTitle><CardDescription>{run.data.question} · {formatDateTime(run.data.started_at)} by {run.data.actor_label}</CardDescription></CardHeader>
          <CardContent><RunView run={run.data} /></CardContent>
        </Card>
      )}

      <Card>
        <CardHeader><CardTitle className="text-base">Run history</CardTitle><CardDescription>Every execution is stored with its tools, sources and result.</CardDescription></CardHeader>
        <CardContent>
          {runs.isLoading && <Skeleton className="h-24 rounded-xl" />}
          {runs.data && runs.data.length === 0 && <p className="text-sm text-muted-foreground">No runs yet.</p>}
          {runs.data && runs.data.length > 0 && (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow><TableHead>Started</TableHead><TableHead>Question</TableHead><TableHead>By</TableHead><TableHead>Status</TableHead><TableHead className="text-right">Matched</TableHead><TableHead className="text-right">Duration</TableHead></TableRow></TableHeader>
                <TableBody>
                  {runs.data.map((r) => (
                    <TableRow key={r.id} className={cn('cursor-pointer', selected === r.id && 'bg-secondary/60')} onClick={() => setPicked(r.id)}>
                      <TableCell className="whitespace-nowrap text-xs">{formatDateTime(r.started_at)}</TableCell>
                      <TableCell className="max-w-[360px] truncate text-xs">{r.question}</TableCell>
                      <TableCell className="text-xs">{r.actor_label}</TableCell>
                      <TableCell><RunStatusBadge status={r.status} /></TableCell>
                      <TableCell className="tabular text-right text-xs">{r.matched ?? '—'}</TableCell>
                      <TableCell className="tabular text-right text-xs">{r.duration_ms ?? '—'} ms</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

export function WorkflowsPage() {
  const q = useQuery({ queryKey: ['workflows'], queryFn: () => api<Workflow[]>('/workflows') })
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Intelligence" title="Workflows" description="Saved analyses the agent runs the same way every time: approved connectors, schema validation, ontology mappings and MCP tools, with a grounded result." />
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      {q.isLoading && <Skeleton className="h-64 rounded-xl" />}
      {q.data && q.data.length === 0 && <EmptyState icon={WorkflowIcon} title="No workflows" description="The development seed creates the high-value unpaid-invoice workflow." />}
      {/* Re-mount when the saved defaults change so the form shows them. */}
      {q.data?.map((wf) => <WorkflowCard key={`${wf.key}-${wf.updated_at}`} wf={wf} />)}
    </div>
  )
}

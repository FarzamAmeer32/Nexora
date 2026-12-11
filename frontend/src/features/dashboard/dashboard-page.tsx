import { useQuery } from '@tanstack/react-query'
import type { LucideIcon } from 'lucide-react'
import { Activity, ArrowUpRight, Bot, Gauge, Network, PlugZap, RefreshCw, ScrollText, ShieldCheck, Workflow } from 'lucide-react'
import { Link } from 'react-router-dom'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { CONNECTOR_LABEL, ConnectorIcon, ConnectorStatusBadge } from '@/components/common/status'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { api, type DashboardSummary, type Metric } from '@/lib/api/client'
import { cn, formatDateTime, timeAgo } from '@/lib/utils'
import { RunStatusBadge } from '@/features/agent/run-view'

const ACTION_LABEL: Record<string, string> = {
  'auth.login': 'Signed in', 'auth.logout': 'Signed out', 'system.seed': 'Workspace seeded', 'org.update': 'Updated organization settings',
  'connector.configure': 'Configured a connector', 'connector.test': 'Tested a connection', 'connector.discover': 'Discovered a schema',
  'connector.sync': 'Synced records', 'schema.edit': 'Edited a schema', 'mapping.approve': 'Approved a mapping', 'mapping.reject': 'Rejected a mapping',
  'mapping.revoke': 'Revoked a mapping', 'mapping.edit': 'Edited a mapping', 'mapping.create': 'Added a mapping', 'mapping.suggest': 'Requested mapping suggestions',
  'ontology.concept.create': 'Added a concept', 'ontology.concept.update': 'Edited a concept', 'ontology.concept.delete': 'Deleted a concept',
  'ontology.relationship.create': 'Added a relationship', 'ontology.relationship.update': 'Edited a relationship', 'ontology.relationship.delete': 'Deleted a relationship',
  'agent.run': 'Asked the agent a question', 'mcp.tool_call': 'Called a data lookup tool', 'workflow.update': 'Changed a workflow',
  'auth.session_revoked': 'Signed out a session', 'auth.lockout': 'Was locked out after failed sign-ins', 'tool.policy_update': 'Changed a tool permission',
  'audit.export': 'Exported the audit log', 'connector.secrets_rotated': 'Rotated connector secrets',
}

function PipelineCard({ data }: { data: DashboardSummary }) {
  const d = data.data_overview
  const total = d.valid_records + d.invalid_records
  const steps = [
    { label: 'Sources connected', value: `${d.connected_sources} of ${data.connector_health.length}`, warn: d.failed_sources > 0 ? `${d.failed_sources} failed` : null, to: '/integrations' },
    { label: 'Datasets discovered', value: String(d.datasets), warn: null, to: '/data-sources' },
    { label: 'Records validated', value: total ? `${Math.round((d.valid_records / total) * 100)}% valid` : 'None synced', warn: d.invalid_records ? `${d.invalid_records} invalid` : null, to: '/data-sources' },
    { label: 'Mappings approved', value: String(d.approved_mappings), warn: d.pending_mappings ? `${d.pending_mappings} to review` : null, to: '/ontology?tab=mappings' },
  ]
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between">
        <div className="space-y-1"><CardTitle>Data pipeline</CardTitle><CardDescription>From connected source to approved, canonical business records. Last sync {formatDateTime(d.last_synced_at)}.</CardDescription></div>
      </CardHeader>
      <CardContent>
        <ol className="grid gap-3 md:grid-cols-4">
          {steps.map((s, i) => (
            <li key={s.label}>
              <Link to={s.to} className="group block h-full rounded-xl border border-border/80 bg-muted/40 p-4 transition-colors hover:border-primary/30 hover:bg-white">
                <p className="flex items-center gap-2 text-xs text-muted-foreground"><span className="flex h-5 w-5 items-center justify-center rounded-full bg-secondary font-mono text-[10px] text-primary">{i + 1}</span>{s.label}</p>
                <p className="tabular mt-2 text-lg font-semibold">{s.value}</p>
                <p className={cn('mt-0.5 text-xs', s.warn ? 'text-warning' : 'text-muted-foreground')}>{s.warn ?? 'All clear'}</p>
              </Link>
            </li>
          ))}
        </ol>
      </CardContent>
    </Card>
  )
}

const METRIC_ICON: Record<string, LucideIcon> = {
  connected_sources: PlugZap,
  validated_records: ShieldCheck,
  ontology_concepts: Network,
  active_workflows: Workflow,
  audit_events: ScrollText,
}

function MetricCard({ m }: { m: Metric }) {
  const unavailable = m.origin === 'not_available'
  const Icon = METRIC_ICON[m.key] ?? Activity
  return (
    <Card className={cn('group relative overflow-hidden p-5 transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lift', unavailable && 'bg-white/55')}>
      {!unavailable && <div className="absolute inset-x-0 top-0 h-[3px] bg-[linear-gradient(90deg,var(--color-primary),var(--color-brand-violet),var(--color-brand-cyan))]" aria-hidden />}
      <div className="flex items-start justify-between gap-2">
        <div className={cn('flex h-9 w-9 items-center justify-center rounded-lg ring-1', unavailable ? 'bg-muted text-muted-foreground ring-border' : 'bg-secondary text-primary ring-primary/15')}>
          <Icon className="h-4 w-4" />
        </div>
        {m.origin === 'live' && <Badge variant="success" className="px-2 text-[10px]"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" aria-hidden />Live</Badge>}
        {m.origin === 'demo_seed' && <Badge variant="warning" className="px-2 text-[10px]">Demo data</Badge>}
        {unavailable && <Badge variant="muted" className="px-2 font-mono text-[10px]">{m.available_in}</Badge>}
      </div>
      <p className="mt-4 text-[13px] text-muted-foreground">{m.label}</p>
      <p className={cn('tabular mt-1 text-[30px] font-semibold leading-9 tracking-[-0.02em]', unavailable && 'text-muted-foreground/40')}>
        {unavailable ? '—' : m.value?.toLocaleString('en-PK')}
      </p>
      <p className="mt-1 truncate text-xs text-muted-foreground">{unavailable ? `Available in ${m.available_in}` : m.hint ?? ' '}</p>
    </Card>
  )
}

function ReadinessCard({ data, loading }: { data?: DashboardSummary; loading: boolean }) {
  const total = data?.connector_health.length ?? 0
  const connected = data?.connector_health.filter((c) => c.status === 'connected').length ?? 0
  const pct = total ? Math.round((connected / total) * 100) : 0
  return (
    <section className="surface-obsidian relative overflow-hidden rounded-2xl p-6 shadow-lift lg:col-span-7 sm:p-7">
      <div className="bg-dot-grid-light pointer-events-none absolute inset-0 [mask-image:radial-gradient(60%_80%_at_100%_0%,#000,transparent)]" aria-hidden />
      <div className="relative flex flex-col gap-6">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-obsidian-muted"><Gauge className="h-4 w-4 text-[#A9B6F2]" /><span className="eyebrow">Context layer readiness</span></div>
            <div className="mt-3 flex items-baseline gap-3">
              <span className="tabular text-5xl font-semibold tracking-[-0.03em] text-white">{loading ? '–' : connected}</span>
              <span className="text-sm text-obsidian-muted">of {total || 3} sources connected</span>
            </div>
          </div>
          <Button asChild variant="outline" size="sm" className="border-white/15 bg-white/10 text-white shadow-none hover:border-white/30 hover:bg-white/15">
            <Link to="/integrations">Manage integrations<ArrowUpRight /></Link>
          </Button>
        </header>
        <div>
          <div className="h-2 overflow-hidden rounded-full bg-white/10">
            <div className="h-full rounded-full bg-[linear-gradient(90deg,#8FD3EA,#A9B6F2,#C3BBFF)] shadow-[0_0_12px_rgba(169,182,242,0.7)] transition-[width] duration-700" style={{ width: `${Math.max(pct, 2)}%` }} />
          </div>
          <div className="mt-2 flex justify-between font-mono text-[11px] text-obsidian-muted"><span>{pct}% connected</span><span>Status from backend</span></div>
        </div>
        <ul className="grid gap-2.5 sm:grid-cols-3">
          {loading && Array.from({ length: 3 }).map((_, i) => <li key={i} className="h-[92px] animate-pulse rounded-xl bg-white/[0.06]" />)}
          {data?.connector_health.map((c) => (
            <li key={c.id} className="rounded-xl border border-white/10 bg-white/[0.05] p-3.5 backdrop-blur-sm transition-colors hover:bg-white/[0.08]">
              <div className="flex items-start gap-2.5">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/10 ring-1 ring-white/15"><ConnectorIcon type={c.type} className="h-4 w-4 text-[#C3CCF5]" /></div>
                <div className="min-w-0">
                  <p className="text-[13px] font-medium leading-snug text-white">{c.name}</p>
                  <p className="mt-0.5 text-[11px] text-obsidian-muted" title={`Last sync: ${formatDateTime(c.last_synced_at)}`}>{CONNECTOR_LABEL[c.type]} · {c.last_synced_at ? `synced ${timeAgo(c.last_synced_at)}` : 'never synced'}</p>
                </div>
              </div>
              <div className="mt-3"><ConnectorStatusBadge status={c.status} tone="dark" /></div>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

function ActivityCard({ data, loading }: { data?: DashboardSummary; loading: boolean }) {
  return (
    <Card className="flex flex-col lg:col-span-5">
      <CardHeader className="flex-row items-start justify-between">
        <div className="space-y-1"><CardTitle>Recent activity</CardTitle><CardDescription>Latest events from the audit log.</CardDescription></div>
        <Button asChild variant="ghost" size="sm" className="-mr-2 text-muted-foreground"><Link to="/audit">View all<ArrowUpRight /></Link></Button>
      </CardHeader>
      <CardContent className="flex-1">
        {loading && <div className="space-y-3"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-10" /></div>}
        {data && data.recent_activity.length === 0 && <p className="text-sm text-muted-foreground">No activity yet.</p>}
        <ol className="relative space-y-1">
          {data?.recent_activity.map((a, i) => {
            const ok = a.status === 'success'
            return (
              <li key={a.id} className="relative flex gap-3 rounded-lg p-2 transition-colors hover:bg-muted/60">
                {i < data.recent_activity.length - 1 && <span className="absolute left-[19px] top-9 h-[calc(100%-20px)] w-px bg-border" aria-hidden />}
                <span className={cn('relative mt-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-full ring-4 ring-white', ok ? 'bg-secondary' : 'bg-destructive/10')}>
                  <span className={cn('h-2 w-2 rounded-full', ok ? 'bg-primary' : 'bg-destructive')} />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[13px]"><span className="font-medium">{a.actor_label}</span> <span className="text-muted-foreground">{(ACTION_LABEL[a.action] ?? a.action).toLowerCase()}{ok ? '' : ' (failed)'}</span></p>
                  <p className="mt-0.5 font-mono text-[11px] text-muted-foreground">{a.action} · {timeAgo(a.created_at)}</p>
                </div>
              </li>
            )
          })}
        </ol>
      </CardContent>
    </Card>
  )
}

export function DashboardPage() {
  const q = useQuery({ queryKey: ['dashboard'], queryFn: () => api<DashboardSummary>('/dashboard/summary'), refetchInterval: 30_000 })

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Enterprise AI Context"
        title="Operational overview"
        description={q.data ? `Live status across connectors, ontology and AI runs for ${q.data.organization_name}.` : 'Live status across connectors, ontology and AI runs.'}
        actions={(
          <>
            {q.data && <span className="rounded-full border border-border bg-white/70 px-3 py-1.5 font-mono text-[11px] text-muted-foreground">Updated {formatDateTime(q.data.generated_at)}</span>}
            <Button variant="outline" size="sm" onClick={() => q.refetch()} disabled={q.isFetching}>
              <RefreshCw className={cn(q.isFetching && 'animate-spin')} />Refresh
            </Button>
          </>
        )}
      />
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}

      <div className="grid gap-6 lg:grid-cols-12">
        <ReadinessCard data={q.data} loading={q.isLoading} />
        <ActivityCard data={q.data} loading={q.isLoading} />
      </div>

      <section aria-label="Key metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {q.isLoading && Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[168px] rounded-xl" />)}
        {q.data?.metrics.map((m) => <MetricCard key={m.key} m={m} />)}
      </section>

      {q.data && <PipelineCard data={q.data} />}

      <Card>
        <CardHeader className="flex-row items-start justify-between">
          <div className="space-y-1"><CardTitle>Recent agent runs</CardTitle><CardDescription>Questions answered by the AI agent, with their status and result.</CardDescription></div>
          <Button asChild variant="outline" size="sm"><Link to="/agent"><Bot />Ask the agent</Link></Button>
        </CardHeader>
        <CardContent>
          {q.isLoading && <Skeleton className="h-24 rounded-xl" />}
          {q.data && q.data.recent_agent_runs.items.length === 0 && (
            <EmptyState icon={Bot} title="No agent runs yet" description="Ask a question on the AI Agent page or run the workflow. Each run appears here with its status and result." />
          )}
          {q.data && q.data.recent_agent_runs.items.length > 0 && (
            <ul className="divide-y divide-border/70">
              {q.data.recent_agent_runs.items.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{r.question}</p>
                    <p className="text-xs text-muted-foreground">{r.trigger === 'workflow' ? 'Workflow' : 'Chat'} · {r.actor_label} · {timeAgo(r.started_at)}{r.duration_ms != null ? ` · ${r.duration_ms} ms` : ''}</p>
                  </div>
                  {r.matched != null && <Badge variant="outline" className="tabular">{r.matched} matched</Badge>}
                  <RunStatusBadge status={r.status} />
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

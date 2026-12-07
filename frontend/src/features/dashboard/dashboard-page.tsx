import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Bot, CircleDot, History } from 'lucide-react'
import { Link } from 'react-router-dom'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { CONNECTOR_LABEL, ConnectorIcon, ConnectorStatusBadge } from '@/components/common/status'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { api, type DashboardSummary, type Metric } from '@/lib/api/client'
import { formatDateTime, timeAgo } from '@/lib/utils'

const ACTION_LABEL: Record<string, string> = {
  'auth.login': 'Signed in', 'auth.logout': 'Signed out', 'system.seed': 'Workspace seeded', 'org.update': 'Updated organization settings',
}

function MetricCard({ m }: { m: Metric }) {
  const unavailable = m.origin === 'not_available'
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm text-muted-foreground">{m.label}</p>
        {m.origin === 'live' && <Badge variant="success" className="px-1.5 text-[10px]">Live</Badge>}
        {m.origin === 'demo_seed' && <Badge variant="warning" className="px-1.5 text-[10px]">Demo data</Badge>}
      </div>
      <p className={`tabular mt-3 text-3xl font-semibold tracking-tight ${unavailable ? 'text-muted-foreground/50' : ''}`}>
        {unavailable ? '—' : m.value?.toLocaleString('en-PK')}
      </p>
      <p className="mt-1 text-xs text-muted-foreground">{unavailable ? `Available in ${m.available_in}` : m.hint ?? ' '}</p>
    </Card>
  )
}

export function DashboardPage() {
  const q = useQuery({ queryKey: ['dashboard'], queryFn: () => api<DashboardSummary>('/dashboard/summary'), refetchInterval: 30_000 })

  return (
    <div className="space-y-8">
      <PageHeader
        title="Dashboard"
        description={q.data ? `Operational overview for ${q.data.organization_name}.` : 'Operational overview for your workspace.'}
        actions={q.data && <span className="text-xs text-muted-foreground">Updated {formatDateTime(q.data.generated_at)}</span>}
      />
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}

      <section aria-label="Key metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {q.isLoading && Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[124px]" />)}
        {q.data?.metrics.map((m) => <MetricCard key={m.key} m={m} />)}
      </section>

      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader className="flex-row items-center justify-between">
            <div className="space-y-1"><CardTitle>Connector health</CardTitle><CardDescription>Status reported by the backend for each data source.</CardDescription></div>
            <Button asChild variant="ghost" size="sm"><Link to="/integrations">Manage<ArrowRight /></Link></Button>
          </CardHeader>
          <CardContent className="p-0">
            {q.isLoading ? <div className="space-y-2 p-5"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-10" /></div> : (
              <ul className="divide-y border-t">
                {q.data?.connector_health.map((c) => (
                  <li key={c.id} className="flex items-center gap-4 px-5 py-3.5">
                    <div className="flex h-9 w-9 items-center justify-center rounded-md bg-secondary text-primary"><ConnectorIcon type={c.type} className="h-4 w-4" /></div>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">{c.name}</p>
                      <p className="text-xs text-muted-foreground">{CONNECTOR_LABEL[c.type]} · Last sync: {formatDateTime(c.last_synced_at)}</p>
                    </div>
                    <ConnectorStatusBadge status={c.status} />
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Recent activity</CardTitle><CardDescription>From the audit log.</CardDescription></CardHeader>
          <CardContent>
            {q.isLoading && <div className="space-y-3"><Skeleton className="h-8" /><Skeleton className="h-8" /></div>}
            {q.data && q.data.recent_activity.length === 0 && <p className="text-sm text-muted-foreground">No activity yet.</p>}
            <ol className="space-y-4">
              {q.data?.recent_activity.map((a) => (
                <li key={a.id} className="flex gap-3 text-sm">
                  <CircleDot className={`mt-0.5 h-4 w-4 shrink-0 ${a.status === 'success' ? 'text-primary' : 'text-destructive'}`} />
                  <div className="min-w-0">
                    <p><span className="font-medium">{a.actor_label}</span> <span className="text-muted-foreground">{(ACTION_LABEL[a.action] ?? a.action).toLowerCase()}{a.status !== 'success' ? ' (failed)' : ''}</span></p>
                    <p className="text-xs text-muted-foreground">{timeAgo(a.created_at)}</p>
                  </div>
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex-row items-center justify-between">
          <div className="space-y-1"><CardTitle>Recent agent runs</CardTitle><CardDescription>Questions answered by the AI agent, with tools and sources used.</CardDescription></div>
          <History className="h-4 w-4 text-muted-foreground" />
        </CardHeader>
        <CardContent>
          <EmptyState icon={Bot} title="No agent runs yet" description={`The AI agent arrives in ${q.data?.recent_agent_runs.available_in ?? 'v0.3'}. Each run will appear here with its tools, sources and status.`} />
        </CardContent>
      </Card>
    </div>
  )
}

import { useQuery } from '@tanstack/react-query'
import { ArrowUpRight, CheckCircle2, Info, Loader2, Lock, RefreshCw, ScanSearch, Settings2, XCircle, Zap } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { PageHeader } from '@/components/common/page-header'
import { ErrorState } from '@/components/common/states'
import { CONNECTOR_LABEL, ConnectorIcon, ConnectorStatusBadge } from '@/components/common/status'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardFooter } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { api, type Connector, type DiscoverResult, type SyncResult, type TestResult } from '@/lib/api/client'
import { useApiMutation, useCan } from '@/lib/api/hooks'
import { cn, formatDateTime } from '@/lib/utils'
import { ConnectorConfigDialog } from './connector-config-dialog'

const ACTION_ICON = { configure: Settings2, test: Zap, discover: ScanSearch, sync: RefreshCw } as const

/** Per-connector accent so each source reads as its own system at a glance. */
const ACCENT: Record<Connector['type'], string> = {
  postgres: 'from-[#5065B5] to-[#3f50a0]',
  mongodb: 'from-[#2f8f6b] to-[#1c6f46]',
  rest_api: 'from-[#7b6cf6] to-[#5a4bd6]',
}

type LastResult = { ok: boolean; title: string; detail: string }

function settingsSummary(c: Connector): string | null {
  const s = (c.settings ?? {}) as Record<string, unknown>
  if (c.type === 'rest_api') return s.base_url ? String(s.base_url) : null
  if (!s.host) return null
  return `${s.username ? `${s.username}@` : ''}${s.host}:${s.port}/${s.database}${c.type === 'postgres' && s.schema ? ` · schema ${s.schema}` : ''}`
}

function ConnectorCard({ c }: { c: Connector }) {
  const [configOpen, setConfigOpen] = useState(false)
  const [last, setLast] = useState<LastResult | null>(null)
  const test = useApiMutation<void, TestResult>(() => ({ path: `/connectors/${c.id}/test` }), {
    onSuccess: (r) => setLast({ ok: r.ok, title: r.ok ? 'Connection test passed' : 'Connection test failed', detail: r.ok ? `${r.message} (${r.latency_ms} ms)` : r.message }),
  })
  const discover = useApiMutation<void, DiscoverResult>(() => ({ path: `/connectors/${c.id}/discover` }), {
    success: (r) => `Found ${r.datasets.length} dataset(s), ${r.suggestions_created} new mapping suggestion(s).`,
    onSuccess: (r) => setLast({ ok: true, title: 'Schema discovered', detail: r.datasets.map((d) => `${d.dataset} v${d.version} (${d.field_count} fields${d.change === 'unchanged' ? ', unchanged' : ''})`).join(', ') }),
  })
  const sync = useApiMutation<void, SyncResult>(() => ({ path: `/connectors/${c.id}/sync` }), {
    success: () => 'Records synced and validated.',
    onSuccess: (r) => setLast({ ok: true, title: 'Records synced', detail: r.datasets.map((d) => `${d.dataset}: ${d.valid} valid, ${d.invalid} invalid`).join(' · ') + (r.truncated ? ' (limit reached)' : '') }),
  })
  const running = { test, discover, sync }
  const busy = test.isPending || discover.isPending || sync.isPending
  const failedAction = [discover, sync].find((m) => m.isError)
  const summary = settingsSummary(c)
  const stats = c.stats

  const onAction = (key: string) => {
    setLast(null)
    if (key === 'configure') setConfigOpen(true)
    else running[key as keyof typeof running]?.mutate()
  }

  return (
    <Card className="group flex flex-col overflow-hidden transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lift">
      <div className="relative h-20 overflow-hidden bg-[linear-gradient(135deg,#f5f6fb,#e9ecf7)]">
        <div className="bg-dot-grid absolute inset-0 [mask-image:linear-gradient(to_left,#000,transparent)]" aria-hidden />
        <div className={`absolute -right-6 -top-10 h-28 w-28 rounded-full bg-gradient-to-br ${ACCENT[c.type]} opacity-20 blur-2xl transition-opacity group-hover:opacity-35`} aria-hidden />
        <div className="absolute right-4 top-4"><ConnectorStatusBadge status={c.status} /></div>
      </div>
      <CardContent className="-mt-7 flex-1 space-y-4 p-6 pt-0">
        <div className={`relative flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br ${ACCENT[c.type]} text-white shadow-lift ring-4 ring-white`}>
          <ConnectorIcon type={c.type} className="h-6 w-6" />
        </div>
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-base font-semibold tracking-tight">{c.name}</h3>
            <Badge variant="outline" className="gap-1 px-2 text-[10px] text-muted-foreground"><Lock className="h-2.5 w-2.5" />Read-only</Badge>
          </div>
          <p className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground" title={summary ?? undefined}>{summary ?? CONNECTOR_LABEL[c.type]}</p>
        </div>
        <p className="text-sm leading-relaxed text-muted-foreground">{c.description}</p>
        <dl className="grid grid-cols-3 divide-x divide-border/80 rounded-xl border border-border/80 bg-muted/50 text-xs">
          <div className="p-3"><dt className="text-muted-foreground">Datasets</dt><dd className="tabular mt-1 text-sm font-semibold">{stats?.datasets ?? 0}</dd></div>
          <div className="p-3"><dt className="text-muted-foreground">Valid records</dt><dd className="tabular mt-1 text-sm font-semibold">{stats?.valid_records ?? 0}</dd></div>
          <div className="p-3"><dt className="text-muted-foreground">Invalid</dt><dd className={cn('tabular mt-1 text-sm font-semibold', (stats?.invalid_records ?? 0) > 0 && 'text-warning')}>{stats?.invalid_records ?? 0}</dd></div>
        </dl>
        <dl className="grid grid-cols-2 gap-3 text-xs">
          <div><dt className="text-muted-foreground">Last synchronization</dt><dd className="mt-0.5 font-medium">{formatDateTime(c.last_synced_at)}</dd></div>
          <div><dt className="text-muted-foreground">Last tested</dt><dd className="mt-0.5 font-medium">{formatDateTime(c.last_tested_at)}</dd></div>
        </dl>
        {(stats?.pending_mappings ?? 0) > 0 && (
          <Link to="/ontology?tab=mappings" className="flex items-center justify-between rounded-lg border border-warning/25 bg-warning/5 px-3 py-2 text-xs font-medium text-warning hover:bg-warning/10">
            {stats?.pending_mappings} mapping suggestion(s) to review<ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
        )}
        {last ? (
          <div role="status" className={cn('flex gap-2 rounded-lg border px-3 py-2 text-xs', last.ok ? 'border-success/25 bg-success/5' : 'border-destructive/25 bg-destructive/5')}>
            {last.ok ? <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-success" /> : <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive" />}
            <div><p className={cn('font-medium', last.ok ? 'text-success' : 'text-destructive')}>{last.title}</p><p className="mt-0.5 text-muted-foreground">{last.detail}</p></div>
          </div>
        ) : failedAction ? (
          <p role="alert" className="rounded-lg border border-destructive/25 bg-destructive/5 px-3 py-2 text-xs text-destructive">{failedAction.error?.message}</p>
        ) : c.status_message && <p className="text-xs text-muted-foreground">{c.status_message}</p>}
      </CardContent>
      <CardFooter className="flex-wrap justify-end">
        {(c.actions ?? []).map((a) => {
          const Icon = ACTION_ICON[a.key as keyof typeof ACTION_ICON] ?? Settings2
          const pending = running[a.key as keyof typeof running]?.isPending
          const button = (
            <Button variant={a.key === 'configure' ? 'default' : 'outline'} size="sm" disabled={!a.enabled || busy} onClick={() => onAction(a.key)}>
              {pending ? <Loader2 className="animate-spin" /> : <Icon />}{a.label}
            </Button>
          )
          return a.enabled ? <span key={a.key}>{button}</span> : (
            <Tooltip key={a.key}>
              <TooltipTrigger asChild><span tabIndex={0} aria-label={`${a.label}: ${a.reason}`}>{button}</span></TooltipTrigger>
              <TooltipContent>{a.reason}</TooltipContent>
            </Tooltip>
          )
        })}
      </CardFooter>
      {configOpen && <ConnectorConfigDialog connector={c} open={configOpen} onOpenChange={setConfigOpen} />}
    </Card>
  )
}

const STEPS = ['Configure the connection', 'Test it', 'Discover the schema', 'Sync and validate records', 'Approve field mappings']

export function IntegrationsPage() {
  const isAdmin = useCan('connectors:manage')
  const q = useQuery({ queryKey: ['connectors'], queryFn: () => api<Connector[]>('/connectors') })
  const connected = q.data?.filter((c) => c.status === 'connected').length ?? 0
  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Data"
        title="Integrations"
        description="Connect the business systems Nexora reads from. All connectors are read-only."
        actions={q.data && <span className="rounded-full border border-border bg-white/70 px-3 py-1.5 font-mono text-[11px] text-muted-foreground">{connected} / {q.data.length} connected</span>}
      />
      <div className="border-gradient flex items-start gap-3 rounded-xl bg-[linear-gradient(135deg,rgba(228,233,250,0.9),rgba(255,255,255,0.7))] p-4 text-sm shadow-soft">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-primary shadow-soft ring-1 ring-primary/15"><Info className="h-4 w-4" /></div>
        <div className="space-y-2 pt-1">
          <p className="text-secondary-foreground">
            {isAdmin
              ? 'A connector is only marked connected after a real connection test passes. Credentials are encrypted and never shown again.'
              : 'Administrators manage connectors. You can see their status and what has been synced.'}
          </p>
          <ol className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {STEPS.map((s, i) => <li key={s}><span className="font-mono text-primary">{i + 1}.</span> {s}</li>)}
          </ol>
        </div>
      </div>
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        {q.isLoading && Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-96 rounded-xl" />)}
        {q.data?.map((c) => <ConnectorCard key={c.id} c={c} />)}
      </div>
    </div>
  )
}

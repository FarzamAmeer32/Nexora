import { useQuery } from '@tanstack/react-query'
import { Info, Lock, Settings2, Zap } from 'lucide-react'
import { PageHeader } from '@/components/common/page-header'
import { ErrorState } from '@/components/common/states'
import { CONNECTOR_LABEL, ConnectorIcon, ConnectorStatusBadge } from '@/components/common/status'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardFooter } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { api, type Connector } from '@/lib/api/client'
import { formatDateTime } from '@/lib/utils'

const ACTION_ICON = { configure: Settings2, test: Zap } as const

/** Per-connector accent so each source reads as its own system at a glance. */
const ACCENT: Record<Connector['type'], string> = {
  postgres: 'from-[#5065B5] to-[#3f50a0]',
  mongodb: 'from-[#2f8f6b] to-[#1c6f46]',
  rest_api: 'from-[#7b6cf6] to-[#5a4bd6]',
}

function ConnectorCard({ c }: { c: Connector }) {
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
          <p className="mt-0.5 font-mono text-[11px] text-muted-foreground">{CONNECTOR_LABEL[c.type]}</p>
        </div>
        <p className="text-sm leading-relaxed text-muted-foreground">{c.description}</p>
        <dl className="grid grid-cols-2 divide-x divide-border/80 rounded-xl border border-border/80 bg-muted/50 text-xs">
          <div className="p-3"><dt className="text-muted-foreground">Last synchronization</dt><dd className="mt-1 font-medium">{formatDateTime(c.last_synced_at)}</dd></div>
          <div className="p-3"><dt className="text-muted-foreground">Last tested</dt><dd className="mt-1 font-medium">{formatDateTime(c.last_tested_at)}</dd></div>
        </dl>
        {c.status_message && <p className="text-xs text-muted-foreground">{c.status_message}</p>}
      </CardContent>
      <CardFooter className="justify-end">
        {(c.actions ?? []).map((a) => {
          const Icon = ACTION_ICON[a.key as keyof typeof ACTION_ICON] ?? Settings2
          const button = <Button variant={a.key === 'configure' ? 'default' : 'outline'} size="sm" disabled={!a.enabled}><Icon />{a.label}</Button>
          return a.enabled ? <span key={a.key}>{button}</span> : (
            <Tooltip key={a.key}>
              <TooltipTrigger asChild><span tabIndex={0} aria-label={`${a.label}: ${a.reason}`}>{button}</span></TooltipTrigger>
              <TooltipContent>{a.reason}</TooltipContent>
            </Tooltip>
          )
        })}
      </CardFooter>
    </Card>
  )
}

export function IntegrationsPage() {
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
        <p className="pt-1 text-secondary-foreground">Connection setup and testing arrive in v0.2. Statuses here come straight from the backend, and a connector is only marked connected after a real connection test passes.</p>
      </div>
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        {q.isLoading && Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-80 rounded-xl" />)}
        {q.data?.map((c) => <ConnectorCard key={c.id} c={c} />)}
      </div>
    </div>
  )
}

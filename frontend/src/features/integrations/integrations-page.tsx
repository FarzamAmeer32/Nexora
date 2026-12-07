import { useQuery } from '@tanstack/react-query'
import { Info, Settings2, Zap } from 'lucide-react'
import { PageHeader } from '@/components/common/page-header'
import { ErrorState } from '@/components/common/states'
import { CONNECTOR_LABEL, ConnectorIcon, ConnectorStatusBadge } from '@/components/common/status'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardFooter } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { api, type Connector } from '@/lib/api/client'
import { formatDateTime } from '@/lib/utils'

const ACTION_ICON = { configure: Settings2, test: Zap } as const

function ConnectorCard({ c }: { c: Connector }) {
  return (
    <Card className="flex flex-col">
      <CardContent className="flex-1 space-y-4 p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-secondary text-primary"><ConnectorIcon type={c.type} /></div>
            <div>
              <h3 className="text-sm font-semibold">{c.name}</h3>
              <p className="text-xs text-muted-foreground">{CONNECTOR_LABEL[c.type]}</p>
            </div>
          </div>
          <ConnectorStatusBadge status={c.status} />
        </div>
        <p className="text-sm leading-relaxed text-muted-foreground">{c.description}</p>
        <dl className="grid grid-cols-2 gap-3 rounded-md bg-muted/60 p-3 text-xs">
          <div><dt className="text-muted-foreground">Last synchronization</dt><dd className="mt-0.5 font-medium">{formatDateTime(c.last_synced_at)}</dd></div>
          <div><dt className="text-muted-foreground">Last tested</dt><dd className="mt-0.5 font-medium">{formatDateTime(c.last_tested_at)}</dd></div>
        </dl>
        {c.status_message && <p className="text-xs text-muted-foreground">{c.status_message}</p>}
      </CardContent>
      <CardFooter className="justify-end">
        {(c.actions ?? []).map((a) => {
          const Icon = ACTION_ICON[a.key as keyof typeof ACTION_ICON] ?? Settings2
          const button = <Button variant={a.key === 'configure' ? 'outline' : 'secondary'} size="sm" disabled={!a.enabled}><Icon />{a.label}</Button>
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
  return (
    <div className="space-y-6">
      <PageHeader title="Integrations" description="Connect the business systems Nexora reads from. All connectors are read-only." />
      <div className="flex items-start gap-3 rounded-lg border border-primary/20 bg-secondary/60 p-4 text-sm">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <p className="text-secondary-foreground">Connection setup and testing arrive in v0.2. Statuses here come straight from the backend, and a connector is only marked connected after a real connection test passes.</p>
      </div>
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {q.isLoading && Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-72" />)}
        {q.data?.map((c) => <ConnectorCard key={c.id} c={c} />)}
      </div>
    </div>
  )
}

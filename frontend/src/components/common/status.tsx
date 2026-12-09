import { Database, Globe, Leaf } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { Connector } from '@/lib/api/client'

const STATUS: Record<Connector['status'], { label: string; variant: 'success' | 'destructive' | 'warning' | 'muted' }> = {
  connected: { label: 'Connected', variant: 'success' },
  failed: { label: 'Failed', variant: 'destructive' },
  untested: { label: 'Untested', variant: 'warning' },
  not_configured: { label: 'Not configured', variant: 'muted' },
}

export function ConnectorStatusBadge({ status }: { status: Connector['status'] }) {
  const s = STATUS[status]
  return (
    <Badge variant={s.variant}>
      <span className={`h-1.5 w-1.5 rounded-full bg-current ${status === 'connected' ? 'shadow-[0_0_6px_currentColor]' : ''}`} aria-hidden />
      {s.label}
    </Badge>
  )
}

export function ConnectorIcon({ type, className = 'h-5 w-5' }: { type: Connector['type']; className?: string }) {
  if (type === 'postgres') return <Database className={className} />
  if (type === 'mongodb') return <Leaf className={className} />
  return <Globe className={className} />
}

export const CONNECTOR_LABEL: Record<Connector['type'], string> = { postgres: 'PostgreSQL', mongodb: 'MongoDB', rest_api: 'REST API' }

export function MilestoneBadge({ version, note }: { version: string; note?: string }) {
  const badge = <Badge variant="secondary" className="font-mono text-[11px]">Coming in {version}</Badge>
  if (!note) return badge
  return (
    <Tooltip>
      <TooltipTrigger asChild><span tabIndex={0}>{badge}</span></TooltipTrigger>
      <TooltipContent>{note}</TooltipContent>
    </Tooltip>
  )
}

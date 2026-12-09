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

const DARK_TONE: Record<Connector['status'], string> = {
  connected: 'border-emerald-300/25 bg-emerald-300/10 text-emerald-200',
  failed: 'border-red-300/25 bg-red-300/10 text-red-200',
  untested: 'border-amber-300/25 bg-amber-300/10 text-amber-200',
  not_configured: 'border-white/15 bg-white/[0.06] text-white/70',
}

export function ConnectorStatusBadge({ status, tone = 'light' }: { status: Connector['status']; tone?: 'light' | 'dark' }) {
  const s = STATUS[status]
  return (
    <Badge variant={s.variant} className={tone === 'dark' ? DARK_TONE[status] : undefined}>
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

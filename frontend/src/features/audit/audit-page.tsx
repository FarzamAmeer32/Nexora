import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, ScrollText } from 'lucide-react'
import { useState } from 'react'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, type AuditPage } from '@/lib/api/client'
import { formatDateTime } from '@/lib/utils'

const PAGE = 25

export function AuditPageView() {
  const [offset, setOffset] = useState(0)
  const q = useQuery({ queryKey: ['audit', offset], queryFn: () => api<AuditPage>(`/audit?limit=${PAGE}&offset=${offset}`) })
  const total = q.data?.total ?? 0

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Governance" title="Audit Logs" actions={q.data && <span className="rounded-full border border-border bg-white/70 px-3 py-1.5 font-mono text-[11px] text-muted-foreground">{total.toLocaleString()} events</span>} description="An append-only record of sign-ins, configuration changes, agent runs and tool calls in this organization." />
      {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
      <Card className="overflow-hidden">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Time</TableHead><TableHead>User</TableHead><TableHead>Action</TableHead><TableHead>Target</TableHead><TableHead>Status</TableHead><TableHead>Run ID</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {q.isLoading && Array.from({ length: 5 }).map((_, i) => (
              <TableRow key={i}><TableCell colSpan={6}><Skeleton className="h-5" /></TableCell></TableRow>
            ))}
            {q.data?.items.map((e) => (
              <TableRow key={e.id}>
                <TableCell className="tabular whitespace-nowrap font-mono text-xs text-muted-foreground">{formatDateTime(e.created_at)}</TableCell>
                <TableCell><span className="flex items-center gap-2.5 font-medium"><span className="flex h-6 w-6 items-center justify-center rounded-full bg-[linear-gradient(135deg,#6377cc,#3f50a0)] text-[10px] font-semibold uppercase text-white">{e.actor_label.charAt(0)}</span>{e.actor_label}</span></TableCell>
                <TableCell><code className="rounded-md border border-primary/15 bg-secondary/70 px-2 py-0.5 font-mono text-[11px] text-secondary-foreground">{e.action}</code></TableCell>
                <TableCell className="text-muted-foreground">{e.target_type ?? '—'}</TableCell>
                <TableCell><Badge variant={e.status === 'success' ? 'success' : 'destructive'} className="capitalize"><span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />{e.status}</Badge></TableCell>
                <TableCell className="font-mono text-xs text-muted-foreground">{e.run_id ?? '—'}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {q.data && q.data.items.length === 0 && <div className="p-6"><EmptyState icon={ScrollText} title="No audit events" description="Events appear here as people use the workspace." /></div>}
        <div className="flex items-center justify-between border-t border-border/70 bg-muted/40 px-5 py-3 text-sm text-muted-foreground">
          <span className="tabular font-mono text-xs">{total === 0 ? '0 events' : `${offset + 1}–${Math.min(offset + PAGE, total)} of ${total}`}</span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}><ChevronLeft />Previous</Button>
            <Button variant="outline" size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next<ChevronRight /></Button>
          </div>
        </div>
      </Card>
    </div>
  )
}

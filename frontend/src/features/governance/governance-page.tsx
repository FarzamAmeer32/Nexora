import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Database, Lock, Minus, ShieldCheck, Wrench } from 'lucide-react'
import { PageHeader } from '@/components/common/page-header'
import { ErrorState } from '@/components/common/states'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, type PermissionRow, type ToolGovernance } from '@/lib/api/client'
import { cn, timeAgo } from '@/lib/utils'

const ROLES = ['admin', 'manager'] as const
const ROLE_LABEL: Record<string, string> = { admin: 'Administrators', manager: 'Managers' }

function RoleToggle({ tool, role, enabled }: { tool: string; role: string; enabled: boolean }) {
  const qc = useQueryClient()
  const m = useMutation({
    mutationFn: (next: boolean) => api<ToolGovernance>(`/governance/tools/${tool}/roles/${role}`, { method: 'PUT', body: JSON.stringify({ enabled: next }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['governance'] }); qc.invalidateQueries({ queryKey: ['agent'] }); qc.invalidateQueries({ queryKey: ['audit'] }) },
  })
  const id = `${tool}-${role}`
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-border/70 bg-white/60 px-3.5 py-2.5">
      <label htmlFor={id} className="text-sm font-medium">{ROLE_LABEL[role] ?? role}</label>
      <button
        id={id} type="button" role="switch" aria-checked={enabled} disabled={m.isPending}
        onClick={() => m.mutate(!enabled)}
        className={cn('relative h-6 w-11 shrink-0 rounded-full border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60',
          enabled ? 'border-primary bg-primary' : 'border-border bg-muted')}
      >
        <span className={cn('absolute top-[2px] h-[18px] w-[18px] rounded-full bg-white shadow transition-[left]', enabled ? 'left-[22px]' : 'left-[2px]')} />
        <span className="sr-only">{enabled ? 'On' : 'Off'}</span>
      </button>
      {m.isError && <span className="text-xs text-destructive">{(m.error as Error).message}</span>}
    </div>
  )
}

function ToolCard({ t }: { t: ToolGovernance }) {
  const changed = ROLES.some((r) => t.roles[r] !== t.default_roles.includes(r))
  return (
    <Card className="flex flex-col">
      <CardHeader className="space-y-2">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-secondary text-primary"><Wrench className="h-4 w-4" /></span>
            <div>
              <CardTitle className="text-base">{t.title}</CardTitle>
              <code className="font-mono text-[11px] text-muted-foreground">{t.name}</code>
            </div>
          </div>
          <div className="flex flex-wrap justify-end gap-1.5">
            {t.read_only && <Badge variant="success"><Lock className="h-3 w-3" />Read-only</Badge>}
            {changed && <Badge variant="warning">Changed from default</Badge>}
          </div>
        </div>
        <CardDescription>{t.description}</CardDescription>
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Database className="h-3.5 w-3.5" />{t.concept} · {t.source_hint}</p>
      </CardHeader>
      <CardContent className="mt-auto space-y-3">
        <div className="space-y-2">
          <p className="eyebrow text-muted-foreground">Who may call it</p>
          {ROLES.map((r) => <RoleToggle key={r} tool={t.name} role={r} enabled={t.roles[r] ?? false} />)}
        </div>
        <dl className="grid grid-cols-3 gap-2 rounded-xl bg-muted/50 p-3 text-center">
          <div><dt className="text-[11px] text-muted-foreground">Calls, 7 days</dt><dd className="tabular text-lg font-semibold">{t.usage.calls_7d}</dd></div>
          <div><dt className="text-[11px] text-muted-foreground">Denied</dt><dd className={cn('tabular text-lg font-semibold', t.usage.denied_7d > 0 && 'text-warning')}>{t.usage.denied_7d}</dd></div>
          <div><dt className="text-[11px] text-muted-foreground">Errors</dt><dd className={cn('tabular text-lg font-semibold', t.usage.errors_7d > 0 && 'text-destructive')}>{t.usage.errors_7d}</dd></div>
        </dl>
        <p className="text-xs text-muted-foreground">{t.usage.last_called_at ? `Last called ${timeAgo(t.usage.last_called_at)}` : 'Not called yet'}</p>
      </CardContent>
    </Card>
  )
}

export function GovernancePage() {
  const tools = useQuery({ queryKey: ['governance', 'tools'], queryFn: () => api<ToolGovernance[]>('/governance/tools') })
  const matrix = useQuery({ queryKey: ['governance', 'permissions'], queryFn: () => api<PermissionRow[]>('/governance/permissions') })

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Governance" title="Tool governance"
        description="The AI agent and external MCP clients reach business data only through these read-only tools. Choose which roles may call each one; every change is recorded in the audit log and takes effect on the next call." />
      {tools.isError && <ErrorState message={(tools.error as Error).message} onRetry={() => tools.refetch()} />}
      <div className="grid gap-5 lg:grid-cols-2 2xl:grid-cols-3">
        {tools.isLoading && Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-80 rounded-2xl" />)}
        {tools.data?.map((t) => <ToolCard key={t.name} t={t} />)}
      </div>

      <Card className="overflow-hidden">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><ShieldCheck className="h-4 w-4 text-primary" />Role permissions</CardTitle>
          <CardDescription>What each role can do across Nexora. These are fixed in this release and enforced on every API request.</CardDescription>
        </CardHeader>
        {matrix.isError && <div className="p-5"><ErrorState message={(matrix.error as Error).message} onRetry={() => matrix.refetch()} /></div>}
        <Table>
          <TableHeader><TableRow className="hover:bg-transparent"><TableHead>Permission</TableHead><TableHead>What it allows</TableHead>{ROLES.map((r) => <TableHead key={r} className="text-center">{ROLE_LABEL[r]}</TableHead>)}</TableRow></TableHeader>
          <TableBody>
            {matrix.isLoading && <TableRow><TableCell colSpan={4}><Skeleton className="h-5" /></TableCell></TableRow>}
            {matrix.data?.map((p) => (
              <TableRow key={p.permission}>
                <TableCell><code className="font-mono text-[11px] text-secondary-foreground">{p.permission}</code></TableCell>
                <TableCell className="text-sm">{p.description}</TableCell>
                {ROLES.map((r) => (
                  <TableCell key={r} className="text-center">
                    {p.roles[r] ? <Check className="mx-auto h-4 w-4 text-success" aria-label="Allowed" /> : <Minus className="mx-auto h-4 w-4 text-muted-foreground/60" aria-label="Not allowed" />}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  )
}

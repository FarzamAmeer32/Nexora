import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useAuth } from '@/app/auth'
import { PageHeader } from '@/components/common/page-header'
import { ErrorState } from '@/components/common/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { api, type AgentSettings, type AuthSession, type Organization } from '@/lib/api/client'
import { formatDateTime } from '@/lib/utils'

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="grid gap-1.5 sm:grid-cols-[180px_1fr] sm:items-center"><dt className="text-sm text-muted-foreground">{label}</dt><dd className="text-sm">{children}</dd></div>
}

export function SettingsPage() {
  const { user, can } = useAuth()
  const isAdmin = can('org:manage')
  const qc = useQueryClient()
  const org = useQuery({ queryKey: ['org'], queryFn: () => api<Organization>('/org') })
  const [form, setForm] = useState({ name: '', timezone: '', currency: '', date_format: '' })
  const [saved, setSaved] = useState(false)
  const [loadedFor, setLoadedFor] = useState<string | null>(null)
  // Initialise the form once per loaded organization version (derived during render, no effect).
  if (org.data && loadedFor !== org.data.id + org.data.name) {
    setLoadedFor(org.data.id + org.data.name)
    setForm({ name: org.data.name, ...org.data.settings })
  }

  const save = useMutation({
    mutationFn: () => api<Organization>('/org', { method: 'PATCH', body: JSON.stringify({ name: form.name, settings: { timezone: form.timezone, currency: form.currency, date_format: form.date_format } }) }),
    onSuccess: (data) => { qc.setQueryData(['org'], data); qc.invalidateQueries({ queryKey: ['dashboard'] }); setSaved(true) },
  })

  function onSubmit(e: FormEvent) { e.preventDefault(); setSaved(false); save.mutate() }
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => { setSaved(false); setForm({ ...form, [k]: e.target.value }) }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Governance" title="Settings" description="Organization workspace, your profile and workspace preferences." />
      {org.isError && <ErrorState message={(org.error as Error).message} onRetry={() => org.refetch()} />}
      <div className="grid gap-6 xl:grid-cols-3">
        <form onSubmit={onSubmit} className="xl:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle>Organization workspace</CardTitle>
              <CardDescription>{isAdmin ? 'Administrators can change the name and preferences.' : 'Only administrators can change these settings.'}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              {org.isLoading ? <Skeleton className="h-48" /> : org.data && (
                <>
                  <dl className="space-y-3">
                    <Field label="Workspace ID"><code className="rounded-md border border-border bg-muted px-2 py-0.5 font-mono text-xs">{org.data.workspace_code}</code></Field>
                    <Field label="Slug"><code className="rounded-md border border-border bg-muted px-2 py-0.5 font-mono text-xs">{org.data.slug}</code></Field>
                    <Field label="Members">{org.data.member_count}</Field>
                    <Field label="Created">{formatDateTime(org.data.created_at)}</Field>
                  </dl>
                  <div className="grid gap-4 border-t pt-5 sm:grid-cols-2">
                    <div className="space-y-2 sm:col-span-2"><Label htmlFor="org-name">Organization name</Label><Input id="org-name" value={form.name} onChange={set('name')} disabled={!isAdmin} /></div>
                    <div className="space-y-2"><Label htmlFor="tz">Time zone</Label><Input id="tz" value={form.timezone} onChange={set('timezone')} disabled={!isAdmin} /></div>
                    <div className="space-y-2"><Label htmlFor="cur">Currency</Label><Input id="cur" value={form.currency} onChange={set('currency')} disabled={!isAdmin} /></div>
                    <div className="space-y-2"><Label htmlFor="df">Date format</Label><Input id="df" value={form.date_format} onChange={set('date_format')} disabled={!isAdmin} /></div>
                  </div>
                </>
              )}
            </CardContent>
            {isAdmin && (
              <CardFooter className="justify-between">
                <span className="text-sm">
                  {save.isError && <span className="text-destructive">{(save.error as Error).message}</span>}
                  {saved && <span className="text-success">Saved.</span>}
                </span>
                <Button type="submit" disabled={save.isPending || form.name.trim().length < 2}>{save.isPending && <Loader2 className="animate-spin" />}Save changes</Button>
              </CardFooter>
            )}
          </Card>
        </form>
        <section className="surface-obsidian relative h-fit overflow-hidden rounded-xl p-6 shadow-lift">
          <div className="bg-dot-grid-light pointer-events-none absolute inset-0 [mask-image:radial-gradient(70%_60%_at_100%_0%,#000,transparent)]" aria-hidden />
          <div className="relative">
            <p className="eyebrow text-obsidian-muted">Your profile</p>
            <div className="mt-4 flex items-center gap-3">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[linear-gradient(135deg,#8FA0E0,#5065B5_55%,#7b6cf6)] text-base font-semibold text-white shadow-glow ring-1 ring-white/20">
                {(user?.full_name ?? '?').split(' ').map((p) => p[0]).slice(0, 2).join('')}
              </div>
              <div className="min-w-0">
                <p className="truncate font-semibold text-white">{user?.full_name}</p>
                <p className="truncate text-[13px] text-obsidian-muted">{user?.email}</p>
              </div>
            </div>
            <dl className="mt-6 space-y-3 border-t border-white/10 pt-5 text-sm">
              <div className="flex items-center justify-between"><dt className="text-obsidian-muted">Role</dt><dd><Badge variant="obsidian" className="capitalize">{user?.role}</Badge></dd></div>
              <div className="flex items-center justify-between gap-4"><dt className="text-obsidian-muted">Last sign-in</dt><dd className="text-right font-mono text-xs text-white/85">{formatDateTime(user?.last_login_at)}</dd></div>
            </dl>
          </div>
        </section>
      </div>
      <SessionsCard />
      <AgentSettingsCard />
    </div>
  )
}

function describeDevice(ua: string): string {
  if (!ua) return 'Unknown device'
  const browser = /Edg\//.test(ua) ? 'Edge' : /Chrome\//.test(ua) ? 'Chrome' : /Firefox\//.test(ua) ? 'Firefox' : /Safari\//.test(ua) ? 'Safari' : /python|httpx|curl/i.test(ua) ? 'API client' : 'Browser'
  const os = /Windows/.test(ua) ? 'Windows' : /Mac OS X/.test(ua) ? 'macOS' : /Android/.test(ua) ? 'Android' : /iPhone|iPad/.test(ua) ? 'iOS' : /Linux/.test(ua) ? 'Linux' : ''
  return os ? `${browser} on ${os}` : browser
}

function SessionsCard() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['auth', 'sessions'], queryFn: () => api<AuthSession[]>('/auth/sessions') })
  const done = () => qc.invalidateQueries({ queryKey: ['auth', 'sessions'] })
  const revoke = useMutation({ mutationFn: (id: string) => api(`/auth/sessions/${id}/revoke`, { method: 'POST' }), onSuccess: done })
  const others = useMutation({ mutationFn: () => api('/auth/sessions/revoke-others', { method: 'POST' }), onSuccess: done })
  const otherCount = (q.data ?? []).filter((s) => !s.current).length
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-4 space-y-0">
        <div className="space-y-1.5">
          <CardTitle>Where you're signed in</CardTitle>
          <CardDescription>Each sign-in stays active for up to 7 days while it is used. Sign out a device you don't recognise; it loses access immediately.</CardDescription>
        </div>
        <Button variant="outline" size="sm" disabled={otherCount === 0 || others.isPending} onClick={() => others.mutate()}>{others.isPending && <Loader2 className="animate-spin" />}Sign out other sessions</Button>
      </CardHeader>
      <CardContent>
        {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
        {q.isLoading && <Skeleton className="h-16" />}
        <ul className="divide-y divide-border/70">
          {q.data?.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="flex items-center gap-2 text-sm font-medium">{describeDevice(s.user_agent)}{s.current && <Badge variant="success">This device</Badge>}</p>
                <p className="text-xs text-muted-foreground">{s.ip_address || 'Unknown address'} · signed in {formatDateTime(s.created_at)} · last active {formatDateTime(s.last_used_at)}</p>
              </div>
              {!s.current && <Button variant="ghost" size="sm" disabled={revoke.isPending} onClick={() => revoke.mutate(s.id)}>Sign out</Button>}
            </li>
          ))}
        </ul>
        {(revoke.isError || others.isError) && <p className="text-sm text-destructive">{((revoke.error ?? others.error) as Error).message}</p>}
      </CardContent>
    </Card>
  )
}

function AgentSettingsCard() {
  const q = useQuery({ queryKey: ['agent', 'settings'], queryFn: () => api<AgentSettings>('/agent/settings') })
  const d = q.data
  return (
    <Card>
      <CardHeader>
        <CardTitle>AI agent</CardTitle>
        <CardDescription>Set through environment variables (LLM_PROVIDER, LLM_MODEL, LLM_API_KEY…) so keys never pass through the browser.</CardDescription>
      </CardHeader>
      <CardContent>
        {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
        {q.isLoading && <Skeleton className="h-24" />}
        {d && (
          <dl className="grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2 xl:grid-cols-3">
            <Item label="Provider">{d.llm.provider === 'mock' ? 'Mock (rule-based)' : d.llm.provider}</Item>
            <Item label="Model"><span className="font-mono text-xs">{d.llm.model}</span></Item>
            <Item label="API key">{d.llm.provider === 'mock' ? 'Not needed' : d.llm.api_key_configured ? <Badge variant="success">Configured</Badge> : <Badge variant="destructive">Missing</Badge>}</Item>
            <Item label="Temperature">{d.llm.temperature}</Item>
            <Item label="Max output tokens">{d.llm.max_tokens}</Item>
            <Item label="Tool calls per run">{d.max_tool_calls_per_run}</Item>
            <Item label="Records per tool call">{d.max_records_per_tool_call}</Item>
            <Item label="Unpaid statuses"><span className="font-mono text-xs">{d.unpaid_invoice_statuses.join(', ')}</span></Item>
            <Item label="MCP endpoint"><code className="rounded-md border border-border bg-muted px-2 py-0.5 font-mono text-xs">{d.mcp_http_enabled ? `${d.mcp_http_path} on the API server` : 'Off'}</code></Item>
          </dl>
        )}
      </CardContent>
    </Card>
  )
}

function Item({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="space-y-1"><dt className="text-xs text-muted-foreground">{label}</dt><dd>{children}</dd></div>
}

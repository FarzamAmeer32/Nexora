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
import { api, type Organization } from '@/lib/api/client'
import { formatDateTime } from '@/lib/utils'

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="grid gap-1.5 sm:grid-cols-[180px_1fr] sm:items-center"><dt className="text-sm text-muted-foreground">{label}</dt><dd className="text-sm">{children}</dd></div>
}

export function SettingsPage() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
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
      <PageHeader title="Settings" description="Organization workspace, your profile and workspace preferences." />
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
                    <Field label="Workspace ID"><code className="font-mono text-xs">{org.data.workspace_code}</code></Field>
                    <Field label="Slug"><code className="font-mono text-xs">{org.data.slug}</code></Field>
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
        <Card>
          <CardHeader><CardTitle>Your profile</CardTitle></CardHeader>
          <CardContent>
            <dl className="space-y-3">
              <div><dt className="text-xs text-muted-foreground">Name</dt><dd className="text-sm font-medium">{user?.full_name}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Email</dt><dd className="text-sm">{user?.email}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Role</dt><dd className="mt-1"><Badge variant="secondary" className="capitalize">{user?.role}</Badge></dd></div>
              <div><dt className="text-xs text-muted-foreground">Last sign-in</dt><dd className="text-sm">{formatDateTime(user?.last_login_at)}</dd></div>
            </dl>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

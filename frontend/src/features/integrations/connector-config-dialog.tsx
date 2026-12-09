import { useState } from 'react'
import { Lock, Plus, Trash2 } from 'lucide-react'
import { Checkbox, Field } from '@/components/common/field'
import { CONNECTOR_LABEL } from '@/components/common/status'
import { Button } from '@/components/ui/button'
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { useApiMutation } from '@/lib/api/hooks'
import type { Connector } from '@/lib/api/client'

type Pagination = { type: 'none' | 'page' | 'next_link'; page_param: string; size_param: string; page_size: number; total_pages_path: string; total_path: string; next_path: string }
type Endpoint = { name: string; path: string; records_path: string; id_field: string; pagination: Pagination }

const emptyPagination: Pagination = { type: 'none', page_param: 'page', size_param: 'page_size', page_size: 50, total_pages_path: 'total_pages', total_path: '', next_path: 'next' }
const emptyEndpoint = (): Endpoint => ({ name: '', path: '', records_path: '', id_field: '', pagination: { ...emptyPagination } })

type Form = Record<string, string | number | boolean>

function initialForm(c: Connector): Form {
  const s = (c.settings ?? {}) as Record<string, unknown>
  const str = (k: string, d = '') => (s[k] == null ? d : String(s[k]))
  if (c.type === 'postgres') return { host: str('host'), port: str('port', '5432'), database: str('database'), schema: str('schema', 'public'), username: str('username'), sslmode: str('sslmode', 'prefer'), timeout_seconds: str('timeout_seconds', '10'), password: '' }
  if (c.type === 'mongodb') return { host: str('host'), port: str('port', '27017'), database: str('database'), username: str('username'), auth_source: str('auth_source'), tls: Boolean(s.tls), timeout_seconds: str('timeout_seconds', '10'), password: '' }
  return { base_url: str('base_url'), auth_type: str('auth_type', 'api_key'), api_key_header: str('api_key_header', 'X-API-Key'), health_path: str('health_path'), timeout_seconds: str('timeout_seconds', '10'), secret: '' }
}

function initialEndpoints(c: Connector): Endpoint[] {
  const eps = ((c.settings ?? {}) as { endpoints?: Partial<Endpoint>[] }).endpoints
  if (!eps?.length) return [emptyEndpoint()]
  return eps.map((e) => ({
    name: e.name ?? '', path: e.path ?? '', records_path: e.records_path ?? '', id_field: e.id_field ?? '',
    pagination: { ...emptyPagination, ...Object.fromEntries(Object.entries(e.pagination ?? {}).map(([k, v]) => [k, v ?? ''])) } as Pagination,
  }))
}

const orNull = (v: string) => (v.trim() === '' ? null : v.trim())

function buildBody(c: Connector, f: Form, eps: Endpoint[]) {
  const num = (k: string) => Number(f[k])
  const secret = (v: string | number | boolean) => (String(v) === '' ? null : String(v))
  if (c.type === 'postgres') {
    return { type: 'postgres', settings: { host: f.host, port: num('port'), database: f.database, schema: f.schema, username: f.username, sslmode: f.sslmode, timeout_seconds: num('timeout_seconds') }, secrets: { password: secret(f.password) } }
  }
  if (c.type === 'mongodb') {
    return { type: 'mongodb', settings: { host: f.host, port: num('port'), database: f.database, username: orNull(String(f.username)), auth_source: orNull(String(f.auth_source)), tls: f.tls, timeout_seconds: num('timeout_seconds') }, secrets: { password: secret(f.password) } }
  }
  const auth = String(f.auth_type)
  return {
    type: 'rest_api',
    settings: {
      base_url: f.base_url, auth_type: auth, api_key_header: f.api_key_header, health_path: orNull(String(f.health_path)), timeout_seconds: num('timeout_seconds'),
      endpoints: eps.map((e) => ({
        name: e.name.trim(), path: e.path.trim(), method: 'GET', records_path: orNull(e.records_path), id_field: orNull(e.id_field),
        pagination: { ...e.pagination, page_size: Number(e.pagination.page_size), total_pages_path: orNull(e.pagination.total_pages_path), total_path: orNull(e.pagination.total_path), next_path: orNull(e.pagination.next_path) },
      })),
    },
    secrets: auth === 'api_key' ? { api_key: secret(f.secret) } : auth === 'bearer' ? { token: secret(f.secret) } : {},
  }
}

export function ConnectorConfigDialog({ connector, open, onOpenChange }: { connector: Connector; open: boolean; onOpenChange: (v: boolean) => void }) {
  const [form, setForm] = useState<Form>(() => initialForm(connector))
  const [eps, setEps] = useState<Endpoint[]>(() => initialEndpoints(connector))
  const save = useApiMutation<void, Connector>(
    () => ({ path: `/connectors/${connector.id}/config`, method: 'PUT', body: buildBody(connector, form, eps) }),
    { success: () => 'Settings saved. Run Test connection to check them.', onSuccess: () => onOpenChange(false) },
  )
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const setEp = (i: number, patch: Partial<Endpoint>) => setEps((list) => list.map((e, j) => (i === j ? { ...e, ...patch } : e)))
  const setPg = (i: number, patch: Partial<Pagination>) => setEps((list) => list.map((e, j) => (i === j ? { ...e, pagination: { ...e.pagination, ...patch } } : e)))
  const secretsSet = connector.secrets_set ?? []
  const storedHint = (key: string) => (secretsSet.includes(key) ? 'A value is stored and encrypted. Leave blank to keep it.' : 'Stored encrypted. Never shown again after saving.')
  const id = (k: string) => `cfg-${connector.id}-${k}`

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent side="right">
        <form className="flex h-full flex-col" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
          <DialogHeader>
            <DialogTitle>{connector.name}</DialogTitle>
            <DialogDescription>{CONNECTOR_LABEL[connector.type]} connection settings. Nexora only ever reads from this source.</DialogDescription>
          </DialogHeader>
          <DialogBody>
            {connector.type !== 'rest_api' && (
              <>
                <div className="grid grid-cols-3 gap-3">
                  <Field label="Host" htmlFor={id('host')} className="col-span-2"><Input id={id('host')} required value={String(form.host)} onChange={set('host')} placeholder="db.internal.example" /></Field>
                  <Field label="Port" htmlFor={id('port')}><Input id={id('port')} type="number" required min={1} max={65535} value={String(form.port)} onChange={set('port')} /></Field>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Database" htmlFor={id('database')}><Input id={id('database')} required value={String(form.database)} onChange={set('database')} /></Field>
                  {connector.type === 'postgres'
                    ? <Field label="Schema" htmlFor={id('schema')}><Input id={id('schema')} required value={String(form.schema)} onChange={set('schema')} /></Field>
                    : <Field label="Auth database" htmlFor={id('auth_source')} hint="Defaults to the database."><Input id={id('auth_source')} value={String(form.auth_source)} onChange={set('auth_source')} /></Field>}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Username" htmlFor={id('username')}><Input id={id('username')} required={connector.type === 'postgres'} autoComplete="off" value={String(form.username)} onChange={set('username')} /></Field>
                  <Field label="Password" htmlFor={id('password')} hint={storedHint('password')}>
                    <Input id={id('password')} type="password" autoComplete="new-password" value={String(form.password)} onChange={set('password')} placeholder={secretsSet.includes('password') ? '••••••••' : ''} />
                  </Field>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  {connector.type === 'postgres'
                    ? (
                      <Field label="SSL mode" htmlFor={id('sslmode')}>
                        <Select id={id('sslmode')} value={String(form.sslmode)} onChange={set('sslmode')}>
                          {['disable', 'prefer', 'require', 'verify-ca', 'verify-full'].map((m) => <option key={m}>{m}</option>)}
                        </Select>
                      </Field>
                    )
                    : <div className="flex items-end pb-2"><Checkbox id={id('tls')} checked={Boolean(form.tls)} onChange={(v) => setForm((f) => ({ ...f, tls: v }))} label="Use TLS" /></div>}
                  <Field label="Timeout (seconds)" htmlFor={id('timeout')}><Input id={id('timeout')} type="number" min={1} max={60} value={String(form.timeout_seconds)} onChange={set('timeout_seconds')} /></Field>
                </div>
              </>
            )}

            {connector.type === 'rest_api' && (
              <>
                <Field label="Base URL" htmlFor={id('base_url')} hint="Endpoints below are paths on this host. Nexora never follows redirects or links to other hosts.">
                  <Input id={id('base_url')} required type="url" value={String(form.base_url)} onChange={set('base_url')} placeholder="https://billing.example.com" />
                </Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Authentication" htmlFor={id('auth_type')}>
                    <Select id={id('auth_type')} value={String(form.auth_type)} onChange={set('auth_type')}>
                      <option value="none">None</option><option value="api_key">API key header</option><option value="bearer">Bearer token</option>
                    </Select>
                  </Field>
                  {form.auth_type === 'api_key' && <Field label="Header name" htmlFor={id('hdr')}><Input id={id('hdr')} value={String(form.api_key_header)} onChange={set('api_key_header')} /></Field>}
                </div>
                {form.auth_type !== 'none' && (
                  <Field label={form.auth_type === 'api_key' ? 'API key' : 'Token'} htmlFor={id('secret')} hint={storedHint(form.auth_type === 'api_key' ? 'api_key' : 'token')}>
                    <Input id={id('secret')} type="password" autoComplete="new-password" value={String(form.secret)} onChange={set('secret')} placeholder={secretsSet.length ? '••••••••' : ''} />
                  </Field>
                )}
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Health path (optional)" htmlFor={id('health')}><Input id={id('health')} value={String(form.health_path)} onChange={set('health_path')} placeholder="/health" /></Field>
                  <Field label="Timeout (seconds)" htmlFor={id('timeout')}><Input id={id('timeout')} type="number" min={1} max={60} value={String(form.timeout_seconds)} onChange={set('timeout_seconds')} /></Field>
                </div>
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-sm font-semibold">Endpoints</h4>
                    <Button type="button" variant="outline" size="sm" onClick={() => setEps((l) => [...l, emptyEndpoint()])} disabled={eps.length >= 20}><Plus />Add endpoint</Button>
                  </div>
                  {eps.map((e, i) => (
                    <div key={i} className="space-y-3 rounded-xl border border-border/80 bg-muted/40 p-4">
                      <div className="flex items-center justify-between">
                        <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-2 py-0.5 font-mono text-[10px] text-muted-foreground"><Lock className="h-2.5 w-2.5" />GET only</span>
                        {eps.length > 1 && <Button type="button" variant="ghost" size="sm" onClick={() => setEps((l) => l.filter((_, j) => j !== i))}><Trash2 />Remove</Button>}
                      </div>
                      <div className="grid grid-cols-2 gap-3">
                        <Field label="Dataset name" htmlFor={id(`ep${i}n`)}><Input id={id(`ep${i}n`)} required pattern="[A-Za-z0-9_\-]+" value={e.name} onChange={(ev) => setEp(i, { name: ev.target.value })} placeholder="invoices" /></Field>
                        <Field label="Path" htmlFor={id(`ep${i}p`)}><Input id={id(`ep${i}p`)} required value={e.path} onChange={(ev) => setEp(i, { path: ev.target.value })} placeholder="/api/invoices" /></Field>
                        <Field label="Records path" htmlFor={id(`ep${i}r`)} hint="Where the list sits in the JSON, e.g. data. Blank if the body is a list."><Input id={id(`ep${i}r`)} value={e.records_path} onChange={(ev) => setEp(i, { records_path: ev.target.value })} /></Field>
                        <Field label="ID field" htmlFor={id(`ep${i}id`)} hint="Uniquely identifies a record."><Input id={id(`ep${i}id`)} value={e.id_field} onChange={(ev) => setEp(i, { id_field: ev.target.value })} /></Field>
                      </div>
                      <div className="grid grid-cols-3 gap-3">
                        <Field label="Pagination" htmlFor={id(`ep${i}pg`)}>
                          <Select id={id(`ep${i}pg`)} value={e.pagination.type} onChange={(ev) => setPg(i, { type: ev.target.value as Pagination['type'] })}>
                            <option value="none">None</option><option value="page">Page number</option><option value="next_link">Next link</option>
                          </Select>
                        </Field>
                        {e.pagination.type === 'page' && (
                          <>
                            <Field label="Page size" htmlFor={id(`ep${i}ps`)}><Input id={id(`ep${i}ps`)} type="number" min={1} max={1000} value={e.pagination.page_size} onChange={(ev) => setPg(i, { page_size: Number(ev.target.value) })} /></Field>
                            <Field label="Total pages path" htmlFor={id(`ep${i}tp`)}><Input id={id(`ep${i}tp`)} value={e.pagination.total_pages_path} onChange={(ev) => setPg(i, { total_pages_path: ev.target.value })} /></Field>
                            <Field label="Page parameter" htmlFor={id(`ep${i}pp`)}><Input id={id(`ep${i}pp`)} value={e.pagination.page_param} onChange={(ev) => setPg(i, { page_param: ev.target.value })} /></Field>
                            <Field label="Size parameter" htmlFor={id(`ep${i}sp`)}><Input id={id(`ep${i}sp`)} value={e.pagination.size_param} onChange={(ev) => setPg(i, { size_param: ev.target.value })} /></Field>
                            <Field label="Total count path" htmlFor={id(`ep${i}tc`)}><Input id={id(`ep${i}tc`)} value={e.pagination.total_path} onChange={(ev) => setPg(i, { total_path: ev.target.value })} /></Field>
                          </>
                        )}
                        {e.pagination.type === 'next_link' && (
                          <Field label="Next link path" htmlFor={id(`ep${i}nx`)} className="col-span-2"><Input id={id(`ep${i}nx`)} value={e.pagination.next_path} onChange={(ev) => setPg(i, { next_path: ev.target.value })} placeholder="links.next" /></Field>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}
          </DialogBody>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" variant="brand" disabled={save.isPending}>{save.isPending ? 'Saving…' : 'Save settings'}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, CircleSlash, Clock, Database, ShieldCheck, Sparkles, Wrench, XCircle } from 'lucide-react'
import { Fragment, useState } from 'react'
import { ConnectorIcon } from '@/components/common/status'
import { Badge } from '@/components/ui/badge'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import type { AgentRun } from '@/lib/api/client'
import { cn } from '@/lib/utils'
import type { OverviewResult, Rec, RunData, RunStep, ScreenResult, ScreenRow, SourceRef, ToolCall } from './result-types'

const STATUS: Record<string, { label: string; variant: 'success' | 'warning' | 'destructive' | 'muted'; icon: typeof CheckCircle2 }> = {
  succeeded: { label: 'Answered', variant: 'success', icon: CheckCircle2 },
  partial: { label: 'Answered with notes', variant: 'warning', icon: AlertTriangle },
  failed: { label: 'Could not answer', variant: 'destructive', icon: XCircle },
  running: { label: 'Running', variant: 'muted', icon: Clock },
}

export function RunStatusBadge({ status }: { status: string }) {
  const s = STATUS[status] ?? STATUS.running
  return <Badge variant={s.variant}><s.icon className="h-3 w-3" />{s.label}</Badge>
}

export function SourceChip({ source, showKey = true }: { source: SourceRef; showKey?: boolean }) {
  return (
    <span className="inline-flex max-w-full items-center gap-1.5 rounded-md border border-border/80 bg-white/80 px-1.5 py-0.5 text-[11px] text-muted-foreground">
      {source.connector_type && <ConnectorIcon type={source.connector_type as never} className="h-3 w-3 shrink-0" />}
      <span className="truncate">{source.connector_name}{source.dataset ? ` · ${source.dataset}` : ''}</span>
      {showKey && source.source_key && <span className="font-mono text-foreground/70">{source.source_key}</span>}
    </span>
  )
}

const money = (v: unknown) => (typeof v === 'number' ? `Rs. ${v.toLocaleString('en-PK')}` : String(v ?? '—'))
const day = (v: unknown) => (typeof v === 'string' ? v.slice(0, 10) : '—')

function RecordTable({ title, rows, cols }: { title: string; rows: Rec[]; cols: { key: string; label: string; fmt?: (v: unknown) => string; mono?: boolean }[] }) {
  if (!rows.length) return <p className="text-xs text-muted-foreground">No {title.toLowerCase()}.</p>
  return (
    <div className="space-y-1.5">
      <p className="eyebrow text-muted-foreground">{title}</p>
      <div className="overflow-x-auto rounded-lg border border-border/70 bg-white">
        <Table>
          <TableHeader><TableRow>{cols.map((c) => <TableHead key={c.key}>{c.label}</TableHead>)}<TableHead>Source</TableHead></TableRow></TableHeader>
          <TableBody>
            {rows.map((r, i) => (
              <TableRow key={`${r.source.source_key}-${i}`}>
                {cols.map((c) => <TableCell key={c.key} className={cn('text-xs', c.mono && 'font-mono')}>{c.fmt ? c.fmt(r[c.key]) : String(r[c.key] ?? '—')}</TableCell>)}
                <TableCell><SourceChip source={r.source} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}

const ORDER_COLS = [
  { key: 'order_id', label: 'Order', mono: true }, { key: 'amount', label: 'Amount', fmt: money }, { key: 'ordered_at', label: 'Date', fmt: day },
]
const INVOICE_COLS = [
  { key: 'invoice_id', label: 'Invoice', mono: true }, { key: 'amount', label: 'Amount', fmt: money },
  { key: 'status', label: 'Status' }, { key: 'due_date', label: 'Due', fmt: day },
]

function Supporting({ row }: { row: ScreenRow }) {
  const c = row.supporting.customer
  return (
    <div className="space-y-4 bg-muted/30 p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="font-medium">{String(c.name ?? row.customer_id)}</span>
        {c.company ? <span className="text-muted-foreground">{String(c.company)}</span> : null}
        {c.city ? <span className="text-muted-foreground">· {String(c.city)}</span> : null}
        <SourceChip source={c.source} />
      </div>
      <div className="grid gap-4 2xl:grid-cols-2">
        <RecordTable title="Orders counted" rows={row.supporting.orders} cols={ORDER_COLS} />
        <RecordTable title="Unpaid invoices" rows={row.supporting.invoices} cols={INVOICE_COLS} />
      </div>
    </div>
  )
}

function ScreenTable({ data }: { data: ScreenResult }) {
  const [open, setOpen] = useState<string | null>(null)
  const s = data.summary
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 text-[11px]">
        <Badge variant="outline">{s.customers_evaluated} customers checked</Badge>
        {s.above_threshold !== null && <Badge variant="outline">{s.above_threshold} above {data.criteria.purchase_threshold_display}</Badge>}
        {s.with_unpaid_invoices !== null && <Badge variant="outline">{s.with_unpaid_invoices} with unpaid invoices</Badge>}
        <Badge variant="secondary">{s.matched} matched</Badge>
      </div>
      {data.rows.length === 0 ? (
        <p className="rounded-lg border border-dashed p-4 text-center text-sm text-muted-foreground">No customer meets all the conditions.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-border/80 bg-white shadow-soft">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-8" />
                <TableHead>Customer</TableHead>
                <TableHead className="text-right">Total purchases</TableHead>
                <TableHead className="text-right">Orders</TableHead>
                <TableHead className="text-right">Unpaid</TableHead>
                <TableHead className="text-right">Unpaid amount</TableHead>
                <TableHead>Invoices</TableHead>
                <TableHead>Sources</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows.map((r) => {
                const isOpen = open === r.customer_id
                return (
                  <Fragment key={r.customer_id}>
                    <TableRow className="cursor-pointer" onClick={() => setOpen(isOpen ? null : r.customer_id)} aria-expanded={isOpen}>
                      <TableCell>{isOpen ? <ChevronDown className="h-4 w-4 text-muted-foreground" /> : <ChevronRight className="h-4 w-4 text-muted-foreground" />}</TableCell>
                      <TableCell>
                        <p className="font-medium">{r.customer_name ?? '—'}</p>
                        <p className="font-mono text-[11px] text-muted-foreground">{r.customer_id}{r.company ? ` · ${r.company}` : ''}</p>
                      </TableCell>
                      <TableCell className="tabular text-right font-medium">{r.total_purchases_display}</TableCell>
                      <TableCell className="tabular text-right">{r.order_count}</TableCell>
                      <TableCell className="tabular text-right">{r.unpaid_invoice_count}</TableCell>
                      <TableCell className="tabular text-right">{r.unpaid_amount_display}</TableCell>
                      <TableCell className="font-mono text-[11px]">{r.invoice_refs.join(', ') || '—'}</TableCell>
                      <TableCell><div className="flex flex-wrap gap-1">{r.source_systems.map((n) => <Badge key={n} variant="muted" className="px-2 text-[10px]">{n}</Badge>)}</div></TableCell>
                    </TableRow>
                    {isOpen && <TableRow className="hover:bg-transparent"><TableCell colSpan={8} className="p-0"><Supporting row={r} /></TableCell></TableRow>}
                  </Fragment>
                )
              })}
            </TableBody>
          </Table>
        </div>
      )}
      {data.rows.length > 0 && <p className="text-[11px] text-muted-foreground">Select a customer to inspect the source records behind the numbers.</p>}
      {data.needs_review.length > 0 && (
        <div className="rounded-xl border border-warning/30 bg-warning/5 p-3.5 text-xs">
          <p className="mb-1.5 flex items-center gap-1.5 font-medium text-warning"><AlertTriangle className="h-3.5 w-3.5" />Needs review ({data.needs_review.length})</p>
          <ul className="space-y-1 text-muted-foreground">
            {data.needs_review.map((n) => <li key={n.customer_id}><span className="font-medium text-foreground">{n.customer_name ?? n.customer_id}</span> <span className="font-mono">({n.customer_id})</span>: {n.reason}</li>)}
          </ul>
        </div>
      )}
    </div>
  )
}

function OverviewView({ data }: { data: OverviewResult }) {
  if (!data.customer) {
    if (!data.candidates.length) return null
    return (
      <div className="space-y-2">
        <p className="eyebrow text-muted-foreground">Matching customers</p>
        <div className="flex flex-wrap gap-2">{data.candidates.map((c) => <Badge key={c.customer_id} variant="outline">{c.customer_name} · <span className="font-mono">{c.customer_id}</span></Badge>)}</div>
      </div>
    )
  }
  const c = data.customer
  const t = data.totals
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border/80 bg-white p-3.5 shadow-soft">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{String(c.name ?? c.customer_id)} <span className="font-mono text-xs text-muted-foreground">{String(c.customer_id)}</span></p>
          <p className="text-xs text-muted-foreground">{[c.company, c.city, c.email].filter(Boolean).map(String).join(' · ')}</p>
        </div>
        {t?.total_purchases_display && <Badge variant="outline">{t.order_count} orders · {t.total_purchases_display}</Badge>}
        {t?.unpaid_amount_display && <Badge variant={t.unpaid_invoice_count ? 'warning' : 'success'}>{t.unpaid_invoice_count} unpaid · {t.unpaid_amount_display}</Badge>}
        <SourceChip source={c.source} />
      </div>
      <div className="grid gap-4 2xl:grid-cols-2">
        {t?.order_count !== null && <RecordTable title="Orders" rows={data.orders} cols={ORDER_COLS} />}
        {t?.invoice_count !== null && <RecordTable title="Invoices" rows={data.invoices} cols={INVOICE_COLS} />}
      </div>
    </div>
  )
}

const STEP_ICON: Record<RunStep['status'], typeof CheckCircle2> = { done: CheckCircle2, error: XCircle, blocked: CircleSlash, warning: AlertTriangle }
const STEP_TONE: Record<RunStep['status'], string> = { done: 'text-success', error: 'text-destructive', blocked: 'text-destructive', warning: 'text-warning' }

export function RunTrace({ run }: { run: AgentRun }) {
  const steps = run.steps as RunStep[]
  const calls = ((run.result as { tool_calls?: ToolCall[] }).tool_calls ?? [])
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <div className="space-y-2">
        <p className="eyebrow text-muted-foreground">How the agent answered</p>
        <ol className="space-y-2">
          {steps.map((s, i) => {
            const Icon = STEP_ICON[s.status] ?? CheckCircle2
            return (
              <li key={i} className="flex gap-2.5 text-xs">
                <Icon className={cn('mt-0.5 h-3.5 w-3.5 shrink-0', STEP_TONE[s.status])} />
                <div className="min-w-0">
                  <p className="font-medium">{s.tool ? <span className="font-mono">{s.tool}</span> : s.label}<span className="ml-1.5 font-normal text-muted-foreground">{s.duration_ms} ms</span></p>
                  {s.detail && <p className="text-muted-foreground">{s.detail}</p>}
                </div>
              </li>
            )
          })}
        </ol>
      </div>
      <div className="space-y-4">
        <div className="space-y-2">
          <p className="eyebrow text-muted-foreground">MCP tools called</p>
          {calls.length === 0 ? <p className="text-xs text-muted-foreground">No tools were needed.</p> : (
            <ul className="space-y-1.5">
              {calls.map((c, i) => (
                <li key={i} className="flex items-center justify-between gap-2 rounded-lg border border-border/70 bg-white px-2.5 py-1.5 text-xs">
                  <span className="flex min-w-0 items-center gap-1.5"><Wrench className="h-3 w-3 shrink-0 text-primary" /><span className="truncate font-mono">{c.tool}</span></span>
                  <span className={cn('shrink-0 tabular', c.ok ? 'text-muted-foreground' : 'text-destructive')}>{c.ok ? `${c.count} records · ${c.duration_ms} ms` : c.error?.code}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="space-y-2">
          <p className="eyebrow text-muted-foreground">Sources</p>
          {run.sources.length === 0 ? <p className="text-xs text-muted-foreground">No source was read.</p> : (
            <ul className="space-y-1.5">
              {run.sources.map((s, i) => (
                <li key={i} className="flex items-center justify-between gap-2 text-xs">
                  <span className="flex items-center gap-1.5"><ConnectorIcon type={s.connector_type as never} className="h-3.5 w-3.5" />{String(s.connector_name)} <span className="font-mono text-muted-foreground">{String(s.dataset)}</span></span>
                  <span className="tabular text-muted-foreground">schema v{String(s.schema_version)} · {String(s.records_used)} records</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <p className="flex items-center gap-1.5 text-[11px] text-muted-foreground"><Database className="h-3 w-3" />{run.llm_provider === 'mock' ? 'Rule-based planner (mock LLM)' : `${run.llm_provider} · ${run.llm_model}`} · {run.duration_ms ?? 0} ms · run <span className="font-mono">{run.id.slice(0, 8)}</span></p>
      </div>
    </div>
  )
}

export function RunView({ run, showQuestion = false }: { run: AgentRun; showQuestion?: boolean }) {
  const [trace, setTrace] = useState(false)
  const data = (run.result as { data?: RunData }).data ?? null
  return (
    <div className="space-y-4">
      {showQuestion && <p className="text-sm font-medium">{run.question}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <RunStatusBadge status={run.status} />
        {run.answer_source === 'llm' && <Badge variant="secondary"><Sparkles className="h-3 w-3" />Written by the model, checked against the data</Badge>}
        {run.answer_source === 'template' && run.status !== 'failed' && run.intent?.intent !== 'unsupported' && <Badge variant="muted"><ShieldCheck className="h-3 w-3" />Computed from source records</Badge>}
      </div>
      <p className="whitespace-pre-line text-sm leading-relaxed">{run.answer}</p>
      {data?.kind === 'customer_screen' && <ScreenTable data={data} />}
      {data?.kind === 'customer_overview' && <OverviewView data={data} />}
      {run.warnings.length > 0 && (
        <details className="rounded-xl border border-border/80 bg-white/70 p-3 text-xs">
          <summary className="cursor-pointer font-medium text-muted-foreground">Data notes ({run.warnings.length})</summary>
          <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">{run.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </details>
      )}
      <div>
        <button type="button" onClick={() => setTrace((v) => !v)} className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">
          {trace ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}Tools, sources and steps
        </button>
        {trace && <div className="mt-3 rounded-xl border border-border/80 bg-white/60 p-4"><RunTrace run={run} /></div>}
      </div>
    </div>
  )
}

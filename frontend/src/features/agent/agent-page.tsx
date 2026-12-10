import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Loader2, MessageSquarePlus, SendHorizontal, Sparkles, User, Wrench } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { PageHeader } from '@/components/common/page-header'
import { ErrorState } from '@/components/common/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { api, ApiError, type AgentSettings, type ChatResponse, type Conversation, type ConversationDetail, type McpTool } from '@/lib/api/client'
import { cn, timeAgo } from '@/lib/utils'
import { RunView } from './run-view'

const SUGGESTIONS = [
  'Show me customers who have purchased more than Rs. 100,000 and have unpaid invoices.',
  'Which clients have unpaid bills?',
  'Customers who bought at least Rs. 150,000',
  'Show the orders and invoices for C-1004',
]

const PROGRESS = ['Understanding the question', 'Checking approved mappings and permissions', 'Calling lookup_customers, lookup_orders and lookup_invoices', 'Correlating records and calculating totals', 'Checking the answer against the records']

function Thinking() {
  const [i, setI] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setI((v) => Math.min(v + 1, PROGRESS.length - 1)), 700)
    return () => clearInterval(t)
  }, [])
  return (
    <div className="flex items-center gap-2 text-sm text-muted-foreground" role="status" aria-live="polite">
      <Loader2 className="h-4 w-4 animate-spin text-primary" />{PROGRESS[i]}…
    </div>
  )
}

function AssistantBubble({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <div className="surface-obsidian mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ring-1 ring-white/10"><Bot className="h-4 w-4 text-[#C3CCF5]" /></div>
      <div className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-border/80 bg-white/90 p-4 shadow-soft">{children}</div>
    </div>
  )
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end gap-3">
      <div className="max-w-[80%] rounded-2xl rounded-tr-md bg-[linear-gradient(135deg,#6377cc,var(--color-primary)_55%,#3f50a0)] px-4 py-2.5 text-sm text-white shadow-glow">{text}</div>
      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-secondary"><User className="h-4 w-4 text-primary" /></div>
    </div>
  )
}

function ConversationList({ items, active, onSelect, onNew, loading }: { items: Conversation[]; active: string | null; onSelect: (id: string) => void; onNew: () => void; loading: boolean }) {
  return (
    <aside className="space-y-3" aria-label="Conversations">
      <Button variant="outline" className="w-full justify-start" onClick={onNew}><MessageSquarePlus />New conversation</Button>
      <p className="eyebrow px-1 text-muted-foreground">History</p>
      {loading && <Skeleton className="h-14 rounded-xl" />}
      {!loading && items.length === 0 && <p className="px-1 text-xs text-muted-foreground">Your conversations appear here.</p>}
      <nav className="space-y-1.5">
        {items.map((c) => (
          <button key={c.id} type="button" onClick={() => onSelect(c.id)}
            className={cn('w-full rounded-xl border px-3 py-2.5 text-left transition-all', active === c.id ? 'border-primary/40 bg-white shadow-soft ring-2 ring-primary/15' : 'border-transparent hover:border-border hover:bg-white/70')}>
            <p className="line-clamp-2 text-[13px] font-medium leading-snug">{c.title}</p>
            <p className="mt-1 text-[11px] text-muted-foreground">{c.run_count} question{c.run_count === 1 ? '' : 's'} · {timeAgo(c.updated_at)}</p>
          </button>
        ))}
      </nav>
    </aside>
  )
}

function ToolsPanel({ settings, tools }: { settings?: AgentSettings; tools?: McpTool[] }) {
  return (
    <Card>
      <CardContent className="space-y-3 p-4 text-xs">
        <p className="eyebrow text-muted-foreground">Agent setup</p>
        {settings && (
          <p className="flex items-center gap-1.5"><Sparkles className="h-3.5 w-3.5 text-primary" />
            {settings.llm.provider === 'mock' ? 'Mock model (rule-based, no API key)' : `${settings.llm.provider} · ${settings.llm.model}`}
            {!settings.llm.ready && <Badge variant="destructive" className="ml-1">Key missing</Badge>}
          </p>
        )}
        <ul className="space-y-1.5">
          {tools?.map((t) => (
            <li key={t.name} className="flex items-start gap-1.5">
              <Wrench className="mt-0.5 h-3 w-3 shrink-0 text-muted-foreground" />
              <span><span className="font-mono">{t.name}</span> <span className="text-muted-foreground">· {t.source_hint}{t.permitted ? '' : ' · not permitted'}</span></span>
            </li>
          ))}
        </ul>
        <p className="text-muted-foreground">Read-only tools. Only approved mappings are used, and every total is calculated from the retrieved records.</p>
      </CardContent>
    </Card>
  )
}

export function AgentPage() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const active = params.get('c')
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState<string | null>(null)
  const endRef = useRef<HTMLDivElement>(null)

  const conversations = useQuery({ queryKey: ['agent', 'conversations'], queryFn: () => api<Conversation[]>('/agent/conversations') })
  const detail = useQuery({ queryKey: ['agent', 'conversation', active], queryFn: () => api<ConversationDetail>(`/agent/conversations/${active}`), enabled: !!active })
  const settings = useQuery({ queryKey: ['agent', 'settings'], queryFn: () => api<AgentSettings>('/agent/settings') })
  const tools = useQuery({ queryKey: ['agent', 'tools'], queryFn: () => api<McpTool[]>('/mcp/tools') })

  const send = useMutation<ChatResponse, ApiError, string>({
    mutationFn: (question) => api<ChatResponse>('/agent/chat', { method: 'POST', body: JSON.stringify({ question, conversation_id: active ?? undefined }) }),
    onMutate: (q) => { setPending(q); setDraft('') },
    onSuccess: (r) => {
      qc.setQueryData<ConversationDetail>(['agent', 'conversation', r.conversation.id], (old) => ({ ...r.conversation, runs: [...(old?.runs ?? []), r.run] }))
      setParams({ c: r.conversation.id })
      qc.invalidateQueries({ queryKey: ['agent', 'conversations'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['workflows'] })
    },
    onError: (e, q) => { toast.error(e.message); setDraft(q) },
    onSettled: () => setPending(null),
  })

  const runs = active ? detail.data?.runs ?? [] : []
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [runs.length, pending])

  const submit = (q?: string) => {
    const text = (q ?? draft).trim()
    if (text && !send.isPending) send.mutate(text)
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Intelligence" title="AI Agent" description="Ask about customers, orders and invoices in plain language. Answers come from your connected sources through read-only MCP tools, with the records behind every number." />
      <div className="grid gap-6 lg:grid-cols-[220px_minmax(0,1fr)] 2xl:grid-cols-[230px_minmax(0,1fr)_260px]">
        <ConversationList items={conversations.data ?? []} active={active} loading={conversations.isLoading}
          onSelect={(id) => setParams({ c: id })} onNew={() => { setParams({}); setDraft('') }} />

        <section className="flex min-h-[560px] flex-col rounded-2xl border border-border/80 bg-white/50 shadow-soft" aria-label="Chat">
          <div className="flex-1 space-y-6 overflow-y-auto p-5">
            {detail.isError && <ErrorState message={(detail.error as Error).message} onRetry={() => detail.refetch()} />}
            {active && detail.isLoading && <Skeleton className="h-40 rounded-xl" />}
            {!active && !pending && (
              <div className="mx-auto max-w-xl space-y-5 py-10 text-center">
                <div className="surface-obsidian mx-auto flex h-12 w-12 items-center justify-center rounded-2xl shadow-lift ring-1 ring-white/10"><Bot className="h-5 w-5 text-[#C3CCF5]" /></div>
                <div>
                  <h2 className="text-lg font-semibold tracking-tight">What would you like to know?</h2>
                  <p className="mt-1 text-sm text-muted-foreground">The agent needs connected sources and approved mappings. Set those up in <Link to="/integrations" className="text-primary hover:underline">Integrations</Link> and <Link to="/ontology" className="text-primary hover:underline">Ontology Studio</Link>.</p>
                </div>
                <div className="grid gap-2 text-left sm:grid-cols-2">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} type="button" onClick={() => submit(s)} disabled={send.isPending}
                      className="rounded-xl border border-border/80 bg-white p-3 text-[13px] leading-snug shadow-soft transition-all hover:border-primary/30 hover:shadow-lift">{s}</button>
                  ))}
                </div>
              </div>
            )}
            {runs.map((r) => (
              <div key={r.id} className="space-y-4">
                <UserBubble text={r.question} />
                <AssistantBubble><RunView run={r} /></AssistantBubble>
              </div>
            ))}
            {pending && (
              <div className="space-y-4">
                <UserBubble text={pending} />
                <AssistantBubble><Thinking /></AssistantBubble>
              </div>
            )}
            <div ref={endRef} />
          </div>
          <form className="border-t border-border/70 p-3" onSubmit={(e) => { e.preventDefault(); submit() }}>
            <div className="flex items-end gap-2">
              <Textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={2} maxLength={1000}
                placeholder="Ask a question, for example: which customers bought more than Rs. 100,000 and still owe money?"
                aria-label="Question" className="min-h-[52px] resize-none bg-white"
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() } }} />
              <Button type="submit" variant="brand" size="icon" className="h-11 w-11" disabled={!draft.trim() || send.isPending} aria-label="Send">
                {send.isPending ? <Loader2 className="animate-spin" /> : <SendHorizontal />}
              </Button>
            </div>
            <p className="mt-1.5 px-1 text-[11px] text-muted-foreground">Enter to send, Shift+Enter for a new line. Every question and tool call is recorded in the audit log.</p>
          </form>
        </section>

        <div className="hidden 2xl:block"><ToolsPanel settings={settings.data} tools={tools.data} /></div>
      </div>
    </div>
  )
}

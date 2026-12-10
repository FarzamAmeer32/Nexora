import { ArrowRight, Eye, EyeOff, Loader2, Lock, Mail, Network, PlugZap, ShieldCheck, Sparkles } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '@/app/auth'
import { Logo } from '@/components/brand/logo'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ApiError } from '@/lib/api/client'

const FEATURES = [
  { icon: PlugZap, title: 'Connect read-only', text: 'PostgreSQL, MongoDB and REST sources behind validated operations.' },
  { icon: Network, title: 'Map to one ontology', text: 'Customers, orders and invoices share an approved vocabulary.' },
  { icon: Sparkles, title: 'Ask with sources', text: 'Grounded answers that cite the records behind every number.' },
]

export function LoginPage() {
  const { user, login, sessionExpired } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const from = (location.state as { from?: string } | null)?.from ?? '/'

  if (user) return <Navigate to={from} replace />

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(email, password)
      navigate(from, { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sign-in failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <aside className="surface-obsidian relative m-3 hidden overflow-hidden rounded-3xl p-12 shadow-lift lg:flex lg:flex-col lg:justify-between">
        <div className="bg-dot-grid-light pointer-events-none absolute inset-0 [mask-image:radial-gradient(70%_60%_at_70%_30%,#000,transparent)]" aria-hidden />
        <div className="pointer-events-none absolute -right-24 -top-24 h-80 w-80 rounded-full bg-primary/40 blur-3xl" aria-hidden />
        <div className="pointer-events-none absolute -bottom-32 -left-16 h-80 w-80 rounded-full bg-brand-violet/25 blur-3xl" aria-hidden />
        <div className="relative"><Logo tone="light" /></div>
        <div className="relative max-w-lg space-y-8">
          <div className="space-y-4">
            <Badge variant="obsidian" className="font-mono text-[11px]">Enterprise AI Context Layer</Badge>
            <h2 className="text-[40px] font-semibold leading-[1.1] tracking-[-0.025em] text-white">
              One governed context layer for{' '}
              <span className="bg-[linear-gradient(120deg,#A9B6F2,#C3BBFF_60%,#8FD3EA)] bg-clip-text text-transparent">every business system.</span>
            </h2>
            <p className="text-[15px] leading-relaxed text-obsidian-muted">Connect your databases and APIs, map them to a shared business vocabulary, and let AI answer questions with sources you can check.</p>
          </div>
          <ul className="grid gap-3">
            {FEATURES.map((f) => (
              <li key={f.title} className="flex items-start gap-3 rounded-xl border border-white/10 bg-white/[0.04] p-3.5 backdrop-blur-sm">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/10 ring-1 ring-white/15"><f.icon className="h-4 w-4 text-[#A9B6F2]" /></div>
                <div>
                  <p className="text-sm font-medium text-white">{f.title}</p>
                  <p className="text-[13px] text-obsidian-muted">{f.text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <p className="relative font-mono text-[11px] text-obsidian-muted/80">Enterprise AI Context &amp; Integration Layer · v0.3</p>
      </aside>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-[420px] animate-fade-up">
          <div className="mb-8 lg:hidden"><Logo /></div>
          <form onSubmit={onSubmit} className="border-gradient surface-glass space-y-6 rounded-2xl p-8 shadow-lift" noValidate>
            <div className="space-y-1.5">
              <h1 className="text-gradient text-2xl font-semibold tracking-tight">Sign in to Nexora</h1>
              <p className="text-sm text-muted-foreground">Use your Nexora workspace account.</p>
            </div>
            {sessionExpired && <p className="rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-sm text-warning">Your session expired. Please sign in again.</p>}
            {error && <p role="alert" className="rounded-lg border border-destructive/25 bg-destructive/5 px-3 py-2 text-sm text-destructive">{error}</p>}
            <div className="space-y-2">
              <Label htmlFor="email">Work email</Label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input id="email" type="email" autoComplete="username" placeholder="name@company.com" className="pl-9" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
            </div>
            <div className="space-y-2">
              <Label htmlFor="password">Password</Label>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input id="password" type={showPassword ? 'text' : 'password'} autoComplete="current-password" className="px-9" value={password} onChange={(e) => setPassword(e.target.value)} required />
                <button type="button" onClick={() => setShowPassword((v) => !v)} aria-label={showPassword ? 'Hide password' : 'Show password'} className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-0.5 text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>
            <Button type="submit" size="lg" className="w-full" disabled={busy || !email || !password}>
              {busy ? <Loader2 className="animate-spin" /> : null}Sign in to workspace{!busy && <ArrowRight />}
            </Button>
            <div className="flex items-center gap-2 border-t border-border/70 pt-5 text-xs text-muted-foreground">
              <ShieldCheck className="h-3.5 w-3.5 text-success" />
              Development accounts are created by the seed script. See the README.
            </div>
          </form>
        </div>
      </div>
    </div>
  )
}

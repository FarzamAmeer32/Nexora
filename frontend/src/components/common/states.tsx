import type { LucideIcon } from 'lucide-react'
import { AlertTriangle, RotateCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export function EmptyState({ icon: Icon, title, description, action, className }: {
  icon: LucideIcon; title: string; description: string; action?: ReactNode; className?: string
}) {
  return (
    <div className={cn('relative flex flex-col items-center justify-center overflow-hidden rounded-xl border border-dashed border-primary/20 bg-white/50 px-6 py-14 text-center', className)}>
      <div className="bg-dot-grid pointer-events-none absolute inset-0 [mask-image:radial-gradient(closest-side,#000,transparent)]" aria-hidden />
      <div className="relative mb-5">
        <div className="absolute inset-0 -m-3 rounded-full bg-primary/15 blur-xl" aria-hidden />
        <div className="surface-obsidian relative flex h-12 w-12 items-center justify-center rounded-2xl shadow-lift ring-1 ring-white/10">
          <Icon className="h-5 w-5 text-[#C3CCF5]" />
        </div>
      </div>
      <h3 className="relative text-[15px] font-semibold tracking-tight">{title}</h3>
      <p className="relative mt-1.5 max-w-md text-sm leading-relaxed text-muted-foreground">{description}</p>
      {action && <div className="relative mt-6">{action}</div>}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-xl border border-destructive/25 bg-[linear-gradient(135deg,rgba(180,35,24,0.08),rgba(180,35,24,0.02))] p-4 text-sm shadow-soft">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-destructive/10"><AlertTriangle className="h-4 w-4 text-destructive" /></div>
      <div className="flex-1">
        <p className="font-medium text-destructive">Could not load this section</p>
        <p className="mt-0.5 text-muted-foreground">{message}</p>
      </div>
      {onRetry && <Button variant="outline" size="sm" onClick={onRetry}><RotateCw />Retry</Button>}
    </div>
  )
}

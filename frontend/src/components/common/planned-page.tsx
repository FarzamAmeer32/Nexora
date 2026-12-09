import type { LucideIcon } from 'lucide-react'
import { Check, Sparkles } from 'lucide-react'
import { NAV } from '@/app/nav'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState } from '@/components/common/states'
import { MilestoneBadge } from '@/components/common/status'

export function PlannedPage({ title, description, icon, version, emptyTitle, emptyText, capabilities }: {
  title: string; description: string; icon: LucideIcon; version: string; emptyTitle: string; emptyText: string; capabilities: string[]
}) {
  return (
    <div className="space-y-8">
      <PageHeader eyebrow={NAV.find((g) => g.items.some((i) => i.label === title))?.label} title={title} description={description} actions={<MilestoneBadge version={version} />} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2"><EmptyState icon={icon} title={emptyTitle} description={emptyText} className="h-full min-h-72" /></div>
        <section className="surface-obsidian relative overflow-hidden rounded-xl p-6 shadow-lift">
          <div className="bg-dot-grid-light pointer-events-none absolute inset-0 [mask-image:linear-gradient(to_bottom,#000,transparent)]" aria-hidden />
          <div className="relative">
            <div className="flex items-center gap-2 text-obsidian-muted">
              <Sparkles className="h-4 w-4 text-[#A9B6F2]" />
              <span className="eyebrow">Roadmap</span>
            </div>
            <h3 className="mt-3 text-lg font-semibold tracking-tight text-white">What arrives in {version}</h3>
            <ul className="mt-5 space-y-3 text-sm">
              {capabilities.map((c) => (
                <li key={c} className="flex gap-3">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-white/10 ring-1 ring-white/15"><Check className="h-3 w-3 text-[#A9B6F2]" /></span>
                  <span className="text-white/80">{c}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>
      </div>
    </div>
  )
}

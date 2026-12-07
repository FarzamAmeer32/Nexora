import type { LucideIcon } from 'lucide-react'
import { Check } from 'lucide-react'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState } from '@/components/common/states'
import { MilestoneBadge } from '@/components/common/status'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

export function PlannedPage({ title, description, icon, version, emptyTitle, emptyText, capabilities }: {
  title: string; description: string; icon: LucideIcon; version: string; emptyTitle: string; emptyText: string; capabilities: string[]
}) {
  return (
    <div className="space-y-6">
      <PageHeader title={title} description={description} actions={<MilestoneBadge version={version} />} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2"><EmptyState icon={icon} title={emptyTitle} description={emptyText} className="h-full" /></div>
        <Card>
          <CardHeader><CardTitle>What arrives in {version}</CardTitle></CardHeader>
          <CardContent>
            <ul className="space-y-2.5 text-sm">
              {capabilities.map((c) => (
                <li key={c} className="flex gap-2.5"><Check className="mt-0.5 h-4 w-4 shrink-0 text-primary" /><span className="text-muted-foreground">{c}</span></li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

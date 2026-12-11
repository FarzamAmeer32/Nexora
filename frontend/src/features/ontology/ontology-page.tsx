import { useQuery } from '@tanstack/react-query'
import { GitPullRequestArrow, Network, Plus, Waypoints } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { api, type Mapping, type Ontology } from '@/lib/api/client'
import { useApiMutation, useCan } from '@/lib/api/hooks'
import { ConceptPanel, NewConceptForm } from './concept-panel'
import { MappingsTab } from './mappings-tab'
import { OntologyGraph, type Selection } from './ontology-graph'
import { RelationshipForm } from './relationship-form'

export function OntologyPage() {
  const isAdmin = useCan('ontology:manage')
  const canReview = useCan('mappings:review')
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'mappings' ? 'mappings' : 'graph'
  const q = useQuery({ queryKey: ['ontology'], queryFn: () => api<Ontology>('/ontology') })
  const mappings = useQuery({ queryKey: ['mappings'], queryFn: () => api<Mapping[]>('/mappings') })
  const pending = mappings.data?.filter((m) => m.status === 'suggested').length ?? 0
  const [selection, setSelection] = useState<Selection>(null)
  const [dialog, setDialog] = useState<null | { kind: 'concept' } | { kind: 'relationship'; source?: string; target?: string }>(null)
  const layout = useApiMutation<{ id: string; x: number; y: number }[]>((positions) => ({ path: '/ontology/layout', method: 'PUT', body: { positions } }))

  const concepts = q.data?.concepts ?? []
  const relationships = q.data?.relationships ?? []
  const concept = selection?.kind === 'concept' ? concepts.find((c) => c.id === selection.id) : undefined
  const relationship = selection?.kind === 'relationship' ? relationships.find((r) => r.id === selection.id) : undefined

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Data" title="Ontology Studio"
        description="The shared business vocabulary: concepts, aliases, relationships and the approved mappings from source fields."
        actions={isAdmin && tab === 'graph' && (
          <>
            <Button variant="outline" size="sm" onClick={() => setDialog({ kind: 'relationship' })} disabled={concepts.length < 2}><Waypoints />Add relationship</Button>
            <Button variant="brand" size="sm" onClick={() => setDialog({ kind: 'concept' })}><Plus />Add concept</Button>
          </>
        )} />

      <Tabs value={tab} onValueChange={(v) => setParams(v === 'mappings' ? { tab: 'mappings' } : {})}>
        <TabsList>
          <TabsTrigger value="graph"><Network />Graph</TabsTrigger>
          <TabsTrigger value="mappings"><GitPullRequestArrow />Mappings{pending > 0 && <Badge variant="warning" className="ml-1 px-1.5 py-0 text-[10px]">{pending}</Badge>}</TabsTrigger>
        </TabsList>

        <TabsContent value="graph" className="mt-5">
          {q.isError && <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />}
          {q.isLoading && <Skeleton className="h-[560px] rounded-2xl" />}
          {q.data && concepts.length === 0 && (
            <EmptyState icon={Network} title="No concepts yet" description="Add the first business concept, such as Customer, to start the ontology."
              action={isAdmin && <Button variant="brand" onClick={() => setDialog({ kind: 'concept' })}><Plus />Add concept</Button>} />
          )}
          {q.data && concepts.length > 0 && (
            <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
              <Card className="relative h-[620px] overflow-hidden bg-[linear-gradient(180deg,rgba(255,255,255,0.9),rgba(244,246,252,0.9))] p-0">
                <OntologyGraph concepts={concepts} relationships={relationships} selection={selection} onSelect={setSelection} editable={isAdmin}
                  onConnect={(source, target) => setDialog({ kind: 'relationship', source, target })}
                  onMoved={(positions) => layout.mutate(positions)} />
                <p className="pointer-events-none absolute bottom-3 right-4 text-[11px] text-muted-foreground">
                  {isAdmin ? 'Drag to arrange · drag from a dot to another concept to relate them · click to edit' : 'Click a concept or relationship to see its details'}
                </p>
              </Card>
              <Card className="max-h-[620px] overflow-y-auto p-5">
                {concept && <ConceptPanel key={concept.id + concept.updated_at} concept={concept} relationships={relationships} isAdmin={isAdmin} onDeleted={() => setSelection(null)} />}
                {relationship && (
                  <div className="space-y-4">
                    <div><p className="eyebrow text-primary">Relationship</p><h3 className="mt-1 text-lg font-semibold">{concepts.find((c) => c.id === relationship.source_concept_id)?.name} {relationship.name} {concepts.find((c) => c.id === relationship.target_concept_id)?.name}</h3></div>
                    <RelationshipForm key={relationship.id} concepts={concepts} relationship={relationship} isAdmin={isAdmin} onDone={() => setSelection(null)} />
                  </div>
                )}
                {!concept && !relationship && (
                  <div className="space-y-5">
                    <div><p className="eyebrow text-primary">Overview</p><h3 className="mt-1 text-lg font-semibold">{concepts.length} concepts, {relationships.length} relationships</h3>
                      <p className="mt-1 text-sm text-muted-foreground">Select a concept or relationship on the canvas to see and edit its details.</p></div>
                    <ul className="space-y-2">
                      {concepts.map((c) => (
                        <li key={c.id}>
                          <button type="button" onClick={() => setSelection({ kind: 'concept', id: c.id })} className="w-full rounded-xl border border-border/80 bg-white/70 p-3 text-left transition-colors hover:border-primary/30">
                            <p className="text-sm font-semibold">{c.name}</p>
                            <p className="mt-0.5 text-xs text-muted-foreground">{c.aliases.length ? `Also: ${c.aliases.join(', ')}` : 'No aliases'} · {c.properties.length} properties · {c.mapped_fields?.filter((f) => f.status === 'approved').length ?? 0} approved fields</p>
                          </button>
                        </li>
                      ))}
                    </ul>
                    {pending > 0 && <Button variant="outline" className="w-full" onClick={() => setParams({ tab: 'mappings' })}><GitPullRequestArrow />Review {pending} mapping suggestion(s)</Button>}
                  </div>
                )}
              </Card>
            </div>
          )}
        </TabsContent>

        <TabsContent value="mappings" className="mt-5"><MappingsTab concepts={concepts} isAdmin={canReview} /></TabsContent>
      </Tabs>

      <Dialog open={!!dialog} onOpenChange={(o) => !o && setDialog(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{dialog?.kind === 'concept' ? 'Add concept' : 'Add relationship'}</DialogTitle>
            <DialogDescription>{dialog?.kind === 'concept' ? 'A business entity that data from several sources can describe.' : 'How two concepts relate, and which properties join their records.'}</DialogDescription>
          </DialogHeader>
          <DialogBody>
            {dialog?.kind === 'concept' && <NewConceptForm onCreated={(c) => { setDialog(null); setSelection({ kind: 'concept', id: c.id }) }} />}
            {dialog?.kind === 'relationship' && (
              <RelationshipForm concepts={concepts} isAdmin initial={{ source_concept_id: dialog.source, target_concept_id: dialog.target }} onDone={() => setDialog(null)} />
            )}
          </DialogBody>
        </DialogContent>
      </Dialog>
    </div>
  )
}

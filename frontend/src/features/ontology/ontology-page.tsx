import { Network } from 'lucide-react'
import { PlannedPage } from '@/components/common/planned-page'

export const OntologyPage = () => (
  <PlannedPage
    title="Ontology Studio"
    description="The shared business vocabulary: concepts, aliases, relationships and approved field mappings."
    icon={Network}
    version="v0.2"
    emptyTitle="No ontology concepts yet"
    emptyText="Customer, Order and Invoice, with their relationships and aliases such as Client and Bill, will be editable here on a visual canvas."
    capabilities={[
      'Visual concept graph built with React Flow',
      'Aliases such as Client = Customer and Bill = Invoice',
      'Relationships: Customer has Orders, Customer has Invoices',
      'Suggested field mappings that need administrator approval',
    ]}
  />
)

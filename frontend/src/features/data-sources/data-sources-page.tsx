import { Database } from 'lucide-react'
import { PlannedPage } from '@/components/common/planned-page'

export const DataSourcesPage = () => (
  <PlannedPage
    title="Data Sources"
    description="Discovered tables, collections and endpoints, their schemas and validation results."
    icon={Database}
    version="v0.2"
    emptyTitle="No schemas discovered yet"
    emptyText="Once a connector is configured and tested, Nexora discovers its structure here and validates incoming records against a versioned schema."
    capabilities={[
      'Table, collection and endpoint discovery',
      'Versioned JSON Schemas in a central registry',
      'Validation runs with missing-field and type errors',
      'Record previews that keep the original source data',
    ]}
  />
)

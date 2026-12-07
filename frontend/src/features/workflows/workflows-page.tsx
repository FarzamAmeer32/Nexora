import { Workflow } from 'lucide-react'
import { PlannedPage } from '@/components/common/planned-page'

export const WorkflowsPage = () => (
  <PlannedPage
    title="Workflows"
    description="Reusable, parameterized AI workflows that run on approved connectors and mappings."
    icon={Workflow}
    version="v0.3"
    emptyTitle="No workflows yet"
    emptyText="The first workflow finds customers above a purchase threshold with unpaid invoices. Each run will be stored with its inputs, tools and results."
    capabilities={[
      'High-value customers with unpaid invoices',
      'Configurable purchase threshold in Rs.',
      'Stored execution history with sources',
    ]}
  />
)

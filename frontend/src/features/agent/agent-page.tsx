import { Bot } from 'lucide-react'
import { PlannedPage } from '@/components/common/planned-page'

export const AgentPage = () => (
  <PlannedPage
    title="AI Agent"
    description="Ask business questions in plain language and get answers grounded in your connected data."
    icon={Bot}
    version="v0.3"
    emptyTitle="The AI agent is not available yet"
    emptyText="The agent needs connected sources and approved mappings first. It will answer with a results table and the source records behind every number."
    capabilities={[
      'Conversational interface with run history',
      'Three read-only lookup tools exposed through MCP',
      'Deterministic totals and filters, never invented by the model',
      'Source references for every answer',
    ]}
  />
)

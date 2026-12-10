/** Shapes of AgentRun.result.data, produced by backend/app/agent/analysis.py. */
export type SourceRef = { connector_name: string | null; connector_type: string | null; dataset: string | null; source_key: string | null }
export type Rec = Record<string, unknown> & { source: SourceRef }

export type ScreenRow = {
  customer_id: string; customer_name: string | null; company: string | null
  total_purchases: number; total_purchases_display: string; order_count: number
  unpaid_invoice_count: number; unpaid_amount: number; unpaid_amount_display: string
  invoice_refs: string[]; source_systems: string[]
  supporting: { customer: Rec; orders: Rec[]; invoices: Rec[] }
}

export type ExcludedRecord = { source_key: string; connector_name: string; dataset: string; refs: Record<string, string>; reasons: string[]; label: string }

export type ScreenResult = {
  kind: 'customer_screen'
  criteria: { purchase_threshold: number | null; purchase_threshold_display: string | null; comparison: string; currency: string; require_unpaid: boolean; unpaid_statuses: string[]; description: string }
  rows: ScreenRow[]
  summary: { customers_evaluated: number; above_threshold: number | null; with_unpaid_invoices: number | null; matched: number; orders_considered: number; invoices_considered: number }
  needs_review: { customer_id: string; customer_name: string | null; reason: string }[]
  excluded_records: ExcludedRecord[]
}

export type OverviewResult = {
  kind: 'customer_overview'
  customer: Rec | null
  candidates: { customer_id: string; customer_name: string | null; company: string | null; source: SourceRef }[]
  orders: Rec[]
  invoices: Rec[]
  totals: { order_count: number | null; total_purchases: number | null; total_purchases_display: string | null; invoice_count: number | null; unpaid_invoice_count: number | null; unpaid_amount_display: string | null } | null
  excluded_records: ExcludedRecord[]
}

export type RunData = ScreenResult | OverviewResult | null

export type ToolCall = { tool: string; arguments: Record<string, unknown>; ok: boolean; count: number; duration_ms: number; error?: { code: string; message: string } | null; sources: { connector_name: string; dataset: string; fetched: number; used: number; excluded: number }[] }

export type RunStep = { node: string; label: string; status: 'done' | 'error' | 'blocked' | 'warning'; detail: string | null; duration_ms: number; tool?: string }

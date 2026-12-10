import type { components } from './schema'

export type Schemas = components['schemas']
export type User = Schemas['UserOut']
export type Organization = Schemas['OrganizationOut']
export type Connector = Schemas['ConnectorOut']
export type DashboardSummary = Schemas['DashboardSummary']
export type Metric = Schemas['Metric']
export type AuditPage = Schemas['AuditPage']
export type AuditEvent = Schemas['AuditEventOut']
export type ConnectorStats = Schemas['ConnectorStats']
export type TestResult = Schemas['TestOut']
export type DiscoverResult = Schemas['DiscoverOut']
export type SyncResult = Schemas['SyncOut']
export type Preview = Schemas['PreviewOut']
export type SchemaSummary = Schemas['SchemaSummary']
export type SchemaDetail = Schemas['SchemaDetail']
export type SchemaField = Schemas['SchemaFieldOut']
export type RecordPage = Schemas['RecordPage']
export type SourceRecord = Schemas['RecordOut']
export type Ontology = Schemas['OntologyOut']
export type Concept = Schemas['ConceptOut']
export type ConceptProperty = Schemas['ConceptProperty']
export type Relationship = Schemas['RelationshipOut']
export type Mapping = Schemas['MappingOut']
export type EntityPage = Schemas['EntityPage']
export type DataOverview = Schemas['DataOverview']
export type AgentRun = Schemas['RunOut']
export type RunSummary = Schemas['RunSummary']
export type ToolInvocation = Schemas['ToolInvocationOut']
export type Conversation = Schemas['ConversationOut']
export type ConversationDetail = Schemas['ConversationDetail']
export type ChatResponse = Schemas['ChatResponse']
export type AgentSettings = Schemas['AgentSettingsOut']
export type McpTool = Schemas['ToolOut']
export type Workflow = Schemas['WorkflowOut']
export type AgentRunItem = Schemas['AgentRunItem']

const TOKEN_KEY = 'nexora.token'

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  status: number
  code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

type Listener = () => void
const unauthorizedListeners = new Set<Listener>()
export const onUnauthorized = (fn: Listener) => {
  unauthorizedListeners.add(fn)
  return () => { unauthorizedListeners.delete(fn) }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let res: Response
  try {
    res = await fetch(`/api/v1${path}`, { ...init, headers })
  } catch {
    throw new ApiError(0, 'network_error', 'Cannot reach the Nexora API. Check that the backend is running.')
  }

  if (res.status === 204) return undefined as T
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    const err = body?.error
    const message = err?.message ?? (Array.isArray(body?.detail) ? 'Please check the highlighted fields.' : 'Request failed.')
    if (res.status === 401 && token) unauthorizedListeners.forEach((fn) => fn())
    throw new ApiError(res.status, err?.code ?? 'error', message)
  }
  return body as T
}

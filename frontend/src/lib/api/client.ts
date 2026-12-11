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
export type AuthSession = Schemas['SessionOut']
export type AuditFacets = Schemas['AuditFacets']
export type ToolGovernance = Schemas['ToolGovernanceOut']
export type PermissionRow = Schemas['PermissionRow']

// The access token lives in memory only (never localStorage), so a script injected into the
// page cannot read a long-lived credential. It lasts 15 minutes; the browser renews it with a
// refresh token held in an HttpOnly cookie that JavaScript cannot see.
let accessToken: string | null = null
localStorage.removeItem('nexora.token') // clean up the v0.x storage key

// A non-secret hint that a refresh cookie may exist, so a signed-out visitor's page load
// does not call /auth/refresh only to be told no.
const SESSION_HINT = 'nexora.session'

export const tokenStore = {
  get: () => accessToken,
  set: (t: string) => { accessToken = t; localStorage.setItem(SESSION_HINT, '1') },
  clear: () => { accessToken = null; localStorage.removeItem(SESSION_HINT) },
  mayResume: () => localStorage.getItem(SESSION_HINT) === '1',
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

let refreshing: Promise<boolean> | null = null

/** Swap the refresh cookie for a new access token. Concurrent callers share one request. */
export function refreshAccessToken(): Promise<boolean> {
  if (!tokenStore.mayResume()) return Promise.resolve(false)
  refreshing ??= fetch('/api/v1/auth/refresh', { method: 'POST', credentials: 'same-origin', headers: { Accept: 'application/json' } })
    .then(async (res) => {
      if (!res.ok) { tokenStore.clear(); return false }
      const body = await res.json()
      tokenStore.set(body.access_token)
      return true
    })
    .catch(() => false)
    .finally(() => { refreshing = null })
  return refreshing
}

const RENEWABLE = new Set(['token_expired', 'unauthorized'])

export async function apiRaw(path: string, init: RequestInit = {}, retried = false): Promise<Response> {
  const headers = new Headers(init.headers)
  headers.set('Accept', headers.get('Accept') ?? 'application/json')
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let res: Response
  try {
    res = await fetch(`/api/v1${path}`, { ...init, headers, credentials: 'same-origin' })
  } catch {
    throw new ApiError(0, 'network_error', 'Cannot reach the Nexora API. Check that the backend is running.')
  }
  if (res.status === 401 && token && !retried && !path.startsWith('/auth/login')) {
    const code = (await res.clone().json().catch(() => null))?.error?.code
    if (RENEWABLE.has(code) && (await refreshAccessToken())) return apiRaw(path, init, true)
  }
  return res
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const hadToken = tokenStore.get() !== null
  const res = await apiRaw(path, init)
  if (res.status === 204) return undefined as T
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    const err = body?.error
    const message = err?.message ?? (Array.isArray(body?.detail) ? 'Please check the highlighted fields.' : 'Request failed.')
    if (res.status === 401 && hadToken) unauthorizedListeners.forEach((fn) => fn())
    throw new ApiError(res.status, err?.code ?? 'error', message)
  }
  return body as T
}

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useAuth } from '@/app/auth'
import { api, ApiError } from './client'

export const useCan = (permission: string) => useAuth().can(permission)

/** Data that depends on connectors, schemas, records, ontology or mappings. */
const DATA_KEYS = [['connectors'], ['schemas'], ['schema'], ['records'], ['ontology'], ['mappings'], ['entities'], ['dashboard'], ['audit'], ['agent'], ['workflows']]

export function useInvalidateData() {
  const qc = useQueryClient()
  return () => DATA_KEYS.forEach((queryKey) => qc.invalidateQueries({ queryKey }))
}

/** A mutation that calls the API, refreshes dependent data and reports errors as a toast. */
export function useApiMutation<TBody = void, TResult = unknown>(
  request: (body: TBody) => { path: string; method?: string; body?: unknown },
  opts: { success?: (r: TResult) => string | null; onSuccess?: (r: TResult) => void } = {},
) {
  const invalidate = useInvalidateData()
  return useMutation<TResult, ApiError, TBody>({
    mutationFn: (body) => {
      const r = request(body)
      return api<TResult>(r.path, { method: r.method ?? 'POST', body: r.body === undefined ? undefined : JSON.stringify(r.body) })
    },
    onSuccess: (r) => {
      invalidate()
      const msg = opts.success?.(r)
      if (msg) toast.success(msg)
      opts.onSuccess?.(r)
    },
    onError: (e) => toast.error(e.message),
  })
}

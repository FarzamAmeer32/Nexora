import { Compass, Loader2, ShieldAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '@/app/auth'
import { EmptyState } from '@/components/common/states'
import { Button } from '@/components/ui/button'

export function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <div className="flex min-h-screen items-center justify-center"><Loader2 className="h-6 w-6 animate-spin text-primary" /></div>
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return children
}

export function RequirePermission({ permission, children }: { permission: string; children: ReactNode }) {
  const { can } = useAuth()
  if (!can(permission)) return <EmptyState icon={ShieldAlert} title="Administrators only" description="Your role does not have access to this page." />
  return children
}

export const NotFound = () => (
  <EmptyState icon={Compass} title="Page not found" description="The page you are looking for does not exist." action={<Button asChild variant="outline"><Link to="/">Back to dashboard</Link></Button>} />
)


import { cn } from '@/lib/utils'

export const Skeleton = ({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) => (
  <div className={cn('animate-shimmer rounded-lg bg-foreground/[0.06]', className)} {...p} />
)

import { RotateCcw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export interface ReviewBadgeProps {
  className?: string;
  label?: string;
}

/** Subtle non-interactive indicator that a node or lesson has decayed memory. */
export function ReviewBadge({ className, label = "Review" }: ReviewBadgeProps) {
  return (
    <Badge
      variant="warning"
      data-testid="review-badge"
      className={cn("pointer-events-none gap-1 px-1.5 py-0 text-2xs", className)}
    >
      <RotateCcw aria-hidden="true" className="size-2.5" />
      <span>{label}</span>
    </Badge>
  );
}

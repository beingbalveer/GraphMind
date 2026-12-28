"use client";

import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Lightbulb,
  StickyNote,
} from "lucide-react";
import { badgeVariants } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { AnnotationType, NodeAnnotation } from "@/lib/annotationApi";

export const ANNOTATION_TYPE_META: Record<
  AnnotationType,
  {
    label: string;
    Icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  }
> = {
  note: { label: "Personal note", Icon: StickyNote },
  insight: { label: "Personal insight", Icon: Lightbulb },
  confusion: { label: "Confusion flag", Icon: AlertTriangle },
  mastery: { label: "Mastery mark", Icon: CheckCircle2 },
};

export function AnnotationIndicator({
  annotations,
  className,
}: {
  annotations?: NodeAnnotation[];
  className?: string;
}) {
  if (!annotations || annotations.length === 0) return null;

  const counts = new Map<AnnotationType, number>();
  for (const annotation of annotations) {
    counts.set(annotation.type, (counts.get(annotation.type) ?? 0) + 1);
  }
  const summary = Array.from(counts.entries())
    .map(([type, count]) => {
      const label = ANNOTATION_TYPE_META[type].label.toLowerCase();
      return `${count} ${label}${count === 1 ? "" : "s"}`;
    })
    .join(", ");
  const count = annotations.length;
  const label = `${count} annotation${count === 1 ? "" : "s"}: ${summary}`;

  return (
    <span
      data-testid="annotation-indicator"
      role="status"
      aria-label={label}
      title={label}
      className={cn(
        badgeVariants({ variant: "secondary" }),
        "gap-1 whitespace-nowrap",
        className
      )}
    >
      {Array.from(counts.keys()).map((type) => {
        const Icon = ANNOTATION_TYPE_META[type].Icon;
        return (
          <Icon
            key={type}
            aria-hidden
            className="size-3 shrink-0 text-foreground-muted"
          />
        );
      })}
      <span aria-hidden>{count}</span>
    </span>
  );
}

export function collectAnnotationsForNodeIds(
  annotationsByNode: Record<string, NodeAnnotation[]> | undefined,
  nodeIds: string[]
): NodeAnnotation[] {
  if (!annotationsByNode) return [];
  const seen = new Set<string>();
  const collected: NodeAnnotation[] = [];
  for (const nodeId of nodeIds) {
    for (const annotation of annotationsByNode[nodeId] ?? []) {
      if (seen.has(annotation.id)) continue;
      seen.add(annotation.id);
      collected.push(annotation);
    }
  }
  return collected;
}

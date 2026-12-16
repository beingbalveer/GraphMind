"use client";
import { BookOpen, Lock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { PrerequisiteRef } from "@/lib/roadmapTypes";

export function formatPrerequisiteMessage(
  topicTitle: string,
  prerequisiteTitles: string[],
): string {
  if (prerequisiteTitles.length === 0) return "";
  const joined =
    prerequisiteTitles.length === 1
      ? prerequisiteTitles[0]
      : prerequisiteTitles.length === 2
        ? `${prerequisiteTitles[0]} and ${prerequisiteTitles[1]}`
        : `${prerequisiteTitles.slice(0, -1).join(", ")}, and ${prerequisiteTitles[prerequisiteTitles.length - 1]}`;
  return `To fully understand ${topicTitle}, explore ${joined} first.`;
}

export function PrerequisiteGuidance({
  message,
  prerequisites,
  onOpen,
  className,
}: {
  message: string;
  prerequisites: PrerequisiteRef[];
  onOpen: (topicId: string) => void;
  className?: string;
}) {
  if (!message && prerequisites.length === 0) return null;
  return (
    <section
      role="note"
      aria-label="Prerequisite guidance"
      className={cn(
        "space-y-2 rounded-xl border border-border-subtle bg-background-secondary p-3 text-foreground",
        className,
      )}
    >
      <div className="flex items-start gap-2">
        <Lock
          aria-hidden="true"
          className="mt-0.5 size-4 shrink-0 text-foreground-muted"
        />
        <div className="min-w-0 flex-1 space-y-2">
          {message && <p className="text-sm text-foreground">{message}</p>}
          {prerequisites.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {prerequisites.map((prerequisite) => (
                <Button
                  key={prerequisite.topicId}
                  variant="outline"
                  size="sm"
                  aria-label={`Explore prerequisite ${prerequisite.title}`}
                  onClick={() => onOpen(prerequisite.topicId)}
                >
                  <BookOpen aria-hidden="true" className="size-3" />
                  Explore {prerequisite.title}
                </Button>
              ))}
            </div>
          )}
          <p className="text-xs text-foreground-muted">
            This is guidance only — you can still continue and ask.
          </p>
        </div>
      </div>
    </section>
  );
}

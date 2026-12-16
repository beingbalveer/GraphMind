"use client";

import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import { Surface } from "@/components/ui/surface";
import { JobActivity } from "./JobActivity";
import { JobStatus } from "./JobStatus";
import type { JobEventData, JobSnapshot } from "@/lib/roadmapTypes";
import { buildDashboardUrl, buildSettingsUrl } from "@/lib/urls";

export type JobConnection = "connecting" | "live" | "polling" | "offline";

export interface JobGenerationPanelProps {
  job: JobSnapshot | null;
  events: JobEventData[];
  connection: JobConnection;
  error: Error | null;
  onCancel: () => Promise<unknown>;
  onRetry: () => Promise<unknown>;
  onAnswer: (questionId: string, answer: string) => Promise<unknown>;
  onBackground?: () => void;
  onOpenWorkspace?: () => void;
  onEditRequest?: () => void;
  editLabel?: string;
  workspaceId?: string | null;
  className?: string;
}

/**
 * Shared real server-driven job surface for onboarding and career templates.
 *
 * Composes the existing `JobStatus`/`JobActivity` primitives and the real
 * `useRoadmapJob` snapshot/events. No local timers and no fabricated content:
 * missing providers show the server's recoverable error with settings guidance.
 */
export function JobGenerationPanel({
  job,
  events,
  connection,
  error,
  onCancel,
  onRetry,
  onAnswer,
  onBackground,
  onOpenWorkspace,
  onEditRequest,
  editLabel = "Edit request",
  workspaceId,
  className,
}: JobGenerationPanelProps) {
  const router = useRouter();
  const active = Boolean(
    job && ["queued", "running", "awaiting_input", "cancel_requested"].includes(job.status),
  );
  const background = onBackground ?? (() => router.push(buildDashboardUrl()));
  const terminal = job && ["failed", "canceled", "completed"].includes(job.status);
  const providerMissing = job?.error?.code === "MODEL_NOT_CONFIGURED";

  return (
    <div className={className}>
      <Surface variant="base" radius="card" className="space-y-4 p-5" aria-live="polite">
        {job ? (
          <>
            <JobStatus
              snapshot={job}
              onBackground={background}
              onCancel={onCancel}
              onAnswer={onAnswer}
              onRetry={onRetry}
            />
            {providerMissing && (
              <InlineFeedback
                tone="warning"
                title="Provider not configured"
                action={
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      router.push(
                        workspaceId
                          ? buildSettingsUrl(workspaceId)
                          : buildDashboardUrl(),
                      )
                    }
                  >
                    {workspaceId ? "Open settings" : "Go to dashboard"}
                  </Button>
                }
              >
                {job.error?.message} Configure a roadmap generation provider in
                Settings, then retry. No roadmap content is created without a
                configured provider.
              </InlineFeedback>
            )}
            {job.status === "completed" && onOpenWorkspace && (
              <div className="flex justify-end">
                <Button onClick={onOpenWorkspace}>Open your roadmap</Button>
              </div>
            )}
            {terminal &&
              job.status !== "completed" &&
              onEditRequest && (
                <div className="flex justify-end">
                  <Button variant="outline" onClick={onEditRequest}>
                    {editLabel}
                  </Button>
                </div>
              )}
          </>
        ) : (
          <div
            role="status"
            className="flex items-center gap-2 text-sm text-foreground-muted"
          >
            <Loader2 aria-hidden="true" className="size-4 animate-spin" />
            Loading generation status…
          </div>
        )}
      </Surface>

      {(connection === "offline" || error) && (
        <p role="status" className="mt-3 text-xs text-foreground-muted">
          Connection interrupted. Your generation stays saved on the server.
        </p>
      )}

      <Surface variant="base" radius="widget" className="mt-4 p-4">
        <JobActivity events={events} active={Boolean(active && !providerMissing)} />
      </Surface>
    </div>
  );
}

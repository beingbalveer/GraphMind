"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import type {
  WeeklyKnowledgeReport,
  WeeklyReportAction,
  WeeklyReportItem,
  WeeklyReportInsight,
} from "@graphmind/shared";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import { IconButton } from "@/components/ui/icon-button";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import {
  applyWeeklyReportItemAction,
  dismissWeeklyReport,
  getWeeklyReport,
} from "@/lib/weeklyReportApi";
import { buildChatUrl, buildNodeUrl } from "@/lib/urls";
import { cn } from "@/lib/utils";
import {
  CalendarRange,
  Compass,
  ExternalLink,
  Lightbulb,
  Link2,
  RefreshCw,
  Target,
  Telescope,
  X,
} from "lucide-react";

export interface WeeklyKnowledgeReportCardProps {
  workspaceId: string;
  /** When true, a previously dismissed report is rendered for explicit review. */
  showDismissed?: boolean;
  onDismissed?: () => void;
  className?: string;
}

interface FailedAction {
  itemId: string;
  action: WeeklyReportAction;
}

function asString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) return err.message;
  return fallback;
}

function nodeHref(workspaceId: string, chatId: string, nodeId: string): string {
  if (!chatId || chatId === nodeId) {
    return buildChatUrl(workspaceId, chatId || nodeId);
  }
  return buildNodeUrl(workspaceId, chatId, nodeId);
}

function formatWeekLabel(weekStart: string, weekEnd: string): string {
  const start = new Date(weekStart);
  const end = new Date(weekEnd);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
    return "Weekly report";
  }
  const dayFormat = new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
  const yearFormat = new Intl.DateTimeFormat("en-US", {
    year: "numeric",
    timeZone: "UTC",
  });
  return `${dayFormat.format(start)} – ${dayFormat.format(end)}, ${yearFormat.format(end)}`;
}

const SEVERITY_BADGE: Record<string, BadgeProps["variant"]> = {
  high: "destructive",
  medium: "warning",
  low: "secondary",
};

const MASTERY_BADGE: Record<string, BadgeProps["variant"]> = {
  mastered: "success",
  quizzed: "info",
  explored: "secondary",
  stale: "warning",
  unexplored: "outline",
};

const SHALLOW_REASON_LABEL: Record<string, string> = {
  stale_review: "Stale review",
  low_confidence: "Low confidence",
  never_quizzed: "Never quizzed",
};

const INSIGHT_RELATION_LABEL: Record<string, string> = {
  prerequisite: "Prerequisite connection",
  shared_domain: "Shared domain connection",
  knowledge_map: "Knowledge map connection",
};

function InsightCallout({ insight }: { insight: WeeklyReportInsight | null }) {
  return (
    <section aria-label="Weekly insight" className="flex flex-col gap-2">
      <h4 className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
        <Lightbulb className="size-3.5 shrink-0" aria-hidden="true" />
        Insight connecting two concepts
      </h4>
      {!insight ? (
        <p className="rounded-lg border border-border-subtle bg-background-secondary px-3 py-2 text-xs text-foreground-muted">
          Explore at least two concepts and an insight connecting them will
          appear here.
        </p>
      ) : (
        <Surface variant="muted" radius="widget" className="flex flex-col gap-2 p-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="info">{insight.conceptA.name}</Badge>
            <span className="text-2xs text-foreground-muted">↔</span>
            <Badge variant="info">{insight.conceptB.name}</Badge>
          </div>
          <Badge variant="outline" className="self-start">
            {INSIGHT_RELATION_LABEL[insight.relation] ?? insight.relation}
          </Badge>
          <p className="text-xs text-foreground-muted">{insight.rationale}</p>
        </Surface>
      )}
    </section>
  );
}

export function WeeklyKnowledgeReportCard({
  workspaceId,
  showDismissed = false,
  onDismissed,
  className,
}: WeeklyKnowledgeReportCardProps) {
  const router = useRouter();
  const [report, setReport] = React.useState<WeeklyKnowledgeReport | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);
  const [dismissError, setDismissError] = React.useState<string | null>(null);
  const [failedAction, setFailedAction] = React.useState<FailedAction | null>(null);
  const [activeAction, setActiveAction] = React.useState<string | null>(null);
  const [isDismissing, setIsDismissing] = React.useState(false);
  const [statusMessage, setStatusMessage] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);

  React.useEffect(() => {
    if (!workspaceId) {
      setIsLoading(false);
      return;
    }
    const controller = new AbortController();
    setIsLoading(true);
    setLoadError(null);
    setActionError(null);
    setDismissError(null);
    setFailedAction(null);
    setStatusMessage(null);

    const load = async () => {
      try {
        const loaded = await getWeeklyReport(workspaceId, controller.signal);
        if (controller.signal.aborted) return;
        setReport(loaded);
      } catch (err: unknown) {
        if (controller.signal.aborted) return;
        setLoadError(
          errorMessage(err, "Could not load the weekly knowledge report.")
        );
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    };

    void load();
    return () => controller.abort();
  }, [workspaceId, reloadToken]);

  React.useEffect(() => {
    if (report?.dismissed && !showDismissed) {
      onDismissed?.();
    }
  }, [report?.dismissed, showDismissed, onDismissed]);

  const announceMasteryUpdate = React.useCallback(() => {
    window.dispatchEvent(
      new CustomEvent("concept-mastery-updated", { detail: { workspaceId } })
    );
  }, [workspaceId]);

  const runAction = async (item: WeeklyReportItem, action: WeeklyReportAction) => {
    if (!report || activeAction || isDismissing) return;
    setActiveAction(`${item.id}:${action}`);
    setActionError(null);
    setFailedAction(null);
    setStatusMessage(null);
    try {
      const response = await applyWeeklyReportItemAction(
        workspaceId,
        report.id,
        item.id,
        action
      );
      setReport((previous) =>
        previous
          ? {
              ...previous,
              items: previous.items.map((existing) =>
                existing.id === response.item.id ? response.item : existing
              ),
            }
          : previous
      );
      if (action === "adopt_gap") {
        const conceptName =
          asString(response.result.conceptName) ||
          asString(item.payload.conceptName) ||
          "concept";
        setStatusMessage(`Adopted “${conceptName}”.`);
        announceMasteryUpdate();
      } else if (action === "create_link") {
        setStatusMessage("Connection link created.");
      } else if (action === "explore") {
        setStatusMessage("Exploration prompt saved.");
        announceMasteryUpdate();
        const nodeId = asString(response.result.nodeId);
        const chatId = asString(response.result.chatId) || nodeId;
        if (nodeId) {
          router.push(nodeHref(workspaceId, chatId, nodeId));
        }
      }
    } catch (err: unknown) {
      setActionError(
        errorMessage(err, "Could not apply that report action. Try again.")
      );
      setFailedAction({ itemId: item.id, action });
    } finally {
      setActiveAction(null);
    }
  };

  const handleDismiss = async () => {
    if (!report || isDismissing) return;
    setIsDismissing(true);
    setDismissError(null);
    try {
      const updated = await dismissWeeklyReport(workspaceId, report.id);
      setReport(updated);
    } catch (err: unknown) {
      setDismissError(
        errorMessage(err, "Could not dismiss the weekly report. Try again.")
      );
    } finally {
      setIsDismissing(false);
    }
  };

  const handleRetryAction = () => {
    if (!report || !failedAction) return;
    const item = report.items.find(
      (candidate) => candidate.id === failedAction.itemId
    );
    if (item) {
      void runAction(item, failedAction.action);
    }
  };

  if (isLoading) {
    return (
      <Surface
        variant="raised"
        radius="card"
        className={cn("flex w-full flex-col gap-3 p-4", className)}
        role="status"
        aria-label="Loading weekly knowledge report"
        data-testid="weekly-report-loading"
      >
        <Skeleton label="" aria-hidden="true" className="h-4 w-44 rounded-lg" />
        <Skeleton label="" aria-hidden="true" className="h-16 w-full rounded-xl" />
        <Skeleton label="" aria-hidden="true" className="h-20 w-full rounded-xl" />
        <p className="text-xs text-foreground-muted">
          Loading weekly knowledge report…
        </p>
      </Surface>
    );
  }

  if (loadError) {
    return (
      <Surface
        variant="raised"
        radius="card"
        className={cn("flex w-full flex-col gap-3 p-4", className)}
      >
        <InlineFeedback
          tone="destructive"
          title="Could not load weekly report"
          action={
            <Button
              variant="outline"
              size="sm"
              onClick={() => setReloadToken((value) => value + 1)}
            >
              <RefreshCw className="size-3" aria-hidden="true" />
              Retry
            </Button>
          }
        >
          {loadError}
        </InlineFeedback>
      </Surface>
    );
  }

  if (!report) return null;
  if (report.dismissed && !showDismissed) return null;

  const gaps = report.items.filter((item) => item.type === "knowledge_gap");
  const connections = report.items.filter(
    (item) => item.type === "connection_suggestion"
  );
  const shallow = report.items.filter(
    (item) => item.type === "shallow_exploration"
  );
  const weekLabel = formatWeekLabel(report.weekStart, report.weekEnd);
  const isBusy = Boolean(activeAction) || isDismissing;
  const hasAnyContent =
    gaps.length > 0 ||
    connections.length > 0 ||
    shallow.length > 0 ||
    Boolean(report.insight);

  return (
    <Surface
      variant="raised"
      radius="card"
      className={cn("flex w-full flex-col gap-4 p-4", className)}
      data-testid="weekly-knowledge-report"
    >
      <header className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-2">
          <div className="flex size-7 shrink-0 items-center justify-center rounded-lg border border-border bg-muted text-foreground shadow-xs">
            <CalendarRange className="size-3.5" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-foreground">
              Weekly knowledge report
            </h3>
            <p className="text-2xs text-foreground-muted">{weekLabel}</p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {report.dismissed && <Badge variant="secondary">Dismissed</Badge>}
          {report.dismissed ? (
            showDismissed ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onDismissed?.()}
              >
                Hide report
              </Button>
            ) : null
          ) : (
            <IconButton
              label="Dismiss weekly report"
              onClick={() => void handleDismiss()}
              disabled={isBusy}
              size="iconSm"
            >
              <X aria-hidden="true" className="size-4" />
            </IconButton>
          )}
        </div>
      </header>

      {dismissError && (
        <InlineFeedback
          tone="destructive"
          title="Could not dismiss report"
          action={
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleDismiss()}
              disabled={isDismissing}
            >
              <RefreshCw className="size-3" aria-hidden="true" />
              Retry
            </Button>
          }
        >
          {dismissError}
        </InlineFeedback>
      )}

      {actionError && (
        <InlineFeedback
          tone="destructive"
          title="Action not applied"
          action={
            failedAction ? (
              <Button
                variant="outline"
                size="sm"
                onClick={handleRetryAction}
                disabled={isBusy}
              >
                <RefreshCw className="size-3" aria-hidden="true" />
                Retry
              </Button>
            ) : undefined
          }
        >
          {actionError}
        </InlineFeedback>
      )}

      {statusMessage && (
        <InlineFeedback tone="success">{statusMessage}</InlineFeedback>
      )}

      <InsightCallout insight={report.insight ?? null} />

      {!hasAnyContent && (
        <p className="rounded-lg border border-border-subtle bg-background-secondary px-3 py-2.5 text-xs text-foreground-muted">
          Not enough workspace activity for suggestions this week. Add or
          connect nodes and concepts to get a richer report next week.
        </p>
      )}

      <section aria-label="Connection suggestions" className="flex flex-col gap-2">
        <h4 className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
          <Link2 className="size-3.5 shrink-0" aria-hidden="true" />
          Connection suggestions
        </h4>
        {connections.length === 0 ? (
          <p className="rounded-lg border border-border-subtle bg-surface px-3 py-2 text-xs text-foreground-muted">
            No isolated nodes need a connection suggestion this week.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {connections.map((item) => {
              const sourceNodeId = asString(item.payload.sourceNodeId);
              const sourceChatId =
                asString(item.payload.sourceChatId) || sourceNodeId;
              const sourceTitle =
                asString(item.payload.sourceTitle) || "Isolated node";
              const targetNodeId = asString(item.payload.targetNodeId);
              const targetChatId =
                asString(item.payload.targetChatId) || targetNodeId;
              const targetTitle =
                asString(item.payload.targetTitle) || "Suggested node";
              const sharedConcepts = asStringArray(
                item.payload.sharedConcepts
              );
              const sharedDomains = asStringArray(item.payload.sharedDomains);
              const actionKey = `${item.id}:create_link`;
              return (
                <li
                  key={item.id}
                  className="flex flex-col gap-2 rounded-xl border border-border-subtle bg-surface p-3"
                >
                  <div className="flex flex-wrap items-center gap-1.5 text-xs text-foreground">
                    <span className="min-w-0 truncate font-semibold">
                      {sourceTitle}
                    </span>
                    <span aria-hidden="true" className="text-foreground-muted">
                      →
                    </span>
                    <span className="min-w-0 truncate font-semibold">
                      {targetTitle}
                    </span>
                  </div>
                  <p className="text-xs text-foreground-muted">
                    {item.rationale}
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {sharedConcepts.slice(0, 3).map((concept) => (
                      <Badge key={concept} variant="info">
                        {concept}
                      </Badge>
                    ))}
                    {sharedConcepts.length === 0 &&
                      sharedDomains.slice(0, 2).map((domain) => (
                        <Badge key={domain} variant="secondary">
                          {domain}
                        </Badge>
                      ))}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        router.push(
                          nodeHref(
                            workspaceId,
                            sourceChatId,
                            sourceNodeId
                          )
                        )
                      }
                      aria-label={`Open node: ${sourceTitle}`}
                    >
                      <ExternalLink className="size-3" aria-hidden="true" />
                      Open node
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() =>
                        router.push(
                          nodeHref(
                            workspaceId,
                            targetChatId,
                            targetNodeId
                          )
                        )
                      }
                      aria-label={`Open suggested match: ${targetTitle}`}
                    >
                      <Compass className="size-3" aria-hidden="true" />
                      Open match
                    </Button>
                    {item.status === "linked" ? (
                      <Badge variant="success">Linked</Badge>
                    ) : (
                      <Button
                        variant="default"
                        size="sm"
                        loading={activeAction === actionKey}
                        disabled={isBusy && activeAction !== actionKey}
                        onClick={() => void runAction(item, "create_link")}
                      >
                        <Link2 className="size-3" aria-hidden="true" />
                        Create link
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-label="Shallow explorations" className="flex flex-col gap-2">
        <h4 className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
          <Telescope className="size-3.5 shrink-0" aria-hidden="true" />
          Shallow explorations
        </h4>
        {shallow.length === 0 ? (
          <p className="rounded-lg border border-border-subtle bg-surface px-3 py-2 text-xs text-foreground-muted">
            No shallow explorations flagged this week.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {shallow.map((item) => {
              const conceptName =
                asString(item.payload.conceptName) || "Concept";
              const domain = asString(item.payload.domain);
              const masteryLevel =
                asString(item.payload.masteryLevel) || "explored";
              const confidence = asNumber(item.payload.confidenceScore);
              const reason = asString(item.payload.reason);
              const actionKey = `${item.id}:explore`;
              const exploredNodeId = asString(item.actionResult?.nodeId);
              const exploredChatId =
                asString(item.actionResult?.chatId) || exploredNodeId;
              return (
                <li
                  key={item.id}
                  className="flex flex-col gap-2 rounded-xl border border-border-subtle bg-surface p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-xs font-semibold text-foreground">
                        {conceptName}
                      </p>
                      {domain && (
                        <p className="text-2xs text-foreground-muted">{domain}</p>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {confidence !== null && (
                        <span className="text-2xs text-foreground-muted">
                          {Math.round(confidence * 100)}%
                        </span>
                      )}
                      <Badge
                        variant={MASTERY_BADGE[masteryLevel] ?? "outline"}
                      >
                        {masteryLevel}
                      </Badge>
                    </div>
                  </div>
                  {reason && (
                    <Badge variant="warning" className="self-start">
                      {SHALLOW_REASON_LABEL[reason] ?? reason}
                    </Badge>
                  )}
                  <p className="text-xs text-foreground-muted">
                    {item.rationale}
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    {item.status === "explored" ? (
                      <>
                        <Badge variant="success">Explored</Badge>
                        {exploredNodeId && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() =>
                              router.push(
                                nodeHref(
                                  workspaceId,
                                  exploredChatId,
                                  exploredNodeId
                                )
                              )
                            }
                            aria-label={`Open explored node: ${conceptName}`}
                          >
                            <ExternalLink
                              className="size-3"
                              aria-hidden="true"
                            />
                            Open node
                          </Button>
                        )}
                      </>
                    ) : (
                      <Button
                        variant="outline"
                        size="sm"
                        loading={activeAction === actionKey}
                        disabled={isBusy && activeAction !== actionKey}
                        onClick={() => void runAction(item, "explore")}
                      >
                        <Telescope className="size-3" aria-hidden="true" />
                        Explore
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-label="Knowledge gaps" className="flex flex-col gap-2">
        <h4 className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
          <Target className="size-3.5 shrink-0" aria-hidden="true" />
          Knowledge gaps
        </h4>
        {gaps.length === 0 ? (
          <p className="rounded-lg border border-border-subtle bg-surface px-3 py-2 text-xs text-foreground-muted">
            No prerequisite gaps detected this week.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {gaps.map((item) => {
              const conceptName =
                asString(item.payload.conceptName) || "Knowledge gap";
              const domain = asString(item.payload.domain);
              const severity =
                asString(item.payload.severity) || "medium";
              const gapStatus = asString(item.payload.status) || "missing";
              const suggestedAction = asString(
                item.payload.suggestedAction
              );
              const actionKey = `${item.id}:adopt_gap`;
              return (
                <li
                  key={item.id}
                  className="flex flex-col gap-2 rounded-xl border border-border-subtle bg-surface p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-xs font-semibold text-foreground">
                        {conceptName}
                      </p>
                      {domain && (
                        <p className="text-2xs text-foreground-muted">{domain}</p>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <Badge
                        variant={SEVERITY_BADGE[severity] ?? "secondary"}
                      >
                        {severity}
                      </Badge>
                      <Badge variant="mono">{gapStatus}</Badge>
                    </div>
                  </div>
                  {suggestedAction && (
                    <p className="text-xs text-foreground-muted">
                      {suggestedAction}
                    </p>
                  )}
                  <p className="text-2xs text-foreground-muted">
                    {item.rationale}
                  </p>
                  {item.status === "adopted" ? (
                    <Badge variant="success" className="self-start">
                      Adopted
                    </Badge>
                  ) : (
                    <Button
                      variant="outline"
                      size="sm"
                      className="self-start"
                      loading={activeAction === actionKey}
                      disabled={isBusy && activeAction !== actionKey}
                      onClick={() => void runAction(item, "adopt_gap")}
                    >
                      <Target className="size-3" aria-hidden="true" />
                      Adopt gap
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </Surface>
  );
}

"use client";
import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Lock } from "lucide-react";
import { Drawer } from "@/components/ui/drawer";
import { Button } from "@/components/ui/button";
import {
  readTopicBrief,
  openTopicSession,
  listTopicSessions,
  setTopicSelfAssessment,
} from "@/lib/roadmapApi";
import { buildChatUrl } from "@/lib/urls";
import { buildNodeUrl } from "@/lib/urls";
import type {
  CurriculumView,
  SelfAssessmentStatus,
  TopicBrief,
  TopicProgressData,
  TopicSessionSummary,
} from "@/lib/roadmapTypes";
import { TopicEditor } from "./TopicEditor";
import { CurriculumGroup } from "./CurriculumGroup";
import { SourcesList } from "./SourcesList";
import { TopicProgressControl } from "./TopicProgressControl";
import {
  PrerequisiteGuidance,
  formatPrerequisiteMessage,
} from "./PrerequisiteGuidance";
export function TopicBriefDrawer({
  view,
  topicId,
  onClose,
  onProgress,
  onSaved,
  onReload,
  locked = false,
  unlockDate,
  onOpenTopic,
}: {
  view: CurriculumView;
  topicId: string | null;
  onClose: () => void;
  onProgress: (progress: TopicProgressData) => void;
  onSaved?: (view: CurriculumView) => void;
  onReload?: () => Promise<void>;
  locked?: boolean;
  unlockDate?: string | null;
  onOpenTopic?: (topicId: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const canWrite = view.canWrite !== false;
  const canEdit = canWrite && Boolean(onSaved);
  const router = useRouter();
  const pathname = usePathname();
  const [localTopicId, setLocalTopicId] = useState<string | null>(null);
  useEffect(() => {
    setLocalTopicId(null);
  }, [topicId]);
  const activeTopicId = localTopicId ?? topicId;
  const requestScope = useRef(0);
  useEffect(() => {
    requestScope.current += 1;
    return () => {
      requestScope.current += 1;
    };
  }, [pathname, view.workspaceId, view.revisionId, activeTopicId]);
  function close() {
    requestScope.current += 1;
    setLocalTopicId(null);
    onClose();
  }
  function openTopic(nextTopicId: string) {
    setLocalTopicId(nextTopicId);
    onOpenTopic?.(nextTopicId);
  }
  const [brief, setBrief] = useState<TopicBrief | null>(null);
  const [sessions, setSessions] = useState<TopicSessionSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [reload, setReload] = useState(0);
  const [historyReload, setHistoryReload] = useState(0);
  const [assessmentPending, setAssessmentPending] =
    useState<SelfAssessmentStatus | null>(null);
  const [assessmentError, setAssessmentError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(new Set<string>());
  const keys = useRef(new Map<string, string>());
  const busy = useRef(false);
  useEffect(() => {
    setBrief(null);
    setSessions([]);
    setError(null);
    setHistoryError(null);
    setAssessmentError(null);
    setAssessmentPending(null);
    setExpanded(new Set());
    if (!activeTopicId) return;
    const controller = new AbortController();
    void readTopicBrief(view.workspaceId, activeTopicId, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setBrief(data);
      })
      .catch((error) => {
        if (!controller.signal.aborted)
          setError(
            error instanceof Error
              ? error.message
              : "Could not load this topic.",
          );
      });
    return () => controller.abort();
  }, [view.workspaceId, view.revisionId, activeTopicId, reload]);
  useEffect(() => {
    setSessions([]);
    setHistoryError(null);
    if (!activeTopicId) return;
    const controller = new AbortController();
    void listTopicSessions(view.workspaceId, activeTopicId, 20, controller.signal)
      .then((history) => {
        if (!controller.signal.aborted) setSessions(history.sessions);
      })
      .catch((error) => {
        if (!controller.signal.aborted)
          setHistoryError(
            error instanceof Error
              ? error.message
              : "Could not load saved lesson sessions.",
          );
      });
    return () => controller.abort();
  }, [view.workspaceId, activeTopicId, historyReload]);
  const toggle = (id: string) =>
    setExpanded((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  async function start(fresh = false) {
    if (
      !brief ||
      !canWrite ||
      busy.current ||
      locked ||
      (fresh && brief.item.participation === "archived")
    )
      return;
    const scope = requestScope.current;
    busy.current = true;
    setPending(true);
    setError(null);
    const keyName = `${brief.item.id}:${fresh}`;
    let key = keys.current.get(keyName);
    if (!key) {
      key = crypto.randomUUID();
      keys.current.set(keyName, key);
    }
    try {
      const session = await openTopicSession(
        view.workspaceId,
        brief.item.id,
        key,
        fresh,
      );
      if (scope !== requestScope.current) return;
      if (fresh) keys.current.delete(keyName);
      onClose();
      router.push(buildChatUrl(view.workspaceId, session.chatId));
    } catch (error) {
      if (scope !== requestScope.current) return;
      setError(
        error instanceof Error
          ? error.message
          : "Could not open your lesson. Try again.",
      );
    } finally {
      busy.current = false;
      setPending(false);
    }
  }
  function change(progress: TopicProgressData) {
    setBrief((old) => (old ? { ...old, progress } : old));
    onProgress(progress);
    void onReload?.();
  }
  async function assess(status: SelfAssessmentStatus) {
    if (
      !brief ||
      !canWrite ||
      brief.item.participation === "archived" ||
      assessmentPending
    )
      return;
    const scope = requestScope.current;
    setAssessmentPending(status);
    setAssessmentError(null);
    try {
      const saved = await setTopicSelfAssessment(
        view.workspaceId,
        brief.item.id,
        status,
      );
      if (scope !== requestScope.current) return;
      setBrief((old) => (old ? { ...old, selfAssessment: saved } : old));
      setReload((old) => old + 1);
      void onReload?.();
    } catch (error) {
      if (scope !== requestScope.current) return;
      setAssessmentError(
        error instanceof Error
          ? error.message
          : "Could not save self-assessment. Try again.",
      );
    } finally {
      if (scope === requestScope.current) setAssessmentPending(null);
    }
  }
  function sessionStateLabel(state: TopicSessionSummary["lessonStartState"]) {
    switch (state) {
      case "pending": return "Ready to start";
      case "started": return "In progress";
      case "completed": return "Completed";
      case "interrupted": return "Interrupted";
    }
  }
  const origin = activeTopicId
    ? view.origins?.find((candidate) => candidate.topicId === activeTopicId)
    : undefined;
  const missingPrerequisites =
    brief?.missingPrerequisites ?? brief?.gate?.missingPrerequisites ?? [];
  const prerequisiteMessage =
    brief && missingPrerequisites.length
      ? formatPrerequisiteMessage(
          brief.item.title,
          missingPrerequisites.map((prerequisite) => prerequisite.title),
        )
      : "";
  return (
    <>
      <Drawer
        isOpen={Boolean(activeTopicId)}
        onClose={close}
        title="Learning brief"
      >
        <div className="min-h-0 flex-1 overflow-y-auto p-6">
          {!brief ? (
            <div className="space-y-3">
              {error ? (
                <>
                  <p role="alert" className="text-sm text-foreground-muted">
                    {error}
                  </p>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setReload((old) => old + 1)}
                  >
                    Retry
                  </Button>
                </>
              ) : (
                <p role="status" className="text-sm text-foreground-muted">
                  Loading topic…
                </p>
              )}
            </div>
          ) : (
            <div className="space-y-5">
              <div className="space-y-3">
                <h2 className="font-roadmap-display text-brief-title font-normal leading-tight">
                  {brief.item.title}
                </h2>
                <p className="text-xs text-foreground-subtle">
                  {brief.item.path === "further"
                    ? "Further learning"
                    : "Core path"}{" "}
                  ·{" "}
                  {brief.item.estimateMinutes
                    ? `${brief.item.estimateMinutes} min`
                    : "Self paced"}
                </p>
                {locked && (
                  <p
                    role="status"
                    className="rounded-xl border border-border-subtle bg-background-secondary px-3 py-2 text-xs text-foreground-muted"
                  >
                    {unlockDate
                      ? `This topic is locked until ${unlockDate}. Use catch-up or wait for its day to unlock it.`
                      : "This topic is locked. Use catch-up or wait for its day to unlock it."}
                  </p>
                )}
                <p className="reading-text text-reading-foreground">
                  {brief.item.brief}
                </p>
                {brief.gate?.locked && (
                  <p className="flex items-center gap-1.5 text-xs text-foreground-muted">
                    <Lock aria-hidden="true" className="size-3" />
                    Locked until prerequisites are completed
                  </p>
                )}
              </div>
              {missingPrerequisites.length > 0 && (
                <PrerequisiteGuidance
                  message={prerequisiteMessage}
                  prerequisites={missingPrerequisites}
                  onOpen={openTopic}
                />
              )}
              {origin && (
                <section className="space-y-2 rounded-xl border border-border-subtle bg-background-secondary p-3">
                  <h3 className="text-sm font-medium">Added from exploration</h3>
                  <p className="text-xs text-foreground-muted">{origin.sourceTitle}</p>
                  {origin.sourceExcerpt && (
                    <p className="line-clamp-4 whitespace-pre-wrap reading-text text-reading-foreground">
                      {origin.sourceExcerpt}
                    </p>
                  )}
                  {origin.unavailable || !origin.sourceWorkspaceId || !origin.sourceChatId || !origin.sourceNodeId ? (
                    <p className="text-xs text-foreground-subtle">The source conversation is no longer available.</p>
                  ) : (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => router.push(buildNodeUrl(
                        origin.sourceWorkspaceId!,
                        origin.sourceChatId!,
                        origin.sourceNodeId!,
                      ))}
                    >
                      Open source branch
                    </Button>
                  )}
                </section>
              )}
              {canWrite && (
                <section
                  aria-labelledby="topic-self-assessment-heading"
                  className="space-y-2 rounded-xl border border-border-subtle bg-background-secondary p-3"
                >
                  <h3
                    id="topic-self-assessment-heading"
                    className="text-sm font-medium"
                  >
                    Self-assessment
                  </h3>
                  <p className="text-xs text-foreground-muted">
                    Already know this topic? Mark it ready to unlock dependent
                    topics. You can change this anytime.
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant={
                        brief.selfAssessment?.status === "ready"
                          ? "default"
                          : "outline"
                      }
                      size="sm"
                      aria-pressed={brief.selfAssessment?.status === "ready"}
                      disabled={
                        Boolean(assessmentPending) ||
                        brief.item.participation === "archived"
                      }
                      onClick={() => void assess("ready")}
                    >
                      {assessmentPending === "ready"
                        ? "Saving…"
                        : "I already know this"}
                    </Button>
                    <Button
                      variant={
                        brief.selfAssessment?.status === "needs_practice"
                          ? "secondary"
                          : "outline"
                      }
                      size="sm"
                      aria-pressed={
                        brief.selfAssessment?.status === "needs_practice"
                      }
                      disabled={
                        Boolean(assessmentPending) ||
                        brief.item.participation === "archived"
                      }
                      onClick={() => void assess("needs_practice")}
                    >
                      {assessmentPending === "needs_practice"
                        ? "Saving…"
                        : "Not yet"}
                    </Button>
                  </div>
                  {brief.selfAssessment && (
                    <p className="text-xs text-foreground-muted">
                      Saved:{" "}
                      {brief.selfAssessment.status === "ready"
                        ? "I already know this"
                        : "Not yet"}
                    </p>
                  )}
                  {assessmentError && (
                    <p role="alert" className="text-xs text-destructive">
                      {assessmentError}
                    </p>
                  )}
                </section>
              )}
              <section className="space-y-2">
                <h3 className="text-sm font-medium">What you’ll learn</h3>
                <ul className="reading-text list-disc space-y-2 pl-5 text-reading-foreground">
                  {brief.item.objectives.map((objective, index) => (
                    <li key={index}>{objective}</li>
                  ))}
                </ul>
              </section>
              <section className="space-y-2" aria-labelledby="topic-session-history-heading">
                <h3 id="topic-session-history-heading" className="text-sm font-medium">
                  Saved lesson sessions
                </h3>
                {historyError ? (
                  <div className="space-y-2">
                    <p role="alert" className="text-xs text-foreground-muted">{historyError}</p>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setHistoryReload((old) => old + 1)}
                    >
                      Retry session history
                    </Button>
                  </div>
                ) : sessions.length ? (
                  <div className="space-y-1">
                    {sessions.map((session, index) => (
                      <Button
                        key={session.id}
                        variant="ghost"
                        className="h-auto w-full justify-start rounded-xl border border-border-subtle px-3 py-2 text-left"
                        onClick={() => {
                          close();
                          router.push(buildChatUrl(view.workspaceId, session.chatId));
                        }}
                        aria-label={`Resume lesson session ${index + 1}${session.archived ? ", archived topic" : ""}`}
                      >
                        <span className="flex min-w-0 flex-col items-start gap-0.5">
                          <span className="text-sm font-medium text-foreground">
                            {session.isPrimary ? "Primary lesson" : `Session ${index + 1}`}
                            {session.archived ? " · Archived topic" : ""}
                          </span>
                          <span className="text-xs text-foreground-muted">
                            Updated {new Date(session.updatedAt).toLocaleDateString()} · {sessionStateLabel(session.lessonStartState)}
                          </span>
                        </span>
                      </Button>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-foreground-muted">No saved sessions yet.</p>
                )}
              </section>
              {brief.item.exercise && (
                <section className="space-y-2">
                  <h3 className="text-sm font-medium">Try it</h3>
                  <p className="reading-text rounded-xl bg-background p-4 text-reading-foreground">
                    {brief.item.exercise}
                  </p>
                </section>
              )}
              <CurriculumGroup
                id="topic-resources"
                title="Resources"
                open={expanded.has("resources")}
                onToggle={() => toggle("resources")}
              >
                <div className="space-y-4">
                  <SourcesList
                    showHeading={false}
                    sources={[...brief.resources]
                      .sort((a, b) => a.order - b.order)
                      .map((resource) => resource.source)}
                    rationales={Object.fromEntries(
                      brief.resources.map((resource) => [
                        resource.source.id,
                        resource.rationale,
                      ]),
                    )}
                  />
                  {!brief.resources.length && (
                    <p className="text-xs text-foreground-muted">
                      No resources available in this revision.
                    </p>
                  )}
                </div>
              </CurriculumGroup>
              <CurriculumGroup
                id="topic-prerequisites"
                title="Prerequisites"
                open={expanded.has("prerequisites")}
                onToggle={() => toggle("prerequisites")}
              >
                <div className="space-y-2">
                  {brief.prerequisites.map((item) => (
                    <p key={item.id} className="reading-text text-reading-foreground">
                      {item.title} ·{" "}
                      {view.progress[item.id]?.status === "completed"
                        ? "Completed"
                        : "Not completed"}
                    </p>
                  ))}
                  {!brief.prerequisites.length && (
                    <p className="text-xs text-foreground-muted">
                      No required earlier topics.
                    </p>
                  )}
                </div>
              </CurriculumGroup>
              <CurriculumGroup
                id="learning-details"
                title="Learning details"
                open={expanded.has("details")}
                onToggle={() => toggle("details")}
              >
                <div className="space-y-3">
                  {canEdit && onSaved && (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setEditing(true)}
                    >
                      Edit topic
                    </Button>
                  )}
                  {brief.latestCheck && (
                    <div className="rounded-xl border border-border p-3 text-xs text-foreground-muted">
                      <p className="font-medium">
                        Latest AI assessment ·{" "}
                        {new Date(
                          brief.latestCheck.createdAt,
                        ).toLocaleDateString()}
                      </p>
                      <p>{String(brief.latestCheck.result.rating ?? "")}</p>
                      <p>{String(brief.latestCheck.result.nextStep ?? "")}</p>
                    </div>
                  )}
                  {canWrite && (
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={pending || locked || brief.item.participation === "archived"}
                      aria-label="Start a new lesson conversation"
                      onClick={() => void start(true)}
                    >
                      Start fresh session
                    </Button>
                  )}
                </div>
              </CurriculumGroup>
              {error && (
                <p role="alert" className="text-xs text-destructive">
                  {error}
                </p>
              )}
            </div>
          )}
        </div>
        {brief && canWrite && (
          <footer className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-border p-4">
            <TopicProgressControl
              workspaceId={view.workspaceId}
              progress={brief.progress}
              onChange={change}
              disabled={locked}
            />
            <Button
              disabled={pending || locked || brief.item.participation === "archived"}
              onClick={() => void start()}
            >
              {pending
                ? "Opening…"
                : brief.defaultChatId
                  ? "Continue lesson"
                  : "Start learning"}
            </Button>
          </footer>
        )}
      </Drawer>
      {editing && brief && canEdit && onSaved && (
        <TopicEditor
          view={view}
          topicId={brief.item.id}
          onClose={() => setEditing(false)}
          onSaved={(next) => {
            onSaved(next);
            setEditing(false);
            setReload((old) => old + 1);
          }}
          onReload={onReload}
        />
      )}
    </>
  );
}

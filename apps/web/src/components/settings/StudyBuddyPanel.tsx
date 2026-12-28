"use client";

import { useState } from "react";
import { RefreshCw, UserRoundPlus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { CopyButton } from "@/components/ui/copy-button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useStudyBuddy } from "@/hooks/useStudyBuddy";
import type { BuddySignalStatus } from "@/lib/studyBuddyApi";
import { cn } from "@/lib/utils";

export interface StudyBuddyPanelProps {
  workspaceId?: string | null;
  className?: string;
}

const SIGNAL_BADGE: Record<
  BuddySignalStatus,
  { label: string; variant: "success" | "info" | "secondary" }
> = {
  completed: { label: "Completed", variant: "success" },
  in_progress: { label: "In progress", variant: "info" },
  not_started: { label: "Not started", variant: "secondary" },
};

function formatWhen(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

/** Opt-in study buddy pairing, anonymized signals, and shared notes (§8.2). */
export function StudyBuddyPanel({ workspaceId, className }: StudyBuddyPanelProps) {
  const buddy = useStudyBuddy(workspaceId);
  const [inviteCode, setInviteCode] = useState("");
  const [noteText, setNoteText] = useState("");
  const [confirmUnpair, setConfirmUnpair] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const pair = buddy.state.pair;
  const activePair = pair?.status === "active" ? pair : null;

  const handleCreateInvite = async () => {
    setFeedback(null);
    const created = await buddy.createInvite();
    if (created) setFeedback("Invite code created.");
  };

  const handleAccept = async () => {
    const code = inviteCode.trim();
    if (!code) return;
    setFeedback(null);
    const paired = await buddy.acceptInvite(code);
    if (paired) {
      setInviteCode("");
      setFeedback("Study buddy paired.");
    }
  };

  const handleAddNote = async () => {
    const body = noteText.trim();
    if (!body) return;
    setFeedback(null);
    const note = await buddy.addNote(body);
    if (note) {
      setNoteText("");
      setFeedback("Note added.");
    }
  };

  const handleUnpair = async () => {
    setFeedback(null);
    const revoked = await buddy.revoke();
    if (revoked) setFeedback("Study buddy unpaired.");
  };

  return (
    <div
      data-testid="study-buddy-panel"
      className={cn("max-w-2xl space-y-8", className)}
    >
      {!workspaceId ? (
        <section className="space-y-1">
          <h2 className="text-sm font-medium text-foreground">Study buddy</h2>
          <p className="text-sm text-foreground-muted">
            Open a workspace to pair with a study buddy.
          </p>
        </section>
      ) : buddy.isLoading ? (
        <p role="status" className="text-sm text-foreground-muted">
          Loading study buddy…
        </p>
      ) : buddy.error ? (
        <div
          data-testid="study-buddy-error"
          role="alert"
          className="flex items-start justify-between gap-4 rounded-xl border border-destructive/30 bg-destructive/10 p-4"
        >
          <p className="text-sm text-destructive">{buddy.error}</p>
          <Button size="sm" variant="outline" onClick={buddy.retry}>
            <RefreshCw className="size-3.5" />
            Retry
          </Button>
        </div>
      ) : activePair ? (
        <>
          <section className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-medium text-foreground">Study buddy</h2>
              <Badge variant="success">Active</Badge>
              <Badge variant="secondary">
                {activePair.role === "requester" ? "Invited by you" : "Joined via invite"}
              </Badge>
            </div>
            <p className="text-sm text-foreground-muted">
              You are paired with an anonymized study buddy. Only topic titles and
              exploration patterns are shared — never lesson bodies, chats, or
              private workspace data.
            </p>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setConfirmUnpair(true)}
            >
              Unpair study buddy
            </Button>
          </section>

          <section aria-labelledby="buddy-signals-heading" className="space-y-3">
            <div>
              <h2
                id="buddy-signals-heading"
                className="text-sm font-medium text-foreground"
              >
                Your study buddy explored this too
              </h2>
              <p className="mt-1 text-sm text-foreground-muted">
                Anonymized title and exploration pattern signals only.
              </p>
            </div>
            {buddy.state.signals.length === 0 ? (
              <p
                data-testid="buddy-signals-empty"
                className="rounded-xl border border-border-subtle bg-surface p-4 text-sm text-foreground-muted"
              >
                No exploration activity to show yet.
              </p>
            ) : (
              <ul className="divide-y divide-border rounded-xl border border-border-subtle bg-surface">
                {buddy.state.signals.map((signal) => (
                  <li
                    key={signal.title}
                    data-testid="buddy-signal"
                    className="flex flex-wrap items-start justify-between gap-3 p-4"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-foreground">
                        {signal.title}
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-foreground-muted">
                        <span>
                          {signal.sessionCount}{" "}
                          {signal.sessionCount === 1 ? "session" : "sessions"}
                        </span>
                        {signal.lastExploredAt && (
                          <span>Last explored {formatWhen(signal.lastExploredAt)}</span>
                        )}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {signal.alsoInYourRoadmap && (
                        <Badge variant="outline">Also in your roadmap</Badge>
                      )}
                      <Badge variant={SIGNAL_BADGE[signal.status].variant}>
                        {SIGNAL_BADGE[signal.status].label}
                      </Badge>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="buddy-notes-heading" className="space-y-3">
            <div>
              <h2
                id="buddy-notes-heading"
                className="text-sm font-medium text-foreground"
              >
                Shared notes
              </h2>
              <p className="mt-1 text-sm text-foreground-muted">
                Leave a short note for each other while you are paired. Unpairing
                hides notes immediately.
              </p>
            </div>
            {buddy.state.notes.length === 0 ? (
              <p
                data-testid="buddy-notes-empty"
                className="rounded-xl border border-border-subtle bg-surface p-4 text-sm text-foreground-muted"
              >
                No notes yet. Write the first one below.
              </p>
            ) : (
              <ul className="space-y-2">
                {buddy.state.notes.map((note) => (
                  <li
                    key={note.id}
                    data-testid="buddy-note"
                    className={cn(
                      "rounded-xl border border-border-subtle p-4",
                      note.mine ? "bg-surface" : "bg-background-secondary",
                    )}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-xs font-medium text-foreground-muted">
                          {note.mine ? "You" : "Your buddy"} ·{" "}
                          {formatWhen(note.createdAt)}
                        </p>
                        <p className="mt-1 whitespace-pre-wrap text-sm text-foreground">
                          {note.body}
                        </p>
                      </div>
                      {note.mine && (
                        <Button
                          size="xs"
                          variant="ghost"
                          aria-label="Delete note"
                          disabled={buddy.pendingAction === "delete-note"}
                          onClick={() => void buddy.deleteNote(note.id)}
                        >
                          Delete
                        </Button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
            <div className="space-y-2">
              <label
                htmlFor="study-buddy-note"
                className="text-sm font-medium text-foreground"
              >
                Add a note
              </label>
              <Textarea
                id="study-buddy-note"
                aria-label="Note for your study buddy"
                value={noteText}
                maxLength={1000}
                className="min-h-20"
                placeholder="Share encouragement or a study tip"
                onChange={(event) => setNoteText(event.target.value)}
              />
              <Button
                size="sm"
                loading={buddy.pendingAction === "note"}
                loadingLabel="Sending note"
                disabled={!noteText.trim()}
                onClick={() => void handleAddNote()}
              >
                Send note
              </Button>
            </div>
          </section>
        </>
      ) : (
        <>
          <section className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-medium text-foreground">Study buddy</h2>
              {pair?.status === "pending" && (
                <Badge variant="warning">Invite pending</Badge>
              )}
            </div>
            <p className="text-sm text-foreground-muted">
              Pair opt-in with one other learner for anonymized exploration
              signals and shared notes. You can unpair at any time.
            </p>
          </section>

          <section
            aria-labelledby="buddy-invite-heading"
            className="space-y-3 rounded-xl border border-border-subtle bg-surface p-4"
          >
            <div>
              <h2
                id="buddy-invite-heading"
                className="text-sm font-medium text-foreground"
              >
                Invite a study buddy
              </h2>
              <p className="mt-1 text-sm text-foreground-muted">
                {pair?.status === "pending"
                  ? "Your invite is waiting to be accepted. Share the code or rotate it below."
                  : "Generate a one-time code and share it with someone you want to learn alongside."}
              </p>
            </div>
            {buddy.invite && (
              <div className="rounded-lg border border-border-subtle bg-background-secondary p-3">
                <p className="text-xs font-medium text-foreground-muted">
                  Share this invite code
                </p>
                <div className="mt-1 flex items-center gap-2">
                  <code
                    data-testid="study-buddy-invite-code"
                    className="font-mono text-base font-semibold tracking-wider text-foreground"
                  >
                    {buddy.invite.inviteCode}
                  </code>
                  <CopyButton
                    text={buddy.invite.inviteCode}
                    title="Copy invite code"
                    copiedTitle="Invite code copied"
                  />
                </div>
                <p className="mt-1 text-xs text-foreground-subtle">
                  Expires {formatWhen(buddy.invite.expiresAt)}
                </p>
              </div>
            )}
            <Button
              size="sm"
              variant="outline"
              loading={buddy.pendingAction === "invite"}
              loadingLabel="Creating invite code"
              onClick={() => void handleCreateInvite()}
            >
              <UserRoundPlus className="size-3.5" />
              {buddy.invite || pair?.status === "pending"
                ? "Create new invite code"
                : "Create invite code"}
            </Button>
          </section>

          <section
            aria-labelledby="buddy-accept-heading"
            className="space-y-3 rounded-xl border border-border-subtle bg-surface p-4"
          >
            <div>
              <h2
                id="buddy-accept-heading"
                className="text-sm font-medium text-foreground"
              >
                Accept an invite
              </h2>
              <p className="mt-1 text-sm text-foreground-muted">
                Enter the code your study buddy shared with you.
              </p>
            </div>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <Input
                aria-label="Study buddy invite code"
                value={inviteCode}
                maxLength={64}
                placeholder="e.g. A1B2C3D4"
                className="sm:max-w-60"
                onChange={(event) => setInviteCode(event.target.value.toUpperCase())}
              />
              <Button
                size="sm"
                variant="outline"
                loading={buddy.pendingAction === "accept"}
                loadingLabel="Accepting invite"
                disabled={!inviteCode.trim()}
                onClick={() => void handleAccept()}
              >
                Accept invite
              </Button>
            </div>
          </section>
        </>
      )}

      {buddy.actionError && (
        <p role="alert" className="text-sm text-destructive">
          {buddy.actionError}
        </p>
      )}
      <p role="status" aria-live="polite" className="text-xs text-success">
        {feedback}
      </p>

      <ConfirmDialog
        isOpen={confirmUnpair}
        onClose={() => setConfirmUnpair(false)}
        onConfirm={handleUnpair}
        title="Unpair study buddy?"
        description="You will both stop seeing each other's exploration signals and shared notes immediately. You can pair again later with a new invite code."
        confirmText="Unpair"
        variant="destructive"
        isLoading={buddy.pendingAction === "revoke"}
      />
    </div>
  );
}

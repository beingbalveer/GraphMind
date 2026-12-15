"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, Code2, Loader2, RefreshCw, TriangleAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import { Textarea } from "@/components/ui/textarea";
import {
  getCodeChallenge,
  submitChallengeCode,
  type ChallengeGenerationConfig,
  type CodeChallenge,
} from "@/lib/challengeApi";

export interface CodeChallengeCardProps {
  workspaceId: string;
  challengeId: string;
  generationConfig?: ChallengeGenerationConfig;
  canEdit?: boolean;
  onChallengeLoaded?: (challenge: CodeChallenge) => void;
}

function languageLabel(language: string): string {
  if (!language) return "Code";
  return language.charAt(0).toUpperCase() + language.slice(1);
}

export function CodeChallengeCard({
  workspaceId,
  challengeId,
  generationConfig,
  canEdit = true,
  onChallengeLoaded,
}: CodeChallengeCardProps) {
  const [challenge, setChallenge] = useState<CodeChallenge | null>(null);
  const [code, setCode] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const onChallengeLoadedRef = useRef(onChallengeLoaded);

  useEffect(() => {
    onChallengeLoadedRef.current = onChallengeLoaded;
  }, [onChallengeLoaded]);

  const loadChallenge = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const loaded = await getCodeChallenge(workspaceId, challengeId);
      setChallenge(loaded);
      setCode(loaded.latestSubmission?.code ?? loaded.starterCode ?? "");
      onChallengeLoadedRef.current?.(loaded);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Could not load code challenge.");
    } finally {
      setIsLoading(false);
    }
  }, [workspaceId, challengeId]);

  useEffect(() => {
    void loadChallenge();
  }, [loadChallenge]);

  const handleSubmit = async () => {
    if (!code.trim() || !canEdit || isSubmitting) return;
    setIsSubmitting(true);
    setSubmitError(null);
    try {
      const submission = await submitChallengeCode(workspaceId, challengeId, {
        code,
        ...generationConfig,
      });
      setChallenge((current) =>
        current ? { ...current, latestSubmission: submission } : current,
      );
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Could not submit your code.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const latest = challenge?.latestSubmission ?? null;
  const review = latest?.reviewStatus === "completed" ? latest.review : null;

  return (
    <Surface
      variant="base"
      radius="card"
      className="space-y-4 border-challenge-border bg-challenge-bg p-4"
      data-testid="code-challenge-card"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex size-7 items-center justify-center rounded-lg border border-challenge-border bg-surface text-challenge">
          <Code2 aria-hidden="true" className="size-4" />
        </span>
        <Badge
          variant="outline"
          className="border-challenge-border bg-surface/70 text-challenge"
        >
          Code challenge
        </Badge>
        {challenge?.language && (
          <Badge variant="mono">{languageLabel(challenge.language)}</Badge>
        )}
      </div>

      {isLoading && !challenge ? (
        <div role="status" aria-label="Loading code challenge" className="space-y-2">
          <Skeleton label="" aria-hidden="true" className="h-4 w-3/4" />
          <Skeleton label="" aria-hidden="true" className="h-4 w-full" />
          <Skeleton label="" aria-hidden="true" className="h-32 w-full" />
        </div>
      ) : loadError ? (
        <InlineFeedback
          tone="destructive"
          title="Could not load challenge"
          action={
            <Button variant="outline" size="sm" onClick={() => void loadChallenge()}>
              <RefreshCw aria-hidden="true" className="size-3.5" />
              Retry
            </Button>
          }
        >
          {loadError}
        </InlineFeedback>
      ) : challenge ? (
        <>
          <div className="space-y-1.5">
            <h3 className="text-sm font-semibold text-foreground">Problem statement</h3>
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-foreground">
              {challenge.problemStatement}
            </p>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor={`challenge-editor-${challenge.id}`}
              className="block text-xs font-semibold text-foreground"
            >
              {canEdit ? `Your solution (${languageLabel(challenge.language)})` : "Submitted solution"}
            </label>
            <Textarea
              id={`challenge-editor-${challenge.id}`}
              aria-label="Your solution"
              value={code}
              onChange={(event) => setCode(event.target.value)}
              readOnly={!canEdit}
              spellCheck={false}
              autoCapitalize="off"
              autoCorrect="off"
              placeholder={challenge.starterCode ? undefined : "Write your solution here..."}
              className="min-h-40 resize-y border-challenge-border bg-code-bg font-mono text-xs leading-relaxed text-code-foreground focus-visible:border-challenge"
            />
            {!canEdit && (
              <InlineFeedback tone="info">
                You have view-only access in this workspace, so code submissions are disabled.
              </InlineFeedback>
            )}
          </div>

          {canEdit && (
            <div className="flex items-center justify-end gap-2">
              <Button
                size="sm"
                onClick={() => void handleSubmit()}
                disabled={isSubmitting || !code.trim()}
              >
                {isSubmitting ? (
                  <Loader2 aria-hidden="true" className="size-3.5 animate-spin" />
                ) : (
                  <Code2 aria-hidden="true" className="size-3.5" />
                )}
                {isSubmitting ? "Reviewing..." : "Submit for review"}
              </Button>
            </div>
          )}

          {submitError && (
            <InlineFeedback tone="destructive" title="Submission failed">
              {submitError}
            </InlineFeedback>
          )}

          {latest && latest.reviewStatus === "completed" && review && (
            <Surface
              variant="base"
              radius="widget"
              className="space-y-3 border-challenge-border bg-surface p-3"
              aria-label="AI code review"
            >
              <div className="flex items-center gap-2">
                <CheckCircle2 aria-hidden="true" className="size-4 text-challenge" />
                <h3 className="text-sm font-semibold text-foreground">AI code review</h3>
              </div>
              <p className="text-sm leading-relaxed text-foreground">{review.summary}</p>
              {review.whatIsRight.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold text-foreground">What is right</h4>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-xs text-foreground-muted">
                    {review.whatIsRight.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
              {review.whatIsWrong.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold text-foreground">What is wrong</h4>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-xs text-foreground-muted">
                    {review.whatIsWrong.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
              {review.nextSteps.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold text-foreground">Next steps</h4>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-xs text-foreground-muted">
                    {review.nextSteps.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </Surface>
          )}

          {latest && latest.reviewStatus === "unavailable" && (
            <InlineFeedback
              tone="warning"
              title="AI review unavailable"
            >
              <span className="flex items-start gap-1.5">
                <TriangleAlert aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
                <span>
                  {latest.reviewError ||
                    "AI code review is unavailable right now. Your submission was saved."}
                </span>
              </span>
            </InlineFeedback>
          )}
        </>
      ) : null}
    </Surface>
  );
}

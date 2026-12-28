"use client";

import * as React from "react";
import type {
  AnalogyGenerationConfig,
  Comparison,
  ComparisonAttempt,
} from "@graphmind/shared";
import { GitCompare, RefreshCw, Send } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Modal, ModalBody, ModalFooter, ModalHeader } from "@/components/ui/modal";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import { fetchGraphSnapshot } from "@/lib/workspaceApi";
import {
  generateComparison,
  listComparisons,
  submitComparisonAttempt,
} from "@/lib/learningModesApi";

export interface ComparisonCandidate {
  id: string;
  content: string;
  role?: string;
  title?: string;
}

export interface ComparisonModalProps {
  isOpen: boolean;
  onClose: () => void;
  workspaceId: string;
  nodeId: string;
  sourcePreview?: string;
  candidates?: ComparisonCandidate[];
  generationConfig?: AnalogyGenerationConfig;
  canEdit?: boolean;
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong while contacting the server.";
}

function candidateLabel(candidate: ComparisonCandidate): string {
  const title = candidate.title?.trim();
  if (title) return title;
  const singleLine = candidate.content.replace(/\s+/g, " ").trim();
  return singleLine.length > 80 ? `${singleLine.slice(0, 80)}…` : singleLine || candidate.id;
}

function makeAttemptId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `attempt-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function pairMatches(comparison: Comparison, nodeA: string, nodeB: string): boolean {
  return (
    (comparison.nodeAId === nodeA && comparison.nodeBId === nodeB) ||
    (comparison.nodeAId === nodeB && comparison.nodeBId === nodeA)
  );
}

export function ComparisonModal({
  isOpen,
  onClose,
  workspaceId,
  nodeId,
  sourcePreview = "",
  candidates = [],
  generationConfig,
  canEdit = true,
}: ComparisonModalProps) {
  const [availableNodes, setAvailableNodes] = React.useState<ComparisonCandidate[]>([]);
  const [selectedSecondId, setSelectedSecondId] = React.useState<string | null>(null);
  const [savedComparisons, setSavedComparisons] = React.useState<Comparison[]>([]);
  const [comparison, setComparison] = React.useState<Comparison | null>(null);
  const [attempt, setAttempt] = React.useState<ComparisonAttempt | null>(null);
  const [answers, setAnswers] = React.useState<Record<string, string>>({});
  const [isLoading, setIsLoading] = React.useState(false);
  const [isGenerating, setIsGenerating] = React.useState(false);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [statusMessage, setStatusMessage] = React.useState<string | null>(null);

  const applyComparison = React.useCallback((next: Comparison) => {
    setComparison(next);
    const latest = next.latestAttempt ?? null;
    setAttempt(latest);
    if (latest) {
      setAnswers(latest.answers ?? {});
      setStatusMessage(
        `Showing attempt ${latest.attemptNumber}: ${latest.correctCount} / ${latest.totalCount} correct.`
      );
    } else {
      const blank: Record<string, string> = {};
      for (const exercise of next.exercises) blank[exercise.id] = "";
      setAnswers(blank);
      setStatusMessage(null);
    }
  }, []);

  React.useEffect(() => {
    if (!isOpen) {
      setAvailableNodes([]);
      setSelectedSecondId(null);
      setSavedComparisons([]);
      setComparison(null);
      setAttempt(null);
      setAnswers({});
      setError(null);
      setStatusMessage(null);
      return;
    }
    let cancelled = false;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      const fromProp = new Map<string, ComparisonCandidate>();
      for (const candidate of candidates) {
        if (candidate.id !== nodeId && candidate.content?.trim()) {
          fromProp.set(candidate.id, candidate);
        }
      }
      try {
        if (workspaceId) {
          const [saved, snapshot] = await Promise.all([
            listComparisons(workspaceId, nodeId).catch(() => []),
            fetchGraphSnapshot(workspaceId).catch(() => null),
          ]);
          if (cancelled) return;
          setSavedComparisons(saved);
          if (snapshot?.nodes) {
            for (const node of snapshot.nodes) {
              if (node.id !== nodeId && node.content?.trim()) {
                const title =
                  typeof node.metadata?.title === "string"
                    ? node.metadata.title
                    : undefined;
                fromProp.set(node.id, {
                  id: node.id,
                  content: node.content,
                  role: node.role,
                  title,
                });
              }
            }
          }
        }
      } catch (err) {
        if (!cancelled) setError(errorMessage(err));
      } finally {
        if (!cancelled) setIsLoading(false);
      }
      if (!cancelled) {
        setAvailableNodes(Array.from(fromProp.values()));
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
    // Candidate array identity changes each render in callers; key on serialized ids.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, workspaceId, nodeId, JSON.stringify(candidates.map((c) => c.id))]);

  const handleSelectSecond = (id: string) => {
    setSelectedSecondId(id);
    setError(null);
    const saved = savedComparisons.find((item) => pairMatches(item, nodeId, id));
    if (saved) {
      applyComparison(saved);
    } else {
      setComparison(null);
      setAttempt(null);
      setAnswers({});
      setStatusMessage(null);
    }
  };

  const handleGenerate = async () => {
    if (!canEdit || !selectedSecondId || isGenerating) return;
    setIsGenerating(true);
    setError(null);
    setStatusMessage("Building comparison…");
    try {
      const generated = await generateComparison(workspaceId, {
        nodeAId: nodeId,
        nodeBId: selectedSecondId,
        ...(generationConfig ?? {}),
      });
      setSavedComparisons((prev) => [generated, ...prev]);
      applyComparison(generated);
    } catch (err) {
      setError(errorMessage(err));
      setStatusMessage(null);
    } finally {
      setIsGenerating(false);
    }
  };

  const handleSubmit = async () => {
    if (!comparison || isSubmitting || !canEdit) return;
    setIsSubmitting(true);
    setError(null);
    try {
      const submitted = await submitComparisonAttempt(workspaceId, comparison.id, {
        attemptId: makeAttemptId(),
        answers,
      });
      setAttempt(submitted);
      setStatusMessage(
        `Attempt ${submitted.attemptNumber} submitted: ${submitted.correctCount} / ${submitted.totalCount} correct.`
      );
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setIsSubmitting(false);
    }
  };

  const selectedCandidate = availableNodes.find((node) => node.id === selectedSecondId);
  const resultByExercise = new Map(
    (attempt?.results ?? []).map((result) => [result.exerciseId, result])
  );

  return (
    <Modal isOpen={isOpen} onClose={onClose} size="4xl">
      <ModalHeader
        title="Concept Comparison Challenge"
        description="Compare two concepts side by side, then test the difference."
        icon={<GitCompare aria-hidden="true" className="size-4" />}
        onClose={onClose}
      />
      <ModalBody className="space-y-5">
        {error && (
          <InlineFeedback tone="destructive" title="Comparison failed">
            {error}
          </InlineFeedback>
        )}

        <div className="grid gap-3 md:grid-cols-2">
          <Surface variant="muted" radius="widget" className="p-3">
            <p className="text-2xs font-semibold uppercase tracking-wide text-foreground-muted">
              Concept A (this node)
            </p>
            <p className="mt-1 line-clamp-3 text-sm text-foreground">
              {sourcePreview.replace(/\s+/g, " ").trim() || "Current node"}
            </p>
          </Surface>
          <Surface variant="muted" radius="widget" className="p-3">
            <p className="text-2xs font-semibold uppercase tracking-wide text-foreground-muted">
              Concept B
            </p>
            <p className="mt-1 line-clamp-3 text-sm text-foreground">
              {selectedCandidate
                ? candidateLabel(selectedCandidate)
                : "Choose a second node below."}
            </p>
          </Surface>
        </div>

        <div className="space-y-2">
          <p id="comparison-second-node-label" className="text-xs font-medium text-foreground">
            Choose a second concept
          </p>
          {isLoading ? (
            <Skeleton className="h-16 w-full" label="Loading concepts" />
          ) : availableNodes.length === 0 ? (
            <p className="text-xs text-foreground-muted">
              No other nodes with content are available in this workspace.
            </p>
          ) : (
            <div
              role="group"
              aria-labelledby="comparison-second-node-label"
              className="grid max-h-44 gap-2 overflow-y-auto pr-1 sm:grid-cols-2"
            >
              {availableNodes.map((node) => {
                const selected = node.id === selectedSecondId;
                return (
                  <Button
                    key={node.id}
                    type="button"
                    variant={selected ? "secondary" : "outline"}
                    size="sm"
                    aria-pressed={selected}
                    className="h-auto min-h-9 justify-start whitespace-normal py-2 text-left"
                    onClick={() => handleSelectSecond(node.id)}
                  >
                    <span className="line-clamp-2 text-xs">{candidateLabel(node)}</span>
                  </Button>
                );
              })}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            onClick={handleGenerate}
            disabled={!canEdit || !selectedSecondId || isGenerating}
            loading={isGenerating}
            loadingLabel="Building comparison"
          >
            <GitCompare aria-hidden="true" className="size-3.5" />
            Compare these
          </Button>
          {comparison && canEdit && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleGenerate}
              disabled={isGenerating}
            >
              <RefreshCw aria-hidden="true" className="size-3" />
              Generate again
            </Button>
          )}
        </div>

        <div role="status" aria-live="polite" className="min-h-4 text-xs text-foreground-muted" data-testid="comparison-status">
          {statusMessage}
        </div>

        {comparison && (
          <div className="space-y-4">
            <Surface variant="base" radius="widget" className="overflow-hidden">
              <div className="border-b border-border bg-background-secondary px-4 py-3">
                <h3 className="text-sm font-semibold text-foreground">
                  {comparison.conceptA} vs {comparison.conceptB}
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-foreground-muted">
                  {comparison.summary}
                </p>
              </div>
              <div className="overflow-x-auto">
                <table aria-label="Concept comparison" className="w-full text-left text-xs">
                  <thead className="bg-background-secondary/60 text-foreground-muted">
                    <tr>
                      <th scope="col" className="px-4 py-2 font-medium">Dimension</th>
                      <th scope="col" className="px-4 py-2 font-medium">{comparison.conceptA}</th>
                      <th scope="col" className="px-4 py-2 font-medium">{comparison.conceptB}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {comparison.dimensions.map((dimension) => (
                      <tr key={dimension.label}>
                        <th scope="row" className="px-4 py-2 font-medium text-foreground">
                          {dimension.label}
                        </th>
                        <td className="px-4 py-2 text-foreground-muted">{dimension.conceptA}</td>
                        <td className="px-4 py-2 text-foreground-muted">{dimension.conceptB}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Surface>

            <div className="space-y-3">
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-semibold text-foreground">Fill in the blanks</h3>
                <Badge variant="secondary">{comparison.exercises.length} questions</Badge>
              </div>
              {comparison.exercises.map((exercise, index) => {
                const result = resultByExercise.get(exercise.id);
                const inputId = `comparison-answer-${exercise.id}`;
                return (
                  <Surface key={exercise.id} variant="muted" radius="widget" className="space-y-2 p-3">
                    <label htmlFor={inputId} className="block text-sm text-foreground">
                      <span className="mr-1.5 font-semibold">{index + 1}.</span>
                      {exercise.prompt}
                    </label>
                    {exercise.hint && (
                      <p id={`${inputId}-hint`} className="text-xs text-foreground-muted">
                        Hint: {exercise.hint}
                      </p>
                    )}
                    <Input
                      id={inputId}
                      value={answers[exercise.id] ?? ""}
                      aria-describedby={exercise.hint ? `${inputId}-hint` : undefined}
                      onChange={(event) =>
                        setAnswers((prev) => ({
                          ...prev,
                          [exercise.id]: event.target.value,
                        }))
                      }
                      placeholder="Type your answer"
                      disabled={!canEdit}
                    />
                    {result && (
                      <InlineFeedback
                        tone={result.correct ? "success" : "destructive"}
                        title={result.correct ? "Correct" : "Not quite"}
                      >
                        <p>
                          Accepted answers: {result.correctAnswers.join(" / ")}
                        </p>
                        <p>{result.explanation}</p>
                      </InlineFeedback>
                    )}
                  </Surface>
                );
              })}
              {canEdit && (
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    onClick={handleSubmit}
                    loading={isSubmitting}
                    loadingLabel="Submitting answers"
                  >
                    <Send aria-hidden="true" className="size-3.5" />
                    {attempt ? "Submit new attempt" : "Submit answers"}
                  </Button>
                </div>
              )}
            </div>
          </div>
        )}
      </ModalBody>
      <ModalFooter>
        <Button variant="ghost" size="sm" onClick={onClose}>
          Close
        </Button>
      </ModalFooter>
    </Modal>
  );
}

"use client";

import React, { useMemo, useState } from "react";
import { CheckCircle2, XCircle, Sparkles, Check, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  createWorkspaceConcept,
  updateWorkspaceConcept,
} from "@/lib/workspaceApi";
import { recordLearningActivity } from "@/lib/learningStatsApi";

export type QuizCardFormat =
  | "multiple_choice"
  | "true_false"
  | "fill_in_blank"
  | "open_ended";

export interface QuizOption {
  id: string;
  text: string;
  isCorrect?: boolean;
}

export interface QuizItem {
  concept?: string;
  format?: QuizCardFormat;
  question: string;
  options?: QuizOption[];
  explanation?: string;
  answer?: string;
  correctAnswer?: string;
  acceptedAnswers?: string[];
  feedback?: string;
  userAnswer?: string;
  isCorrect?: boolean;
  id?: string;
}

interface SingleQuizCardProps {
  item: QuizItem;
  questionIndex?: number;
  totalQuestions?: number;
  workspaceId?: string;
}

const BLANK_ANSWER_PATTERN = /(_{2,}|\[\s*blank\s*\])/i;

function normalizeLocalAnswer(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/^["'`]+|["'`]+$/g, "")
    .replace(/[.,;:!?]+$/g, "")
    .trim();
}

export function gradeOpenEndedLocally(
  answer: string,
  reference: string
): { correct: boolean; feedback: string } {
  const normalizedAnswer = normalizeLocalAnswer(answer);
  const normalizedReference = normalizeLocalAnswer(reference);
  if (!normalizedAnswer) {
    return { correct: false, feedback: "No answer was submitted." };
  }
  if (normalizedAnswer === normalizedReference) {
    return { correct: true, feedback: "Your explanation matches the key idea." };
  }
  const stopwords = new Set([
    "the", "a", "an", "and", "or", "but", "if", "then", "so", "to", "of", "in",
    "on", "at", "by", "for", "from", "with", "as", "is", "are", "was", "were",
    "be", "been", "being", "that", "this", "these", "those", "it", "its", "can",
    "could", "should", "would", "will", "does", "do", "did", "has", "have", "had",
    "not", "no", "yes", "into", "about", "than", "when", "where", "which", "who",
    "how", "why", "use", "uses", "used", "using", "via",
  ]);
  const tokenize = (value: string) =>
    Array.from(
      new Set(
        value
          .toLowerCase()
          .match(/[a-z0-9][a-z0-9_-]{1,}/g)
          ?.filter((token) => token.length >= 2 && !stopwords.has(token)) ?? []
      )
    );
  const referenceTokens = tokenize(normalizedReference);
  const answerTokens = tokenize(normalizedAnswer);
  if (referenceTokens.length === 0) {
    return { correct: false, feedback: "Review the model answer for the key idea." };
  }
  const overlap = answerTokens.filter((token) =>
    referenceTokens.includes(token)
  ).length;
  const ratio = overlap / referenceTokens.length;
  if (ratio >= 0.4 && answerTokens.length >= 2) {
    return {
      correct: true,
      feedback: "Your explanation captures the key points from the source.",
    };
  }
  return {
    correct: false,
    feedback:
      "Your explanation is missing key ideas from the source. Review the model answer and try again.",
  };
}

function inferFormat(item: QuizItem): QuizCardFormat {
  if (item.format) return item.format;
  if (item.options && item.options.length > 0) {
    const ids = item.options.map((option) => option.id.toLowerCase());
    const texts = item.options.map((option) => option.text.toLowerCase());
    if (
      item.options.length === 2 &&
      ids.every((id) => id === "true" || id === "false") &&
      texts.every((text) => text === "true" || text === "false" || text === "yes" || text === "no")
    ) {
      return "true_false";
    }
    const expected = item.answer ?? item.correctAnswer;
    if (
      item.options.length === 0 ||
      (typeof expected === "string" && /^(true|false)$/i.test(expected) && item.options.length === 2)
    ) {
      return "true_false";
    }
    return "multiple_choice";
  }
  const expected = item.answer ?? item.correctAnswer;
  if (typeof expected === "string" && /^(true|false)$/i.test(expected)) {
    return "true_false";
  }
  if (BLANK_ANSWER_PATTERN.test(item.question)) {
    return "fill_in_blank";
  }
  return "open_ended";
}

function SingleQuizCard({
  item,
  questionIndex,
  totalQuestions,
  workspaceId,
}: SingleQuizCardProps) {
  const format = inferFormat(item);
  const [selectedOptionId, setSelectedOptionId] = useState<string | null>(null);
  const [textAnswer, setTextAnswer] = useState("");
  const [isAnswered, setIsAnswered] = useState(false);
  const [isCorrect, setIsCorrect] = useState(false);
  const [openFeedback, setOpenFeedback] = useState<string | undefined>(undefined);
  const [isUpdatingProfile, setIsUpdatingProfile] = useState(false);
  const [profileUpdated, setProfileUpdated] = useState<boolean | null>(null);
  const [hasRecordedAttempt, setHasRecordedAttempt] = useState(false);

  const resolvedOptions = useMemo<QuizOption[]>(() => {
    if (format === "multiple_choice") {
      return item.options ?? [];
    }
    if (format === "true_false") {
      if (item.options && item.options.length > 0) {
        return item.options;
      }
      return [
        { id: "true", text: "True" },
        { id: "false", text: "False" },
      ];
    }
    return [];
  }, [format, item.options]);

  const expectedAnswer = useMemo(() => {
    const raw = (item.correctAnswer ?? item.answer ?? "").trim();
    if (format !== "true_false") return raw;
    if (/^(true|yes)$/i.test(raw)) return "true";
    if (/^(false|no)$/i.test(raw)) return "false";
    const marked = resolvedOptions.find((option) => option.isCorrect);
    if (marked) {
      if (/^(true|yes)$/i.test(marked.id) || /^(true|yes)$/i.test(marked.text)) return "true";
      if (/^(false|no)$/i.test(marked.id) || /^(false|no)$/i.test(marked.text)) return "false";
    }
    return raw.toLowerCase();
  }, [format, item.answer, item.correctAnswer, resolvedOptions]);

  const recordResult = async (correct: boolean) => {
    if (hasRecordedAttempt) return;
    setHasRecordedAttempt(true);
    if (!workspaceId || !item.concept) return;
    try {
      setIsUpdatingProfile(true);
      const conceptRecord = await createWorkspaceConcept(workspaceId, {
        name: item.concept.trim(),
        masteryLevel: "explored",
      });
      if (conceptRecord?.id) {
        await updateWorkspaceConcept(workspaceId, conceptRecord.id, {
          quizResult: correct,
        });
        setProfileUpdated(true);
        if (typeof window !== "undefined") {
          window.dispatchEvent(
            new CustomEvent("concept-mastery-updated", {
              detail: {
                concept: item.concept,
                isCorrect: correct,
                workspaceId,
              },
            })
          );
        }
      }
    } catch (err) {
      console.warn("Error updating knowledge profile from quiz:", err);
    } finally {
      setIsUpdatingProfile(false);
    }
  };

  const finishAnswer = (correct: boolean, feedback?: string) => {
    setIsCorrect(correct);
    setIsAnswered(true);
    setOpenFeedback(feedback);
    void recordResult(correct);
  };

  const handleSelect = (optionId: string) => {
    if (isAnswered) return;
    setSelectedOptionId(optionId);
    const chosen = resolvedOptions.find((option) => option.id === optionId);
    let correct = chosen?.isCorrect ?? false;
    if (format === "true_false") {
      const normalized = optionId.trim().toLowerCase();
      const chosenText = (chosen?.text ?? "").trim().toLowerCase();
      const chosenBool = /^(true|yes)$/i.test(normalized) || /^(true|yes)$/i.test(chosenText)
        ? "true"
        : "false";
      correct = chosen?.isCorrect ?? chosenBool === expectedAnswer;
    }
    if (workspaceId) {
      const subject = (item.concept?.trim() || item.question.trim()).slice(0, 128);
      void recordLearningActivity(workspaceId, {
        eventType: "quiz_completed",
        subjectId: subject,
        metadata: { correct },
      }).catch((err) => {
        console.warn("Error recording quiz completion:", err);
      });
    }
    finishAnswer(correct);
  };

  const handleSubmitText = (e?: React.FormEvent) => {
    e?.preventDefault();
    if (isAnswered) return;
    const trimmed = textAnswer.trim();
    if (!trimmed) return;
    if (format === "fill_in_blank") {
      const acceptable = [
        expectedAnswer,
        ...(item.acceptedAnswers ?? []),
      ]
        .map(normalizeLocalAnswer)
        .filter(Boolean);
      const normalized = normalizeLocalAnswer(trimmed);
      const correct =
        acceptable.includes(normalized) ||
        acceptable.some((candidate) =>
          candidate.length >= 4
            ? new RegExp(`\\b${candidate.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`).test(normalized)
            : candidate === normalized
        );
      finishAnswer(correct);
      return;
    }
    const reference = item.correctAnswer ?? item.answer ?? item.explanation ?? "";
    const graded = gradeOpenEndedLocally(trimmed, reference);
    finishAnswer(graded.correct, item.feedback ?? graded.feedback);
  };

  const handleRetry = () => {
    if (format !== "fill_in_blank" && format !== "open_ended") return;
    setIsAnswered(false);
    setIsCorrect(false);
    setOpenFeedback(undefined);
    setSelectedOptionId(null);
    setTextAnswer("");
  };

  const canRetry = isAnswered && !isCorrect && (format === "fill_in_blank" || format === "open_ended");

  const modelAnswer =
    format === "fill_in_blank"
      ? expectedAnswer
      : format === "open_ended"
      ? item.correctAnswer ?? item.answer
      : undefined;

  return (
    <div className="rounded-2xl border border-border bg-surface p-4 sm:p-5 my-4 shadow-2xs transition-all">
      {/* Quiz Card Header */}
      <div className="flex items-center justify-between gap-2 mb-3">
        <div className="flex items-center space-x-2 min-w-0">
          <Badge variant="secondary" className="gap-1.5 py-0.5">
            <Sparkles className="w-3 h-3 text-foreground" />
            <span>Interactive Quiz</span>
          </Badge>
          {item.concept && (
            <Badge variant="outline" className="text-2xs font-medium text-foreground-muted truncate max-w-[200px]">
              {item.concept}
            </Badge>
          )}
        </div>

        {totalQuestions && totalQuestions > 1 && questionIndex !== undefined && (
          <span className="text-2xs font-medium text-foreground-muted">
            {questionIndex + 1} of {totalQuestions}
          </span>
        )}
      </div>

      {/* Question Prompt */}
      <h4 className="text-sm font-semibold text-foreground mb-3.5 leading-relaxed">
        {item.question}
      </h4>

      {format === "multiple_choice" || format === "true_false" ? (
        <div
          className="space-y-2 mb-3"
          role="group"
          aria-label={format === "true_false" ? "True or false options" : "Answer options"}
        >
          {resolvedOptions.map((opt, idx) => {
            const letter = format === "true_false" ? opt.text : opt.id || String.fromCharCode(65 + idx);
            const isSelected = selectedOptionId === opt.id;
            const isThisOptionCorrect =
              format === "true_false"
                ? (/^(true|yes)$/i.test(opt.id) || /^(true|yes)$/i.test(opt.text)
                    ? "true"
                    : "false") === expectedAnswer
                : opt.isCorrect ?? false;

            let btnStyles =
              "border-border bg-surface hover:border-border-strong hover:bg-surface-hover text-foreground";

            if (isAnswered) {
              if (isSelected) {
                btnStyles = isCorrect
                  ? "border-foreground bg-surface-hover text-foreground ring-1 ring-foreground/30 font-medium"
                  : "border-destructive bg-destructive/10 text-foreground ring-1 ring-destructive/30";
              } else if (isThisOptionCorrect) {
                btnStyles = "border-foreground/50 bg-surface-hover/70 text-foreground font-medium";
              } else {
                btnStyles = "border-border-subtle bg-surface/30 text-foreground-muted opacity-50";
              }
            }

            return (
              <Button
                key={opt.id || idx}
                type="button"
                variant="outline"
                disabled={isAnswered}
                onClick={() => handleSelect(opt.id)}
                className={`w-full flex items-start justify-start text-left p-3 h-auto rounded-xl border text-xs transition-all duration-150 cursor-pointer disabled:cursor-default whitespace-normal font-normal shadow-none ${btnStyles}`}
              >
                <div
                  className={`w-5 h-5 rounded-md flex items-center justify-center font-bold text-2xs shrink-0 mr-3 mt-0.5 transition-colors ${
                    isAnswered && isSelected
                      ? isCorrect
                        ? "bg-foreground text-background"
                        : "bg-destructive text-destructive-foreground"
                      : isAnswered && isThisOptionCorrect
                      ? "bg-foreground/20 text-foreground"
                      : "bg-surface-hover text-foreground-muted"
                  }`}
                >
                  {isAnswered && isSelected ? (
                    isCorrect ? (
                      <Check className="w-3.5 h-3.5 stroke-[2.5]" />
                    ) : (
                      <XCircle className="w-3.5 h-3.5 stroke-[2.5]" />
                    )
                  ) : (
                    letter
                  )}
                </div>
                <span className="flex-1 leading-relaxed">{opt.text}</span>
              </Button>
            );
          })}
        </div>
      ) : format === "fill_in_blank" ? (
        <form onSubmit={handleSubmitText} className="space-y-2 mb-3">
          <label
            htmlFor={`quiz-fill-${questionIndex ?? "single"}`}
            className="block text-xs font-medium text-foreground-muted"
          >
            Your answer
          </label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <Input
              id={`quiz-fill-${questionIndex ?? "single"}`}
              value={textAnswer}
              onChange={(event) => setTextAnswer(event.target.value)}
              disabled={isAnswered}
              placeholder="Type the missing term…"
              aria-label="Fill in the blank answer"
            />
            {!isAnswered && (
              <Button type="submit" size="sm" disabled={!textAnswer.trim()}>
                Check answer
              </Button>
            )}
          </div>
        </form>
      ) : (
        <form onSubmit={handleSubmitText} className="space-y-2 mb-3">
          <label
            htmlFor={`quiz-open-${questionIndex ?? "single"}`}
            className="block text-xs font-medium text-foreground-muted"
          >
            Your explanation
          </label>
          <Textarea
            id={`quiz-open-${questionIndex ?? "single"}`}
            value={textAnswer}
            onChange={(event) => setTextAnswer(event.target.value)}
            disabled={isAnswered}
            placeholder="Explain in your own words…"
            aria-label="Open-ended answer"
            className="text-sm"
          />
          {!isAnswered && (
            <div className="flex justify-end">
              <Button type="submit" size="sm" disabled={!textAnswer.trim()}>
                Submit answer
              </Button>
            </div>
          )}
        </form>
      )}

      {/* Post-Answer Explanation & Feedback */}
      {isAnswered && (
        <div className="pt-2 animate-in fade-in-50 duration-200">
          <div
            className={`p-3 rounded-xl border text-xs leading-relaxed space-y-1.5 ${
              isCorrect
                ? "bg-surface-hover border-border text-foreground"
                : "bg-surface border-border text-foreground"
            }`}
            role="status"
          >
            <div className="flex items-center space-x-1.5 font-semibold">
              {isCorrect ? (
                <>
                  <CheckCircle2 className="w-4 h-4 text-foreground shrink-0" />
                  <span className="text-foreground">Correct! Great retention.</span>
                </>
              ) : (
                <>
                  <XCircle className="w-4 h-4 text-destructive shrink-0" />
                  <span className="text-foreground">Review explanation:</span>
                </>
              )}
            </div>

            {item.explanation && (
              <p className="text-xs opacity-90 text-foreground-muted">{item.explanation}</p>
            )}

            {!isCorrect && modelAnswer && (
              <p className="text-xs text-foreground-muted">
                <span className="font-semibold text-foreground">Model answer:</span>{" "}
                {modelAnswer}
              </p>
            )}

            {(openFeedback ?? item.feedback) && (
              <p className="text-xs text-foreground-muted">
                <span className="font-semibold text-foreground">Feedback:</span>{" "}
                {openFeedback ?? item.feedback}
              </p>
            )}

            {canRetry && (
              <div className="pt-1">
                <Button type="button" variant="outline" size="xs" onClick={handleRetry}>
                  <RotateCcw aria-hidden="true" className="size-3" />
                  Try again
                </Button>
              </div>
            )}

            {/* Profile update confirmation */}
            {workspaceId && item.concept && (
              <div className="flex items-center space-x-1 text-2xs pt-1 font-medium text-foreground-muted">
                <Sparkles className="w-3 h-3 text-foreground" />
                <span>
                  {isUpdatingProfile
                    ? "Updating Knowledge Profile..."
                    : profileUpdated
                    ? `Knowledge profile updated: ${item.concept} (${
                        isCorrect ? "+Confidence" : "Recorded for review"
                      })`
                    : "Concept recorded in Knowledge Profile"}
                </span>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export function QuizCard({
  rawCode,
  workspaceId,
}: {
  rawCode: string;
  workspaceId?: string;
}) {
  let parsed: QuizItem | QuizItem[] | null = null;

  try {
    const cleaned = rawCode.trim();
    parsed = JSON.parse(cleaned);
  } catch {
    // If not JSON, render fallback block
    return (
      <div className="my-3 p-3 rounded-xl bg-surface border border-border text-xs text-foreground font-mono">
        {rawCode}
      </div>
    );
  }

  if (!parsed) return null;

  const items: QuizItem[] = Array.isArray(parsed) ? parsed : [parsed];

  return (
    <div className="w-full space-y-3">
      {items.map((item, idx) => (
        <SingleQuizCard
          key={idx}
          item={item}
          questionIndex={idx}
          totalQuestions={items.length}
          workspaceId={workspaceId}
        />
      ))}
    </div>
  );
}

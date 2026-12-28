import { apiClient } from "./apiClient";

export type QuizFormat =
  | "multiple_choice"
  | "true_false"
  | "fill_in_blank"
  | "open_ended";

export interface QuizOption {
  id: string;
  text: string;
}

export interface QuizQuestion {
  id: string;
  format: QuizFormat;
  question: string;
  options: QuizOption[];
  concept?: string | null;
}

export interface QuizResultItem {
  questionId: string;
  question: string;
  format: QuizFormat;
  concept?: string | null;
  userAnswer: string;
  isCorrect: boolean;
  correctAnswer: string;
  explanation?: string | null;
  feedback?: string | null;
}

export interface QuizSession {
  id: string;
  workspaceId: string;
  nodeId: string;
  concept: string;
  status: "in_progress" | "completed";
  totalQuestions: number;
  correctCount: number;
  score: number;
  createdAt: string;
  updatedAt: string;
  completedAt?: string | null;
  questions: QuizQuestion[];
  results?: QuizResultItem[] | null;
}

export interface QuizGenerationConfig {
  provider?: string;
  model?: string;
  apiKey?: string;
  baseUrl?: string;
}

export interface QuizGenerateInput extends QuizGenerationConfig {
  nodeId: string;
  count?: number;
  formats?: QuizFormat[];
}

export interface QuizAnswerInput {
  questionId: string;
  answer: string;
}

export interface QuizSubmitInput extends QuizGenerationConfig {
  answers: QuizAnswerInput[];
}

const basePath = (workspaceId: string) =>
  "/workspaces/" + encodeURIComponent(workspaceId) + "/quiz";

export const generateQuickQuiz = (
  workspaceId: string,
  input: QuizGenerateInput
) => apiClient.post<QuizSession>(`${basePath(workspaceId)}/generate`, input);

export const getQuickQuiz = (workspaceId: string, quizId: string) =>
  apiClient.get<QuizSession>(
    `${basePath(workspaceId)}/${encodeURIComponent(quizId)}`
  );

export const submitQuickQuiz = (
  workspaceId: string,
  quizId: string,
  input: QuizSubmitInput
) =>
  apiClient.post<QuizSession>(
    `${basePath(workspaceId)}/${encodeURIComponent(quizId)}/submit`,
    input
  );

export const QUIZ_FORMAT_LABELS: Record<QuizFormat, string> = {
  multiple_choice: "Multiple choice",
  true_false: "True or false",
  fill_in_blank: "Fill in the blank",
  open_ended: "Open-ended",
};

export function quizFormatLabel(format: QuizFormat): string {
  return QUIZ_FORMAT_LABELS[format] ?? "Question";
}

/**
 * @/lib/onboardingApi.ts — Authenticated onboarding and career-template API.
 *
 * All routes are self-scoped to the signed-in account via HttpOnly cookies
 * handled by the shared `apiFetch` client.
 */
import { apiFetch } from "./apiClient";
import type { JobSnapshot } from "./roadmapTypes";

export type OnboardingLevel = "beginner" | "intermediate" | "advanced";
export type MinutesPerDay = 15 | 30 | 60;
export type OnboardingStatus =
  | "not_started"
  | "in_progress"
  | "completed"
  | "skipped";

export interface CareerTemplateTopic {
  id: string;
  title: string;
  phaseId: string;
  summary: string;
  prerequisites: string[];
  estimatedMinutes: number;
}

export interface CareerTemplatePhase {
  id: string;
  title: string;
  summary: string;
  topicIds: string[];
}

export interface CareerTemplate {
  id: string;
  title: string;
  summary: string;
  outcome: string;
  category: string;
  phases: CareerTemplatePhase[];
  topics: CareerTemplateTopic[];
}

export interface OnboardingState {
  needsOnboarding: boolean;
  status: OnboardingStatus;
  goal: string | null;
  level: OnboardingLevel | null;
  minutesPerDay: MinutesPerDay | null;
  careerTemplateId: string | null;
  roadmapJobId: string | null;
  workspaceId: string | null;
  job?: JobSnapshot | null;
}

export interface OnboardingSubmission {
  goal: string;
  level: OnboardingLevel;
  minutesPerDay: MinutesPerDay;
  careerTemplateId: string | null;
}

export interface TemplateRoadmapSubmission {
  level: OnboardingLevel;
  minutesPerDay: MinutesPerDay;
  goal?: string | null;
}

const templatePath = (id: string) =>
  `/career-templates/${encodeURIComponent(id)}`;

export const listCareerTemplates = (signal?: AbortSignal) =>
  apiFetch<CareerTemplate[]>("/career-templates", { signal });

export const getCareerTemplate = (id: string, signal?: AbortSignal) =>
  apiFetch<CareerTemplate>(templatePath(id), { signal });

export const createRoadmapFromTemplate = (
  templateId: string,
  body: TemplateRoadmapSubmission,
  key: string,
) =>
  apiFetch<JobSnapshot>(`${templatePath(templateId)}/roadmap`, {
    method: "POST",
    headers: { "Idempotency-Key": key },
    body: JSON.stringify(body),
  });

export const getOnboardingState = (signal?: AbortSignal) =>
  apiFetch<OnboardingState>("/onboarding", { signal });

export const submitOnboarding = (body: OnboardingSubmission, key: string) =>
  apiFetch<OnboardingState>("/onboarding", {
    method: "POST",
    headers: { "Idempotency-Key": key },
    body: JSON.stringify(body),
  });

export const skipOnboarding = () =>
  apiFetch<OnboardingState>("/onboarding/skip", { method: "POST" });

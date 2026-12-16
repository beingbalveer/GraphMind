/**
 * @/lib/onboarding.ts — Pure validation and mapping for the 3-question
 * goal-setting flow and career-template generation requests.
 *
 * Bounds mirror the backend schemas so client feedback matches the API.
 */
import type {
  CareerTemplate,
  MinutesPerDay,
  OnboardingLevel,
  TemplateRoadmapSubmission,
} from "./onboardingApi";

export const ONBOARDING_GOAL_MIN_LENGTH = 10;
export const ONBOARDING_GOAL_MAX_LENGTH = 8000;

export const ONBOARDING_LEVEL_OPTIONS: Array<{
  value: OnboardingLevel;
  label: string;
}> = [
  { value: "beginner", label: "Beginner" },
  { value: "intermediate", label: "Intermediate" },
  { value: "advanced", label: "Advanced" },
];

export const ONBOARDING_MINUTES_OPTIONS: Array<{
  value: MinutesPerDay;
  label: string;
  description: string;
}> = [
  { value: 15, label: "15 min", description: "About 2 hours per week" },
  { value: 30, label: "30 min", description: "About 3.5 hours per week" },
  { value: 60, label: "60 min", description: "About 7 hours per week" },
];

/**
 * The existing roadmap request contract requires half-hour weekly capacity
 * increments, so exact minutes/day map to 2.0 / 3.5 / 7.0 hours per week.
 * The exact minutes-per-day answer is persisted separately by the server.
 */
export const MINUTES_PER_DAY_TO_HOURS_PER_WEEK: Record<MinutesPerDay, number> =
  {
    15: 2,
    30: 3.5,
    60: 7,
  };

export interface OnboardingAnswers {
  goal: string;
  level: OnboardingLevel;
  minutesPerDay: MinutesPerDay;
  careerTemplateId: string | null;
}

export interface OnboardingErrors {
  goal?: string;
  level?: string;
  minutesPerDay?: string;
}

export interface OnboardingValidation {
  valid: boolean;
  errors: OnboardingErrors;
}

export function createOnboardingAnswers(
  initial?: Partial<OnboardingAnswers> | null,
): OnboardingAnswers {
  return {
    goal: initial?.goal ?? "",
    level: initial?.level ?? "beginner",
    minutesPerDay: initial?.minutesPerDay ?? 30,
    careerTemplateId: initial?.careerTemplateId ?? null,
  };
}

export function validateOnboardingAnswers(
  answers: OnboardingAnswers,
): OnboardingValidation {
  const errors: OnboardingErrors = {};
  const goal = answers.goal.trim();
  if (goal.length > ONBOARDING_GOAL_MAX_LENGTH) {
    errors.goal = `Keep your goal within ${ONBOARDING_GOAL_MAX_LENGTH} characters.`;
  } else if (!goal && !answers.careerTemplateId) {
    errors.goal =
      "Describe what you want to learn in at least 10 characters, or pick a career template.";
  } else if (goal && goal.length < ONBOARDING_GOAL_MIN_LENGTH) {
    errors.goal = `Describe your goal in at least ${ONBOARDING_GOAL_MIN_LENGTH} characters.`;
  }
  if (!ONBOARDING_LEVEL_OPTIONS.some((option) => option.value === answers.level)) {
    errors.level = "Choose your current level.";
  }
  if (
    !ONBOARDING_MINUTES_OPTIONS.some(
      (option) => option.value === answers.minutesPerDay,
    )
  ) {
    errors.minutesPerDay = "Choose how much time you can study each day.";
  }
  return { valid: Object.keys(errors).length === 0, errors };
}

export function buildOnboardingSubmission(answers: OnboardingAnswers) {
  return {
    goal: answers.goal.trim(),
    level: answers.level,
    minutesPerDay: answers.minutesPerDay,
    careerTemplateId: answers.careerTemplateId,
  };
}

export function onboardingFingerprint(answers: OnboardingAnswers): string {
  return JSON.stringify({
    goal: answers.goal.trim(),
    level: answers.level,
    minutesPerDay: answers.minutesPerDay,
    careerTemplateId: answers.careerTemplateId,
  });
}

export function minutesPerDayToHoursPerWeek(minutes: MinutesPerDay): number {
  return MINUTES_PER_DAY_TO_HOURS_PER_WEEK[minutes];
}

export function templateGoalSuggestion(template: CareerTemplate): string {
  return template.outcome;
}

export function validateTemplateGoal(
  goal: string,
  allowEmpty = true,
): string | undefined {
  const trimmed = goal.trim();
  if (!trimmed) {
    return allowEmpty ? undefined : "Describe your goal in at least 10 characters.";
  }
  if (trimmed.length < ONBOARDING_GOAL_MIN_LENGTH) {
    return `Describe your goal in at least ${ONBOARDING_GOAL_MIN_LENGTH} characters.`;
  }
  if (trimmed.length > ONBOARDING_GOAL_MAX_LENGTH) {
    return `Keep your goal within ${ONBOARDING_GOAL_MAX_LENGTH} characters.`;
  }
  return undefined;
}

export function buildTemplateRoadmapSubmission(input: {
  level: OnboardingLevel;
  minutesPerDay: MinutesPerDay;
  goal?: string;
}): TemplateRoadmapSubmission {
  const goal = input.goal?.trim();
  return {
    level: input.level,
    minutesPerDay: input.minutesPerDay,
    ...(goal ? { goal } : {}),
  };
}

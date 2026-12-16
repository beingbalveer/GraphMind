import { describe, expect, it } from "vitest";
import {
  MINUTES_PER_DAY_TO_HOURS_PER_WEEK,
  ONBOARDING_GOAL_MIN_LENGTH,
  buildOnboardingSubmission,
  buildTemplateRoadmapSubmission,
  createOnboardingAnswers,
  minutesPerDayToHoursPerWeek,
  onboardingFingerprint,
  templateGoalSuggestion,
  validateOnboardingAnswers,
  validateTemplateGoal,
  type OnboardingAnswers,
} from "../onboarding";
import {
  buildCareerTemplatesUrl,
  buildDashboardUrl,
  buildOnboardingUrl,
} from "../urls";
import { requestFingerprint } from "../studioGeneration";
import type { CareerTemplate } from "../onboardingApi";

function answers(overrides: Partial<OnboardingAnswers> = {}): OnboardingAnswers {
  return {
    goal: "Learn backend engineering with Python",
    level: "intermediate",
    minutesPerDay: 30,
    careerTemplateId: null,
    ...overrides,
  };
}

const sampleTemplate: CareerTemplate = {
  id: "backend-engineer",
  title: "Backend Engineer",
  summary: "Build APIs",
  outcome: "Design and ship backend services",
  category: "engineering",
  phases: [
    {
      id: "phase-1",
      title: "Foundations",
      summary: "Basics",
      topicIds: ["python-basics"],
    },
  ],
  topics: [
    {
      id: "python-basics",
      title: "Python Basics",
      phaseId: "phase-1",
      summary: "Core Python",
      prerequisites: [],
      estimatedMinutes: 60,
    },
  ],
};

describe("onboarding validation and mapping", () => {
  it("validates the three answers and mirrors server bounds", () => {
    expect(validateOnboardingAnswers(answers()).valid).toBe(true);
    const short = validateOnboardingAnswers(answers({ goal: "short" }));
    expect(short.valid).toBe(false);
    expect(short.errors.goal).toContain(String(ONBOARDING_GOAL_MIN_LENGTH));
    const empty = validateOnboardingAnswers(answers({ goal: "   " }));
    expect(empty.errors.goal).toBeDefined();
    expect(
      validateOnboardingAnswers(
        answers({ goal: "", careerTemplateId: "backend-engineer" }),
      ).valid,
    ).toBe(true);
  });

  it("maps 15/30/60 minutes per day onto allowed half-hour weekly capacity", () => {
    expect(MINUTES_PER_DAY_TO_HOURS_PER_WEEK).toEqual({
      15: 2,
      30: 3.5,
      60: 7,
    });
    expect(minutesPerDayToHoursPerWeek(15)).toBe(2);
    expect(minutesPerDayToHoursPerWeek(30)).toBe(3.5);
    expect(minutesPerDayToHoursPerWeek(60)).toBe(7);
    for (const hours of [2, 3.5, 7]) {
      expect(Number.isInteger(hours * 2)).toBe(true);
    }
  });

  it("builds a trimmed, stable onboarding submission and fingerprint", () => {
    const input = answers({
      goal: "  Learn backend engineering with Python  ",
      careerTemplateId: "backend-engineer",
    });
    expect(buildOnboardingSubmission(input)).toEqual({
      goal: "Learn backend engineering with Python",
      level: "intermediate",
      minutesPerDay: 30,
      careerTemplateId: "backend-engineer",
    });
    expect(onboardingFingerprint(input)).toBe(
      onboardingFingerprint(answers({ careerTemplateId: "backend-engineer", goal: "  Learn backend engineering with Python  " })),
    );
    expect(onboardingFingerprint(input)).not.toBe(
      onboardingFingerprint({ ...input, minutesPerDay: 60 }),
    );
  });

  it("creates defaults and validates optional template goals", () => {
    expect(createOnboardingAnswers()).toEqual({
      goal: "",
      level: "beginner",
      minutesPerDay: 30,
      careerTemplateId: null,
    });
    expect(validateTemplateGoal("")).toBeUndefined();
    expect(validateTemplateGoal("short")).toContain("at least 10");
    expect(validateTemplateGoal("A complete backend engineering goal")).toBeUndefined();
    expect(
      buildTemplateRoadmapSubmission({
        level: "advanced",
        minutesPerDay: 60,
        goal: "  Become a backend engineer  ",
      }),
    ).toEqual({
      level: "advanced",
      minutesPerDay: 60,
      goal: "Become a backend engineer",
    });
    expect(
      buildTemplateRoadmapSubmission({ level: "beginner", minutesPerDay: 15, goal: "  " }),
    ).toEqual({ level: "beginner", minutesPerDay: 15 });
    expect(templateGoalSuggestion(sampleTemplate)).toBe(sampleTemplate.outcome);
  });
});

describe("onboarding URL helpers and generation fingerprint", () => {
  it("uses canonical onboarding, dashboard, and templates URLs", () => {
    expect(buildDashboardUrl()).toBe("/");
    expect(buildOnboardingUrl()).toBe("/onboarding");
    expect(buildCareerTemplatesUrl()).toBe("/templates");
    expect(buildCareerTemplatesUrl("ai-engineer")).toBe(
      "/templates?template=ai-engineer",
    );
    expect(buildCareerTemplatesUrl("a b")).toBe("/templates?template=a%20b");
  });

  it("includes career template provenance in the generation request fingerprint", () => {
    const base = { prompt: "Learn backend engineering" };
    expect(requestFingerprint({ ...base, careerTemplateId: "backend-engineer" })).not.toBe(
      requestFingerprint({ ...base, careerTemplateId: "ai-engineer" }),
    );
    expect(requestFingerprint({ ...base, careerTemplateId: "backend-engineer" })).not.toBe(
      requestFingerprint(base),
    );
  });
});

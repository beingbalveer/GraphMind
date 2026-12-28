import type {
  CurriculumView,
  CurriculumItemData,
  DailyPlanData,
} from "@/lib/roadmapTypes";
export function dailyPlanFixture(
  overrides: Partial<DailyPlanData> = {},
): DailyPlanData {
  const base: DailyPlanData = {
    roadmapId: "roadmap",
    revisionId: "revision",
    startDate: "2026-12-15",
    targetDate: "2026-12-20",
    dailyMinutes: 60,
    totalDays: 2,
    today: "2026-12-15",
    todayDay: 1,
    effectiveDay: 1,
    catchUpThroughDay: 0,
    fullyUnlocked: false,
    canCatchUp: true,
    todayLessons: [
      {
        topicId: "chosen",
        title: "chosen",
        brief: "Learn chosen",
        day: 1,
        date: "2026-12-15",
        minutes: 60,
        status: "not_started",
        unlocked: true,
        overdue: false,
      },
    ],
    overdueLessons: [],
    topics: [
      {
        topicId: "chosen",
        title: "chosen",
        brief: "Learn chosen",
        day: 1,
        date: "2026-12-15",
        minutes: 60,
        status: "not_started",
        unlocked: true,
        overdue: false,
      },
      {
        topicId: "topic2",
        title: "topic2",
        brief: "Learn topic2",
        day: 2,
        date: "2026-12-16",
        minutes: 60,
        status: "not_started",
        unlocked: false,
        overdue: false,
      },
    ],
    days: [
      {
        day: 1,
        date: "2026-12-15",
        minutes: 60,
        locked: false,
        entries: [
          {
            topicId: "chosen",
            title: "chosen",
            minutes: 60,
            sequence: 0,
            status: "not_started",
            unlocked: true,
          },
        ],
      },
      {
        day: 2,
        date: "2026-12-16",
        minutes: 60,
        locked: true,
        entries: [
          {
            topicId: "topic2",
            title: "topic2",
            minutes: 60,
            sequence: 0,
            status: "not_started",
            unlocked: false,
          },
        ],
      },
    ],
  };
  return { ...base, ...overrides };
}
export function curriculumFixture(): CurriculumView {
  const item = (
    id: string,
    kind: CurriculumItemData["kind"],
    order: number,
    path: "core" | "further" = "core",
  ): CurriculumItemData => ({
    id,
    kind,
    order,
    path,
    title: id,
    brief: `Learn ${id}`,
    objectives: [`Explain ${id}`],
    exercise: "Practice",
    format: "concepts",
    estimateMinutes: kind === "topic" ? 60 : null,
    participation: "active",
  });
  const items = [
    item("root", "root", 0),
    item("phase1", "phase", 0),
    item("phase2", "phase", 1),
    item("group", "group", 0),
    item("topic1", "topic", 0),
    item("choice", "choice", 1),
    item("chosen", "topic", 0),
    item("other", "topic", 1),
    item("topic2", "topic", 0),
    item("further", "group", 2, "further"),
    item("extra", "topic", 0, "further"),
  ];
  const contains = (sourceId: string, targetId: string) => ({
    sourceId,
    targetId,
    kind: "contains" as const,
  });
  return {
    roadmapId: "roadmap",
    workspaceId: "ws",
    canWrite: true,
    canvasAnchorChatId: "anchor",
    revisionId: "revision",
    profile: {
      title: "Drawing",
      prompt: "Learn drawing",
      level: "beginner",
      background: null,
      duration: null,
      hoursPerWeek: null,
      studyWeeks: null,
      weeklyMinutes: null,
      startDate: null,
      targetDate: null,
      dailyMinutes: null,
      outcome: "Draw from observation",
      assumptions: [],
      knownSkills: [],
    },
    candidate: {
      title: "Drawing",
      outcome: "Draw from observation",
      assumptions: [],
      items,
      relations: [
        contains("root", "phase1"),
        contains("root", "phase2"),
        contains("phase1", "group"),
        contains("group", "topic1"),
        contains("phase1", "choice"),
        contains("choice", "chosen"),
        contains("choice", "other"),
        contains("phase2", "topic2"),
        contains("root", "further"),
        contains("further", "extra"),
        { sourceId: "topic1", targetId: "topic2", kind: "prerequisite" },
      ],
      choices: [
        {
          choiceId: "choice",
          selectedId: "chosen",
          rationale: "Fits your goal",
        },
      ],
      sessions: [],
      resources: [],
    },
    sources: [],
    progress: {
      topic1: {
        topicId: "topic1",
        status: "completed",
        completedAt: "2026-10-08T00:00:00Z",
      },
    },
    validation: {
      valid: true,
      issues: [],
      coreMinutes: 180,
      capacityMinutes: null,
    },
  };
}

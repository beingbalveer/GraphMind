/**
 * Mobile review data adapter.
 *
 * The persisted review scheduler API (`/reviews/summary`, `/reviews/queue`,
 * `/reviews/cards/{id}/grade`) is feature-detected at runtime. When it is not
 * deployed yet (404/405/501), the adapter falls back to persisted workspace
 * graph data plus existing per-node flashcard endpoints. No backend state is
 * duplicated here; cards without schedule fields are treated as due.
 */
import type { Flashcard } from "@graphmind/shared";
import { ApiError, apiClient } from "./apiClient";
import { listNodeFlashcards } from "./flashcardApi";
import { fetchGraphSnapshot } from "./workspaceApi";

export type MobileReviewRating = "again" | "hard" | "good" | "easy";

export interface MobileReviewCard {
  id: string;
  workspaceId: string;
  sourceNodeId: string;
  question: string;
  answer: string;
  position: number;
  dueAt: string | null;
  nextReviewAt: string | null;
  state: string | null;
  intervalDays: number | null;
  isDue: boolean;
  overdueDays: number;
  sourceExcerpt: string | null;
}

export interface MobileReviewCounts {
  due: number;
  overdue: number;
  total: number;
}

export interface MobileReviewQueue {
  cards: MobileReviewCard[];
  counts: MobileReviewCounts;
  gradingAvailable: boolean;
  source: "review-api" | "flashcards";
}

export interface MobileReviewGradeResult {
  flashcardId: string;
  rating: MobileReviewRating;
  nextDueAt: string | null;
  intervalDays: number | null;
}

interface RawSchedule {
  dueAt?: string | null;
  nextReviewAt?: string | null;
  state?: string | null;
  intervalDays?: number | null;
  scheduledDays?: number | null;
}

type RawReviewCard = Partial<Flashcard> &
  RawSchedule & {
    schedule?: RawSchedule | null;
    isDue?: boolean;
    isNew?: boolean;
    overdueDays?: number | null;
    sourceExcerpt?: string | null;
  };

interface RawReviewQueueResponse {
  items?: RawReviewCard[];
  cards?: RawReviewCard[];
  queue?: RawReviewCard[];
  dueToday?: number;
  due?: number;
  overdue?: number;
  total?: number;
}

interface RawReviewSummaryResponse {
  dueToday?: number;
  due?: number;
  dueCount?: number;
  overdue?: number;
  overdueCount?: number;
  totalCards?: number;
  total?: number;
}

interface RawGradeResponse {
  flashcardId?: string;
  id?: string;
  rating?: MobileReviewRating;
  nextDueAt?: string | null;
  intervalDays?: number | null;
  schedule?: RawSchedule | null;
}

const workspacePath = (workspaceId: string, suffix: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/${suffix}`;

function isUnsupportedEndpoint(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 404 || error.status === 405 || error.status === 501)
  );
}

function startOfTodayUtc(now: Date): number {
  return Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
}

function scheduleFields(card: RawReviewCard): RawSchedule {
  const schedule = card.schedule ?? null;
  return {
    dueAt: schedule?.dueAt ?? card.dueAt ?? null,
    nextReviewAt: schedule?.nextReviewAt ?? card.nextReviewAt ?? null,
    state: schedule?.state ?? card.state ?? null,
    intervalDays:
      schedule?.intervalDays ??
      schedule?.scheduledDays ??
      card.intervalDays ??
      null,
  };
}

function parseDateMs(value: string | null | undefined): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? null : parsed;
}

export function isMobileReviewCardDue(
  card: Pick<RawReviewCard, "dueAt" | "nextReviewAt" | "schedule">,
  now: Date = new Date(),
): boolean {
  const fields = scheduleFields(card as RawReviewCard);
  const dueMs = parseDateMs(fields.dueAt ?? fields.nextReviewAt);
  if (dueMs === null) {
    // Unscheduled persisted cards are new and therefore reviewable.
    return true;
  }
  return dueMs <= now.getTime();
}

export function countMobileReviewCards(
  cards: Array<Pick<RawReviewCard, "dueAt" | "nextReviewAt" | "schedule">>,
  now: Date = new Date(),
): MobileReviewCounts {
  const todayStart = startOfTodayUtc(now);
  let due = 0;
  let overdue = 0;
  for (const card of cards) {
    const fields = scheduleFields(card as RawReviewCard);
    const dueMs = parseDateMs(fields.dueAt ?? fields.nextReviewAt);
    if (dueMs === null) {
      due += 1;
      continue;
    }
    if (dueMs <= now.getTime()) {
      due += 1;
      if (dueMs < todayStart) overdue += 1;
    }
  }
  return { due, overdue, total: cards.length };
}

function normalizeReviewCard(
  raw: RawReviewCard,
  workspaceId: string,
  now: Date,
): MobileReviewCard {
  const fields = scheduleFields(raw);
  const dueMs = parseDateMs(fields.dueAt ?? fields.nextReviewAt);
  const isDue =
    typeof raw.isDue === "boolean" ? raw.isDue : isMobileReviewCardDue(raw, now);
  const overdueDays =
    typeof raw.overdueDays === "number" && raw.overdueDays > 0
      ? raw.overdueDays
      : dueMs !== null && dueMs < startOfTodayUtc(now)
        ? Math.max(1, Math.floor((startOfTodayUtc(now) - dueMs) / 86_400_000))
        : 0;
  return {
    id: String(raw.id ?? ""),
    workspaceId: raw.workspaceId ?? workspaceId,
    sourceNodeId: String(raw.sourceNodeId ?? ""),
    question: String(raw.question ?? ""),
    answer: String(raw.answer ?? ""),
    position: Number.isFinite(raw.position) ? Number(raw.position) : 0,
    dueAt: fields.dueAt ?? null,
    nextReviewAt: fields.nextReviewAt ?? fields.dueAt ?? null,
    state: fields.state ?? null,
    intervalDays:
      typeof fields.intervalDays === "number" ? fields.intervalDays : null,
    isDue,
    overdueDays,
    sourceExcerpt: raw.sourceExcerpt ?? null,
  };
}

function extractQueueItems(response: unknown): RawReviewCard[] {
  if (Array.isArray(response)) return response as RawReviewCard[];
  if (!response || typeof response !== "object") return [];
  const data = response as RawReviewQueueResponse;
  if (Array.isArray(data.items)) return data.items;
  if (Array.isArray(data.cards)) return data.cards;
  if (Array.isArray(data.queue)) return data.queue;
  return [];
}

function firstNumber(...values: Array<number | undefined>): number | null {
  for (const value of values) {
    if (typeof value === "number" && Number.isFinite(value)) return value;
  }
  return null;
}

function sortReviewCards(cards: MobileReviewCard[]): MobileReviewCard[] {
  return [...cards].sort((a, b) => {
    if (a.isDue !== b.isDue) return a.isDue ? -1 : 1;
    if (b.overdueDays !== a.overdueDays) return b.overdueDays - a.overdueDays;
    const aDue = parseDateMs(a.dueAt ?? a.nextReviewAt);
    const bDue = parseDateMs(b.dueAt ?? b.nextReviewAt);
    if (aDue !== null && bDue !== null && aDue !== bDue) return aDue - bDue;
    if (a.position !== b.position) return a.position - b.position;
    return a.id.localeCompare(b.id);
  });
}

async function mapWithConcurrency<T, R>(
  items: T[],
  concurrency: number,
  worker: (item: T) => Promise<R>,
): Promise<R[]> {
  const results: R[] = new Array(items.length);
  let cursor = 0;
  const run = async () => {
    while (cursor < items.length) {
      const index = cursor++;
      results[index] = await worker(items[index]);
    }
  };
  const runners = Array.from(
    { length: Math.min(concurrency, Math.max(1, items.length)) },
    () => run(),
  );
  await Promise.all(runners);
  return results;
}

async function loadFromFlashcards(
  workspaceId: string,
  now: Date,
): Promise<MobileReviewQueue> {
  const snapshot = await fetchGraphSnapshot(workspaceId);
  if (!snapshot) {
    throw new ApiError(502, "Could not load the workspace for review.");
  }
  const nodeIds = Array.from(
    new Set(
      (snapshot.nodes ?? [])
        .map((node) => node.id)
        .filter((id): id is string => Boolean(id)),
    ),
  );
  let failedNodes = 0;
  const perNode = await mapWithConcurrency(nodeIds, 4, async (nodeId) => {
    try {
      const cards = await listNodeFlashcards(workspaceId, nodeId);
      return Array.isArray(cards) ? cards : [];
    } catch {
      failedNodes += 1;
      return [] as Flashcard[];
    }
  });
  const rawCards = perNode.flat() as RawReviewCard[];
  if (nodeIds.length > 0 && failedNodes === nodeIds.length) {
    throw new ApiError(502, "Could not load persisted flashcards.");
  }
  const allCards = rawCards.map((card) =>
    normalizeReviewCard(card, workspaceId, now),
  );
  const counts = countMobileReviewCards(allCards, now);
  return {
    cards: sortReviewCards(allCards.filter((card) => card.isDue)),
    counts,
    gradingAvailable: false,
    source: "flashcards",
  };
}

async function loadFromReviewApi(
  workspaceId: string,
  now: Date,
): Promise<MobileReviewQueue | null> {
  let queueResponse: unknown;
  try {
    queueResponse = await apiClient.get<RawReviewQueueResponse | RawReviewCard[]>(
      workspacePath(workspaceId, "reviews/queue") + "?limit=100&offset=0",
    );
  } catch (error) {
    if (isUnsupportedEndpoint(error)) return null;
    throw error;
  }

  const rawItems = extractQueueItems(queueResponse);
  const cards = sortReviewCards(
    rawItems.map((card) => normalizeReviewCard(card, workspaceId, now)),
  );
  const queueMeta = (queueResponse ?? {}) as RawReviewQueueResponse;
  const derived = countMobileReviewCards(cards, now);

  let summary: RawReviewSummaryResponse | null = null;
  try {
    summary = await apiClient.get<RawReviewSummaryResponse>(
      workspacePath(workspaceId, "reviews/summary"),
    );
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) {
      // Summary is a count optimization only; queue data stays authoritative.
      summary = null;
    }
  }

  const due =
    firstNumber(summary?.dueToday, summary?.due, summary?.dueCount, queueMeta.dueToday, queueMeta.due) ??
    derived.due;
  const overdue =
    firstNumber(summary?.overdue, summary?.overdueCount, queueMeta.overdue) ??
    derived.overdue;
  const total =
    firstNumber(summary?.totalCards, summary?.total, queueMeta.total) ??
    derived.total;

  return {
    cards,
    counts: { due, overdue, total },
    gradingAvailable: true,
    source: "review-api",
  };
}

export async function loadMobileReviewQueue(
  workspaceId: string,
  options?: { now?: Date },
): Promise<MobileReviewQueue> {
  const now = options?.now ?? new Date();
  if (!workspaceId) {
    throw new ApiError(400, "A workspace is required for mobile review.");
  }
  const reviewApi = await loadFromReviewApi(workspaceId, now);
  if (reviewApi) return reviewApi;
  return loadFromFlashcards(workspaceId, now);
}

export async function gradeMobileReviewCard(
  workspaceId: string,
  cardId: string,
  rating: MobileReviewRating,
): Promise<MobileReviewGradeResult> {
  const response = await apiClient.post<RawGradeResponse>(
    workspacePath(
      workspaceId,
      `reviews/cards/${encodeURIComponent(cardId)}/grade`,
    ),
    { rating },
  );
  return {
    flashcardId: response?.flashcardId ?? response?.id ?? cardId,
    rating: response?.rating ?? rating,
    nextDueAt: response?.nextDueAt ?? response?.schedule?.dueAt ?? null,
    intervalDays:
      response?.intervalDays ?? response?.schedule?.intervalDays ?? null,
  };
}

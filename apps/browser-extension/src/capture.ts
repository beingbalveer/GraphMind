export const MAX_SELECTION_LENGTH = 2000;
export const MAX_ROADMAP_PROMPT_LENGTH = 8000;
export const MAX_ROADMAP_TITLE_LENGTH = 180;

export interface PageCapture {
  selection: string;
  url: string;
  title: string;
  capturedAt: string;
}

export class CaptureValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "CaptureValidationError";
  }
}

export function normalizeSelection(
  text: string,
  maxLength: number = MAX_SELECTION_LENGTH,
): string {
  const normalized = (text ?? "").replace(/\s+/g, " ").trim();
  if (normalized.length <= maxLength) return normalized;
  return `${normalized.slice(0, Math.max(0, maxLength - 1)).trimEnd()}…`;
}

export function normalizePageUrl(input: string): string {
  const trimmed = (input ?? "").trim();
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new CaptureValidationError("Page URL is not valid.");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new CaptureValidationError("Only http(s) pages can be captured.");
  }
  parsed.hash = "";
  return parsed.toString();
}

export function buildCapturePayload(input: {
  selection?: string | null;
  url: string;
  title?: string | null;
  capturedAt?: string;
}): PageCapture {
  const url = normalizePageUrl(input.url);
  const selection = normalizeSelection(input.selection ?? "");
  if (!selection) {
    throw new CaptureValidationError("Highlight some text on the page first.");
  }
  const parsed = new URL(url);
  const title =
    (input.title ?? "").replace(/\s+/g, " ").trim() || parsed.hostname;
  return {
    selection,
    url,
    title,
    capturedAt: input.capturedAt ?? new Date().toISOString(),
  };
}

export function buildPagePayload(input: {
  url: string;
  title?: string | null;
  selection?: string | null;
  capturedAt?: string;
}): PageCapture {
  const url = normalizePageUrl(input.url);
  const parsed = new URL(url);
  const title =
    (input.title ?? "").replace(/\s+/g, " ").trim() || parsed.hostname;
  return {
    selection: normalizeSelection(input.selection ?? ""),
    url,
    title,
    capturedAt: input.capturedAt ?? new Date().toISOString(),
  };
}

export function buildRoadmapTitle(capture: PageCapture): string {
  const fallback = new URL(capture.url).hostname;
  const title = (capture.title || "").trim() || fallback;
  if (title.length <= MAX_ROADMAP_TITLE_LENGTH) return title;
  return `${title.slice(0, MAX_ROADMAP_TITLE_LENGTH - 1).trimEnd()}…`;
}

export function buildRoadmapPrompt(capture: PageCapture): string {
  const title = buildRoadmapTitle(capture);
  const parts = [
    `Create a structured learning roadmap from this page: ${title}`,
    `Source URL: ${capture.url}`,
  ];
  if (capture.selection) {
    parts.push(`Highlighted excerpt:\n${capture.selection}`);
  }
  const prompt = parts.join("\n\n").trim();
  if (prompt.length <= MAX_ROADMAP_PROMPT_LENGTH) return prompt;
  return `${prompt.slice(0, MAX_ROADMAP_PROMPT_LENGTH - 1).trimEnd()}…`;
}

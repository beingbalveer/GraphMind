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

const PRIVATE_HOST_SUFFIXES = [
  ".localhost",
  ".local",
  ".internal",
  ".intranet",
  ".lan",
  ".home",
  ".home.arpa",
  ".corp",
];

function isPublicIpv4(host: string): boolean {
  const parts = host.split(".");
  if (parts.length !== 4) return false;
  const octets = parts.map((part) => (/^\d{1,3}$/.test(part) ? Number(part) : Number.NaN));
  if (octets.some((octet) => Number.isNaN(octet) || octet < 0 || octet > 255)) return false;
  const [a, b, c] = octets;
  if (a === 0 || a === 10 || a === 127 || a >= 224) return false;
  if (a === 100 && b >= 64 && b <= 127) return false;
  if (a === 169 && b === 254) return false;
  if (a === 172 && b >= 16 && b <= 31) return false;
  if (a === 192 && b === 168) return false;
  if (a === 192 && b === 0 && (c === 0 || c === 2)) return false;
  if (a === 192 && b === 88 && c === 99) return false;
  if (a === 198 && (b === 18 || b === 19)) return false;
  if (a === 198 && b === 51 && c === 100) return false;
  if (a === 203 && b === 0 && c === 113) return false;
  return true;
}

function isPublicIpv6(rawHost: string): boolean {
  const host = rawHost.replace(/^\[|\]$/g, "").toLowerCase();
  if (host === "::" || host === "::1") return false;
  if (host.startsWith("::ffff:")) {
    const rest = host.slice("::ffff:".length);
    if (rest.includes(".")) return isPublicIpv4(rest);
    const [hi, lo] = rest.split(":").map((part) => Number.parseInt(part, 16));
    if (!Number.isFinite(hi) || !Number.isFinite(lo)) return false;
    return isPublicIpv4(`${hi >> 8}.${hi & 0xff}.${lo >> 8}.${lo & 0xff}`);
  }
  if (/^f[cd]/.test(host)) return false;
  if (/^fe[89ab]/.test(host)) return false;
  if (/^ff/.test(host)) return false;
  if (host.startsWith("2001:db8:") || host.startsWith("2001:10:") || host.startsWith("2001:20:")) {
    return false;
  }
  if (host.startsWith("2001:0:") || host.startsWith("64:ff9b:") || host.startsWith("100:")) {
    return false;
  }
  const first = Number.parseInt(host.split(":")[0] || "0", 16);
  return Number.isFinite(first) && first >= 0x2000 && first <= 0x3fff;
}

/**
 * Mirror the backend roadmap reference URL policy (`URL_BLOCKED`): only
 * public http(s) hosts on port 80/443 (or the default port) are eligible.
 * Non-eligible pages are still described in the roadmap prompt, but the
 * extension omits `referenceUrl` so job creation does not fail with 422.
 */
export function isPublicReferenceUrl(input: string): boolean {
  const trimmed = (input ?? "").trim();
  if (!trimmed || trimmed.length > 2048) return false;
  for (const character of trimmed) {
    if (character.charCodeAt(0) < 33) return false;
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return false;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return false;
  if (parsed.username || parsed.password) return false;
  if (parsed.port && parsed.port !== "80" && parsed.port !== "443") return false;
  const host = parsed.hostname.toLowerCase().replace(/\.+$/, "");
  if (!host || host.includes("%") || host.includes("\\")) return false;
  if (host.startsWith("[")) return isPublicIpv6(host);
  if (/^[\d.]+$/.test(host)) return isPublicIpv4(host);
  if (host === "localhost" || PRIVATE_HOST_SUFFIXES.some((suffix) => host.endsWith(suffix))) {
    return false;
  }
  return host.includes(".");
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

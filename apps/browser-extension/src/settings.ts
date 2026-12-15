export interface ExtensionSettings {
  apiBaseUrl: string;
  workspaceId: string;
  token: string;
}

export const SETTINGS_KEY = "graphmindSettings";
export const DEFAULT_BASE_URL = "http://localhost:3300";

export const DEFAULT_SETTINGS: ExtensionSettings = {
  apiBaseUrl: DEFAULT_BASE_URL,
  workspaceId: "",
  token: "",
};

export class SettingsValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SettingsValidationError";
  }
}

/**
 * Validate and canonicalize a GraphMind base URL. Only http(s) origins are
 * accepted; credentials, query strings, and fragments are rejected.
 */
export function normalizeBaseUrl(input: string): string {
  const trimmed = (input ?? "").trim();
  if (!trimmed) {
    throw new SettingsValidationError("GraphMind base URL is required.");
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new SettingsValidationError("Enter a valid http(s) URL.");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new SettingsValidationError("Base URL must start with http:// or https://.");
  }
  if (parsed.username || parsed.password) {
    throw new SettingsValidationError("Base URL must not contain credentials.");
  }
  if (parsed.search || parsed.hash) {
    throw new SettingsValidationError("Base URL must not contain a query string or fragment.");
  }
  const pathname = parsed.pathname.replace(/\/+$/, "");
  return `${parsed.origin}${pathname}`;
}

export function settingsFromStorageValue(value: unknown): ExtensionSettings {
  const raw =
    value && typeof value === "object"
      ? (value as Record<string, unknown>)
      : {};
  let apiBaseUrl = DEFAULT_BASE_URL;
  if (typeof raw.apiBaseUrl === "string" && raw.apiBaseUrl.trim()) {
    try {
      apiBaseUrl = normalizeBaseUrl(raw.apiBaseUrl);
    } catch {
      apiBaseUrl = DEFAULT_BASE_URL;
    }
  }
  return {
    apiBaseUrl,
    workspaceId: typeof raw.workspaceId === "string" ? raw.workspaceId.trim() : "",
    token: typeof raw.token === "string" ? raw.token.trim() : "",
  };
}

export function settingsToStorageValue(settings: ExtensionSettings): ExtensionSettings {
  return {
    apiBaseUrl: normalizeBaseUrl(settings.apiBaseUrl),
    workspaceId: settings.workspaceId.trim(),
    token: settings.token.trim(),
  };
}

export async function loadSettings(): Promise<ExtensionSettings> {
  const stored = await chrome.storage.local.get(SETTINGS_KEY);
  return settingsFromStorageValue(stored[SETTINGS_KEY]);
}

export async function saveSettings(settings: ExtensionSettings): Promise<ExtensionSettings> {
  const normalized = settingsToStorageValue(settings);
  await chrome.storage.local.set({ [SETTINGS_KEY]: normalized });
  return normalized;
}

export function hostPermissionPattern(baseUrl: string): string {
  const normalized = normalizeBaseUrl(baseUrl);
  return `${new URL(normalized).origin}/*`;
}

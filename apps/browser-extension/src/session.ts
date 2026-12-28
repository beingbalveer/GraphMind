import { normalizeBaseUrl } from "./settings";

export interface CookieReader {
  get(details: { url: string; name: string }): Promise<{ value: string } | null>;
}

/**
 * Check whether the configured GraphMind origin has a signed-in session
 * cookie. HttpOnly session cookies are sent automatically on credentialed
 * extension requests; this check only drives the options/popup status UI.
 */
export async function hasGraphMindSession(
  baseUrl: string,
  reader: CookieReader,
): Promise<boolean> {
  try {
    const origin = new URL(normalizeBaseUrl(baseUrl)).origin;
    const cookie = await reader.get({ url: `${origin}/`, name: "access_token" });
    return Boolean(cookie?.value);
  } catch {
    return false;
  }
}

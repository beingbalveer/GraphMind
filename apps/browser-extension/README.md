# GraphMind Web Clipper (Browser Extension)

A self-contained Manifest V3 extension that captures highlighted page text into the active GraphMind workspace and can turn any page into a learning-roadmap request.

## Features

- **Add to GraphMind** — highlight text on any `http(s)` page, click the accessible floating **Add to GraphMind** action (or use the popup / right-click context menu), and create a persisted workspace node with `{ source: "browser-extension", sourceUrl, pageTitle, capturedAt }` metadata. Context-menu actions read `{ url, title, selection }` from the page's content script (`GET_PAGE_CAPTURE`) so ordinary pages work without the broad `tabs` permission, falling back to the tab URL and menu selection text only when the content script is unavailable.
- **Generate roadmap from this page** — submit `POST /api/v1/roadmap/jobs` with the page title, URL, and highlighted excerpt (idempotent via `Idempotency-Key`). `referenceUrl` is sent only for public http(s) hosts on port 80/443; localhost, private hosts, and non-standard ports are omitted (the page URL stays in the prompt) so job creation does not fail with `URL_BLOCKED`/422 on local or intranet pages.
- **Popup** — pick the active workspace, preview the current selection, and see clear success/error feedback.
- **Options** — configure the GraphMind base URL, active workspace, and an optional API bearer token. Browser session cookies are used automatically when present.

## Build and test

From the repository root:

```bash
pnpm --filter @graphmind/browser-extension typecheck
pnpm --filter @graphmind/browser-extension lint
pnpm --filter @graphmind/browser-extension test
pnpm --filter @graphmind/browser-extension build
```

The build writes a loadable unpacked extension to `apps/browser-extension/dist/`.

## Install in Chrome or Edge

1. Run the build command above.
2. Open `chrome://extensions` (or `edge://extensions`) and enable **Developer mode**.
3. Choose **Load unpacked** and select `apps/browser-extension/dist`.
4. Open the extension **Settings** page:
   - **Base URL**: default `http://localhost:3300` (the GraphMind web app origin; `/api/v1` is proxied to the API). A direct API origin also works when using a bearer token.
   - **Active workspace**: choose a workspace or leave it on "First workspace automatically". Workspace list loading requires a valid session or token.
   - **API token** (optional): stored in `chrome.storage.local`. Leave blank to use the signed-in GraphMind browser session cookie. The extension requests host permission only for the origin you configure; no secrets are hardcoded.
5. Sign in to GraphMind in the same browser profile, or save a bearer token in extension settings.
6. Highlight text on a page and click **Add to GraphMind**, or open the toolbar popup and use **Add to GraphMind** / **Generate roadmap from this page**.

## API contracts used

- `GET /api/v1/workspaces?limit=100&offset=0` — resolve the active workspace when none is selected.
- `POST /api/v1/workspaces/{workspaceId}/nodes` — persisted node creation (`role`, `content`, `highlightedContext`, `metadata`).
- `POST /api/v1/roadmap/jobs` — roadmap generation job (`title`, `prompt`, `referenceUrl`, `Idempotency-Key` header).

Errors (401/403/404/422/network) are surfaced in the popup, content action, or badge instead of failing silently.

## Manual verification

- Load the unpacked build, open the options page, and confirm invalid base URLs are rejected and host permission is requested for the configured origin.
- With no token and no GraphMind session, confirm a clear unauthorized message is shown.
- On a normal article page, highlight a sentence → **Add to GraphMind** → confirm a node appears in the selected workspace.
- Open the popup on a page → **Generate roadmap from this page** → confirm a queued roadmap job appears in GraphMind.

## Limitations

- The extension captures only visible page selection text; it does not download images or full page bodies.
- Browser session auth relies on `credentials: "include"` and host permission for the configured origin; cross-origin third-party cookie blocking may require a bearer token.
- Publishing/signing for Chrome Web Store, Edge Add-ons, or Firefox is out of scope.

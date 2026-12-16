# Feature Evidence — Mobile Review Mode & Platform Extensions (BD-124)

- **Issue:** BD-124 — [Phase7] Mobile-responsive review mode and platform extensions (browser web clipper, VS Code extension)
- **Branch:** `agent/coder/bd-124` (updated 2026-12-16 from task branch `agent/coder/bd-124-ebb8576030bf`; previous task branch `agent/coder/bd-124-728a9ad6286b`)
- **Base:** `stage` (`a57dc68`, merged into the branch on 2026-12-16; original baseline `3c4215a`)
- **Date:** 2026-12-15 (updated 2026-12-16 after review)
- **Scope:** FEATURE_RESEARCH §10.1 Mobile-Responsive Review Mode, §10.2 VS Code Extension, §10.3 Browser Extension / Web Clipper.

## Changed files

### Web app — mobile review mode
- `apps/web/src/lib/urls.ts` — added `buildMobileReviewUrl(workspaceId)`.
- `apps/web/src/lib/mobileReviewApi.ts` — persisted review adapter: prefers `/api/v1/workspaces/{id}/reviews/queue` and `/reviews/summary`, feature-detects missing review endpoints (404/405/501) and falls back to `fetchGraphSnapshot` + per-node `listNodeFlashcards` with bounded concurrency and tolerant per-node failures; supports optional schedule fields and `/reviews/cards/{id}/grade` (`{ rating }`) when available.
- `apps/web/src/app/w/[workspaceId]/mobile-review/page.tsx` — authenticated mobile-first review route and metadata.
- `apps/web/src/app/w/[workspaceId]/layout.tsx` — renders `/mobile-review` outside `ChatContainer` (no canvas, rail, or chat composer).
- `apps/web/src/components/reviews/MobileReviewView.tsx` — mobile-first queue with sticky header, back navigation, due/overdue/total counts, one-card reveal, prev/next, Space/Enter reveal, 1–4 grading when available, `aria-live` feedback, loading/error/empty states, 44px touch targets, semantic tokens, shared primitives, responsive from 320px. Grading controls are hidden when only fallback flashcards exist (zero dead UI).
- `apps/web/src/components/chat/ChatSidebar.tsx` — optional **Mobile Review** navigation item (`Smartphone` icon, active state).
- `apps/web/src/components/chat/ChatContainer.tsx` — wires Mobile Review navigation through `buildMobileReviewUrl` and `router.push`.
- `apps/web/src/lib/__tests__/mobile-review-api.test.ts` — mocked-fetch tests for review API preference, fallback aggregation/error tolerance, summary fallback counts, empty workspace, non-404 errors, grading contract, due/overdue counting.
- `apps/web/src/components/reviews/__tests__/mobile-review-view.test.tsx` — render/interaction/keyboard/grading/error-retry/empty/a11y (`expectNoA11yViolations`)/touch & token source checks.
- `apps/web/src/lib/__tests__/publicUrls.test.ts` — URL helper coverage.
- `apps/web/src/components/chat/__tests__/chat-sidebar.test.tsx` — Mobile Review navigation action coverage.

### Browser extension package (`@graphmind/browser-extension`, `apps/browser-extension`)
- Manifest V3 package with service worker (`background.js`), content script (`content.js`), popup, options page, shared CSS, and PNG icons 16/48/128.
- `src/api.ts` — tested pure API client: `GET /api/v1/workspaces`, `POST /api/v1/workspaces/{workspaceId}/nodes` with capture metadata `{source: "browser-extension", sourceUrl, pageTitle, capturedAt}`, `POST /api/v1/roadmap/jobs` with camelCase `title`/`prompt`/`referenceUrl` and unique `Idempotency-Key`; explicit 401/403/404/422/network error mapping; first-workspace resolution when active workspace is unset.
- `src/capture.ts` — selection normalization/truncation, URL validation, capture/page payload builders, bounded roadmap title/prompt builders.
- `src/settings.ts` — base URL validation, storage parsing/serialization, host permission pattern; token/base URL/workspace stored in `chrome.storage.local`, no hardcoded secrets.
- `src/session.ts` — `chrome.cookies` session-cookie detection for configured origin (credentialed requests use `credentials: "include"`).
- `src/background.ts` — service-worker wiring: content-script capture messages, context-menu actions ("Add selection to GraphMind", "Generate roadmap from this page"), badge success/error feedback.
- `src/backgroundActions.ts` — pure background capture/action handlers: `resolveContextMenuCapture`, `requestTabPageCapture`, `extractPageCaptureResponse`, `handleContextMenuClick`, node/roadmap submit helpers; context-menu actions read `{ url, title, selection }` from the tab's content script via `chrome.tabs.sendMessage(tab.id, { type: "GET_PAGE_CAPTURE" })` so capture works on ordinary pages without the broad `tabs` permission, falling back to tab URL/title and `info.selectionText` only when the content script is unavailable.
- `src/content.ts` — highlight-selection floating accessible "Add to GraphMind" action; classic IIFE bundle compatible with MV3 content scripts.
- `src/popup.ts`, `popup.html`, `src/options.ts`, `options.html` — live workspace selection, preview, add/roadmap actions with status/error/link, configurable base URL/workspace/token, host permission request, connection test.
- `public/icons/*`, `public/extension.css`, `scripts/build.mjs`, `README.md`, `tests/api.test.ts`, `tests/capture.test.ts`, `tests/settings.test.ts`, `tests/background.test.ts`.
- `tests/background.test.ts` — mocked `chrome`/`fetch` coverage for content-script `GET_PAGE_CAPTURE` context-menu capture, redacted `tab.url`/`tab.title`, selection-text fallback, tab fallback, node creation, roadmap submission, and error badge.

### Review follow-up (2026-12-16)

- Merged `origin/stage` (`a57dc68`) into `agent/coder/bd-124`, resolving `apps/web/src/lib/urls.ts` (kept both `buildPlannerUrl` and `buildMobileReviewUrl`) and `apps/web/src/components/chat/ChatSidebar.tsx` (kept both **Study Planner** and **Mobile Review** items/props and stage's `DigestBell`/`workspaceId` wiring); `ChatContainer.tsx` auto-merged with both stage's planner and the mobile-review navigation.
- Added `/w/{workspaceId}/mobile-review` to the canonical route table in `docs/URL_DESIGN.md`.
- `apps/browser-extension/src/capture.ts` — added `isPublicReferenceUrl` mirroring backend `URL_BLOCKED` policy; `src/api.ts` omits `referenceUrl` for localhost, private hosts, non-standard ports, and single-label/private-suffix hosts while keeping the URL in the prompt. Covered in `tests/api.test.ts` and `tests/capture.test.ts`.

### Second review follow-up (2026-12-16)

- Fixed VS Code **Open in GraphMind** at runtime: `src/extension.ts` now calls `vscode.env.openExternal(vscode.Uri.parse(url))`, and `src/vscode.d.ts` declares the real `env.openExternal` API instead of the nonexistent `workspace.openExternal`.
- Removed the duplicated `GraphMind:` prefix from contributed command titles in `package.json` (category `GraphMind` provides the single prefix in the Command Palette).
- Added `tests/extension.test.ts` mocking `vscode` and `fetch` to cover activation, node creation, and the **Open in GraphMind** action calling `vscode.env.openExternal`.
- `apps/vscode-extension/README.md` documents the new test file.

### VS Code extension package (`@graphmind/vscode-extension`, `apps/vscode-extension`)
- `package.json` — contributes **GraphMind: Explain in GraphMind** (command palette + editor context menu when `editorHasSelection`), **Set API Token**, **Clear API Token**, and settings `graphmind.apiBaseUrl` (default `http://localhost:8300`), `graphmind.webBaseUrl` (default `http://localhost:3300`), `graphmind.workspaceId`.
- `src/graphmindClient.ts` — tested pure client: validates selection, resolves first workspace when unset, sends `POST /api/v1/workspaces/{workspaceId}/nodes` with `{source: "vscode", filePath, relativePath, startLine, endLine, languageId}` metadata, maps 401/403/404/422/network/config errors, 1-based line range helper, web workspace URL builder.
- `src/extension.ts` — VS Code wiring, SecretStorage token, progress notification, status bar, output channel logging, success toast with **Open in GraphMind** via `vscode.env.openExternal`, clear errors for empty selection/missing token/API failures.
- `src/vscode.d.ts` — minimal local VS Code typings (no network-fetched types), including `env.openExternal`.
- `tests/graphmindClient.test.ts`, `tests/extension.test.ts`, `README.md`, `tsconfig.build.json`.

### Workspace and evidence
- `pnpm-lock.yaml` — importer entries for the two new workspace packages (updated via offline workspace install).
- `docs/quality/feature-mobile-extensions-2026-12-15.md` — this evidence record.

No backend code, migrations, or shared status docs (`docs/ROADMAP.md`, `docs/PRD.md`, `docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`) were changed. No live provider/search calls or external network access are used by tests.

## Commands and results

Run on 2026-12-16 from the task worktree at branch `agent/coder/bd-124` (merged `origin/stage` `a57dc68` + review fixes + second review follow-up):

| Command | Result |
| --- | --- |
| `pnpm install --offline --frozen-lockfile` | Passed (lockfile up to date). |
| `pnpm --filter @graphmind/web typecheck` | Passed (`tsc --noEmit`, 0 errors). |
| `pnpm --filter @graphmind/web lint` | Passed (exit 0; pre-existing warnings only in unrelated files: `GraphCanvas.tsx`, `MindMapEdge.tsx`, `ChatContainer.tsx` unused `addNodeToWorkspace`, `FileLibraryView.tsx`, `BranchPromotionModal.tsx`). |
| `pnpm --filter @graphmind/web test` | Passed — 153 test files, 834 tests. Includes merged stage tests plus `mobile-review-api.test.ts`, `mobile-review-view.test.tsx`, URL and sidebar tests. |
| `pnpm --filter @graphmind/browser-extension typecheck` | Passed. |
| `pnpm --filter @graphmind/browser-extension lint` | Passed. |
| `pnpm --filter @graphmind/browser-extension test` | Passed — 4 test files, 28 tests (`api` 10, `capture` 6, `settings` 3, `background` 9). |
| `pnpm --filter @graphmind/browser-extension build` | Passed; emitted `dist/background.js`, `dist/content.js`, `dist/popup.js`, `dist/options.js` plus copied manifest/html/css/icons. |
| `pnpm --filter @graphmind/vscode-extension typecheck` | Passed. |
| `pnpm --filter @graphmind/vscode-extension lint` | Passed. |
| `pnpm --filter @graphmind/vscode-extension test` | Passed — 2 test files, 8 tests (`graphmindClient` 7, `extension` 1). |
| `pnpm --filter @graphmind/vscode-extension build` | Passed; emitted `dist/extension.js`. |
| `pnpm build` | Passed; shared build + Next.js production build includes dynamic routes `ƒ /w/[workspaceId]/mobile-review` and `ƒ /w/[workspaceId]/planner`. |

## Test coverage highlights

- **Mobile review adapter:** prefers review API queue + summary when present; uses queue meta/derived counts when summary is unavailable; falls back on 404/405/501 to graph snapshot + per-node flashcards with bounded concurrency and per-node failure tolerance; treats unscheduled cards as due; filters fallback queue to due cards while reporting total persisted cards; surfaces 500 errors; posts `{ rating }` grade payload to encoded card endpoint.
- **Mobile review UI:** loading skeleton → loaded counts/cards; reveal/navigation; keyboard Space reveal and 1–4 grade only when grading available; no grading UI for fallback data; error + retry; empty state; axe accessibility pass; source checks for zero raw `<button>`, `min-h-11` touch targets, `overflow-x-hidden`, semantic tokens.
- **Browser extension:** node payload/metadata contract, workspace auto-resolution, roadmap job payload + idempotency key, error mapping (401/403/404/422/network), config/capture validation, selection normalization/truncation, capability URL validation, settings parsing/validation, session-cookie lookup, context-menu capture via content-script `GET_PAGE_CAPTURE` when `tab.url` is redacted, selection-text/tab fallbacks, background node/roadmap actions, and reference URL eligibility (`isPublicReferenceUrl` omits localhost/private/non-standard-port `referenceUrl` while keeping the URL in the prompt).
- **VS Code extension:** node payload/metadata contract, workspace resolution, 1-based line range, empty selection/invalid metadata rejection, error mapping, URL builder, command registration, and the **Open in GraphMind** notification action calling `vscode.env.openExternal`.

## Manual reviewer checklist (not executed in this headless run)

- Open `/w/{workspaceId}/mobile-review` from the workspace sidebar, verify persisted counts/cards, reveal, grading when the BD-107 review API is deployed, no canvas/rail, 320px layout without horizontal overflow, light/dark rendering.
- Load `apps/browser-extension/dist` unpacked in Chrome/Edge, configure base URL/workspace/token or signed-in session cookie, highlight page text, verify **Add to GraphMind** creates a node and **Generate roadmap from this page** queues a job; confirm error states for unauthorized/missing config.
- Launch VS Code extension via F5, set API token, select code, run **GraphMind: Explain in GraphMind**, verify node with file/line metadata and success/error status.

## Limitations

- `stage` does not yet include the FSRS review API (`/reviews/*`) from BD-107; on this branch the mobile view uses the documented persisted-flashcard fallback and hides grading controls. When BD-107 merges, the adapter detects `/reviews/queue`, `/reviews/summary`, and `/reviews/cards/{id}/grade` and enables grading without further web changes.
- Flashcard fallback issues one request per graph node (concurrency capped at 4); large workspaces may load slowly until the review API is available.
- Browser extension real Chrome loading/click-through and VS Code F5 manual checks were not run in this headless environment; both packages pass typecheck, lint, mocked unit tests, and production build checks.
- Extensions require a bearer token or browser session cookie; no new personal-access-token issuance UI/API was added (out of scope). VS Code requires manual token entry via SecretStorage.
- Extension store/marketplace packaging, signing, and publishing are out of scope. No external deployment or live provider/search spend was performed.

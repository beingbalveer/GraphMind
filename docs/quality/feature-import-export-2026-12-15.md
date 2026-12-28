# Feature: Import & Export Ecosystem — 2026-12-15

Branch: `agent/coder/bd-120` (targets `stage`). Issue: BD-120.

## Scope delivered

- **Import (FEATURE_RESEARCH §7.5)** — `POST /api/v1/workspaces/{workspace_id}/import`
  accepts JSON `{ "sourceUrl": "https://..." }` for YouTube, article and GitHub
  README URLs, and multipart `{ file }` for PDF/TXT/Markdown uploads. Requires
  workspace write permission. Imports fetch/parse through an injectable
  `MediaFetcher` abstraction (production implementation reuses the DNS-pinned
  `SourceFetcher` transport from `services.roadmap.source_fetcher`), reuse
  bounded file validation and `extract_reference_text`, chunk with
  `ChunkingService`, extract concepts through the existing `ai_core` provider
  abstraction with a deterministic local heading/key-term fallback, and persist
  a source root node + concept child nodes/edges + `ConceptModel` rows linked
  through `node_concepts`. Provenance (`kind`, `source_url`/`filename`, `title`,
  `fetched_at`, `chunk_count`, `extraction_method`) lives in existing JSON
  metadata; no migration was required. Failures return structured
  `RoadmapHTTPError` envelopes (`URL_BLOCKED`, `UNSUPPORTED_SOURCE`,
  `TRANSCRIPT_UNAVAILABLE`, `SOURCE_UNAVAILABLE`, `SOURCE_TIMEOUT`,
  `VALIDATION_ERROR`) with `recoverable`/`nextAction` retry guidance. YouTube
  caption requests force `fmt=json3` (replacing any existing `fmt` parameter)
  and the caption parser accepts JSON3, SRV3 XML (`<p><s>`), classic timedtext
  XML (`<text>`) and WebVTT responses.
- **Export formats** — `GET /api/v1/workspaces/{workspace_id}/export/{format}`
  (`markdown`, `pdf`, `apkg`, `mermaid`) consumes the allowlisted
  `WorkspaceExportResponse` and requires workspace read permission:
  - Obsidian-compatible Markdown outline with YAML frontmatter and
    `[[wikilinks]]`;
  - pure-Python PDF study guide (valid PDF 1.4, WinAnsi text, multiple pages,
    parseable by `pypdf`);
  - Anki `.apkg` zip containing a valid minimal `collection.anki2` SQLite
    database (models/decks/notes/cards) and `media` JSON (valid empty deck when
    no flashcards exist);
  - sanitized deterministic Mermaid `graph TD` with collision-safe `n{i}` IDs.
  No external service or new dependency was added.
- **Frontend** — `exportUtils.ts` adds `buildObsidianOutline` and
  `downloadExportBlob`; `apiClient.ts` extracts the shared 401 silent-refresh
  and replay flow and exposes `apiFetchBlob` for binary downloads;
  `workspaceApi.ts` adds `importWorkspaceUrl`, `importWorkspaceFile` and
  `fetchWorkspaceExport` (using `apiFetchBlob` so expired sessions refresh and
  replay); new `ImportSourceModal.tsx` (shared `Modal`, `Input`, `Button`,
  `SegmentedTabs`, `Badge`) provides URL/document modes, source-kind detection
  using the exact backend YouTube host set, progress, inline errors and working
  Retry; `FileLibraryView.tsx` exposes the Import source entry point and
  refreshes library/graph after success; `SettingsPage.tsx` adds format export
  controls (shared `Select`/`Button`, loading and error states) wired through
  `ChatContainer.tsx`.

## Files changed

- `apps/api/src/services/import_service.py` (new)
- `apps/api/src/routers/imports.py` (new)
- `apps/api/src/schemas/imports.py` (new)
- `apps/api/src/services/export_formats_service.py` (new)
- `apps/api/src/routers/workspaces.py`
- `apps/api/src/main.py`
- `apps/api/tests/test_workspace_import.py` (new)
- `apps/api/tests/test_export_formats.py` (new)
- `apps/web/src/lib/exportUtils.ts`
- `apps/web/src/lib/apiClient.ts`
- `apps/web/src/lib/workspaceApi.ts`
- `apps/web/src/components/workspace/ImportSourceModal.tsx` (new)
- `apps/web/src/components/library/FileLibraryView.tsx`
- `apps/web/src/components/settings/SettingsPage.tsx`
- `apps/web/src/components/chat/ChatContainer.tsx`
- `apps/web/src/lib/__tests__/export-formats.test.ts` (new)
- `apps/web/src/components/settings/__tests__/export-settings.test.tsx`
- `apps/web/src/components/workspace/__tests__/import-source-modal.test.tsx` (new)
- `docs/quality/feature-import-export-2026-12-15.md` (new)

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited.

## Tests added

- Backend `test_workspace_import.py` (13 tests): YouTube/article/GitHub README
  fixture imports, PDF and Markdown uploads, provider-fixture concept
  extraction, local fallback, blocked/unreachable/transcript-unavailable/
  unsupported/invalid-file/size-limit errors, no partial persistence on failure,
  viewer 403 and intruder 404 isolation, plus production `DefaultMediaFetcher`
  path coverage: YouTube `fmt=json3` URL rewriting and caption parsing
  (JSON3/SRV3/classic XML/WebVTT), GitHub raw URL normalization and fallback,
  article/plain-text mapping, and `_pinned_get` with a mocked resolver/transport.
- Backend `test_export_formats.py` (6 tests): Markdown wikilinks/frontmatter,
  multi-page PDF with non-ASCII parsed by `pypdf`, `.apkg` zip + SQLite
  notes/cards/models/decks, valid empty `.apkg`, deterministic sanitized
  Mermaid, ownership and invalid-format checks, no secret/storage-path leakage.
- Frontend `export-formats.test.ts` (8 tests): Obsidian outline builder, blob
  download helper, export blob/filename fetch, 401 silent refresh + replay of
  export download, structured export/import errors, URL and multipart import API
  wrappers.
- Frontend `export-settings.test.tsx` (existing LSI-045 tests preserved + 4 new):
  format selection/download, default Markdown, error/retry, disabled state,
  privacy copy.
- Frontend `import-source-modal.test.tsx` (6 tests): exact YouTube host
  classification (including rejecting `evilyoutube.com` as an article),
  validation, source-kind detection, progress/disabled state, success refresh
  callback, retry after structured failure, document upload
  validation/success, library toolbar integration refreshing files and graph.

## Commands and results

Worktree had no populated `.venv`; backend tests ran with the repository
virtualenv interpreter from the worktree root so `pythonpath` in
`pyproject.toml` resolved worktree sources. Frontend dependencies were installed
from the lockfile with `pnpm install --frozen-lockfile --prefer-offline`.

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_workspace_import.py apps/api/tests/test_export_formats.py \
  apps/api/tests/test_workspace_export.py apps/api/tests/test_files_lsi033.py -q
# 26 passed in 13.90s
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/services/import_service.py \
  apps/api/src/services/export_formats_service.py \
  apps/api/src/routers/imports.py apps/api/src/routers/workspaces.py \
  apps/api/src/schemas/imports.py apps/api/src/main.py \
  apps/api/tests/test_workspace_import.py apps/api/tests/test_export_formats.py
# All checks passed!
```

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/lib/__tests__/export-formats.test.ts \
  src/components/settings/__tests__/export-settings.test.tsx \
  src/components/workspace/__tests__/import-source-modal.test.tsx
# Test Files 3 passed (3); Tests 23 passed (23)
```

```bash
pnpm --filter @graphmind/web test
# Test Files 136 passed (136); Tests 762 passed (762)
```

```bash
pnpm --filter @graphmind/web typecheck
# tsc --noEmit — passed
```

```bash
pnpm --filter @graphmind/web build
# Next.js production build succeeded (routes compiled; pre-existing lint warnings only)
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini heads
# 20261215_0017 (head) — single linear head
```

No live provider, search or external network calls were made; all backend tests
used deterministic fetcher/provider fixtures and the isolated
`graphmind_codex_roadmap_test` database. No database migration was added because
import provenance reuses existing JSON metadata columns; the branch is merged
with `origin/stage` (`8e233e5`) and keeps a single linear Alembic head
(`20261215_0017`).

## Review follow-up (2026-12-16)

Addressed the Reviewer's changes-needed findings on `788c91f`:

- **YouTube caption import (blocking)** — `_fetch_youtube` now rewrites the
  chosen caption track URL with `_caption_url` so an existing `fmt` parameter
  (e.g. `fmt=srv3` or `fmt=vtt`) is replaced with `fmt=json3`; `_parse_captions`
  handles JSON3, SRV3 XML (`<p><s>`), classic timedtext XML (`<text>`) and
  WebVTT cue text. Added production-path tests for `DefaultMediaFetcher`
  (mocked `_pinned_get` for oEmbed/watch/caption, mocked `SourceFetcher` for
  GitHub raw normalization and article mapping, and a mocked resolver/transport
  for `_pinned_get`).
- **Export download auth replay (blocking)** — extracted the 401 silent refresh
  and single replay into `fetchWithAuthReplay` in `apiClient.ts` and added
  `apiFetchBlob`; `fetchWorkspaceExport` now uses it instead of raw `fetch`, so
  an expired access token refreshes via `/api/v1/auth/refresh` and replays the
  download. Added a test where the first export response is 401, refresh
  succeeds, and the replay returns the file blob.
- **Host-label nit** — `detectSourceKind` in `ImportSourceModal.tsx` now uses
  the exact YouTube host set shared with backend classification, with a test
  that `evilyoutube.com` is labelled as an Article URL.

Re-ran the full verification above after these fixes (all passing). The `.apkg`
schema remains structurally validated only, as documented in Limitations.

## Stage merge follow-up (2026-12-16, round 2)

Addressed the Reviewer's round-2 changes-needed findings on `13ef7a7`:

- **Branch merges cleanly into current `origin/stage` (`8e233e5`)** — merged
  `origin/stage` into `agent/coder/bd-120` and resolved the three content
  conflicts as unions, preserving both sides:
  - `apps/api/src/main.py` — kept `imports,` plus `learning_modes,` and
    `learning_stats,`; `app.include_router(imports.router, prefix="/api/v1")`
    remains registered alongside all stage routers.
  - `apps/web/src/components/settings/SettingsPage.tsx` — kept
    `WorkspaceExportFormat` in the `workspaceApi` type import plus stage's
    `SHORTCUT_CATALOG`, `StudyBuddyPanel`, and `WeeklyChallengesPanel` imports.
  - `apps/web/src/lib/workspaceApi.ts` — kept `apiFetch` and `apiFetchBlob`
    plus stage's offline cache/status imports and `ForkedFrom` type import.
- **Evidence record / handoff refreshed** — this section and the Alembic head
  references now match the merged branch (`origin/stage` `8e233e5`, single
  linear Alembic head `20261215_0017`; BD-120 adds no migration).

Re-ran verification after the merge on the merged branch:

```bash
# Backend focused tests (isolated *_test DB)
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_workspace_import.py apps/api/tests/test_export_formats.py \
  apps/api/tests/test_workspace_export.py apps/api/tests/test_files_lsi033.py -q
# 26 passed in 18.05s

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/services/import_service.py apps/api/src/services/export_formats_service.py \
  apps/api/src/routers/imports.py apps/api/src/routers/workspaces.py \
  apps/api/src/schemas/imports.py apps/api/src/main.py \
  apps/api/tests/test_workspace_import.py apps/api/tests/test_export_formats.py
# All checks passed!

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini heads
# 20261215_0017 (head) — single linear head

pnpm --filter @graphmind/web exec vitest run \
  src/lib/__tests__/export-formats.test.ts \
  src/components/settings/__tests__/export-settings.test.tsx \
  src/components/workspace/__tests__/import-source-modal.test.tsx
# Test Files 3 passed (3); Tests 23 passed (23)

pnpm --filter @graphmind/web typecheck
# tsc --noEmit — passed

pnpm --filter @graphmind/web test
# Test Files 167 passed (167); Tests 929 passed (929)

pnpm --filter @graphmind/web build
# Next.js production build succeeded (routes compiled; pre-existing lint warnings only)
```

## Manual QA checklist

1. Open a workspace → Library → **Import source**, paste each URL kind
   (YouTube with public captions, article, GitHub README) or upload a
   PDF/TXT/Markdown file; confirm progress, created nodes/concepts in the graph
   and provenance metadata, and a visible Retry after a blocked/unreachable
   source or caption-less YouTube URL.
2. Open Settings → Workspaces → **Export study formats**; download each format
   and verify `Content-Disposition` filenames, Markdown wikilinks, PDF text,
   `.apkg` importability/contents, and Mermaid syntax.
3. Confirm another user's workspace returns 403/404 for import and export
   endpoints and exported files never contain provider keys or storage paths.

## Limitations

- YouTube transcript extraction requires public captions on the watch page and
  performs no audio/ASR transcription; caption-less videos fail honestly with
  `TRANSCRIPT_UNAVAILABLE` (retryable).
- Concept extraction via a configured live provider is best-effort; any provider
  error falls back to the deterministic local heading/key-term extractor. Tests
  never call a live provider.
- Imported content seeds a provenance-tagged graph/concept draft; automatic
  roadmap-job generation from imported material remains out of scope.
- `.apkg` uses the legacy `collection.anki2` minimal schema (plus `media`); it
  was validated structurally via zip/SQLite/content checks, not by running the
  Anki desktop application in this environment.
- The GitHub production fetcher normalizes common repo/blob/raw URLs to
  `raw.githubusercontent.com` README candidates; private repositories and
  non-README files remain unsupported/blocked without credentials.

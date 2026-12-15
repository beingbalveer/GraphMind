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
  `VALIDATION_ERROR`) with `recoverable`/`nextAction` retry guidance.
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
  `downloadExportBlob`; `workspaceApi.ts` adds `importWorkspaceUrl`,
  `importWorkspaceFile` and `fetchWorkspaceExport`; new
  `ImportSourceModal.tsx` (shared `Modal`, `Input`, `Button`, `SegmentedTabs`,
  `Badge`) provides URL/document modes, source-kind detection, progress, inline
  errors and working Retry; `FileLibraryView.tsx` exposes the Import source
  entry point and refreshes library/graph after success; `SettingsPage.tsx`
  adds format export controls (shared `Select`/`Button`, loading and error
  states) wired through `ChatContainer.tsx`.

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

- Backend `test_workspace_import.py` (8 tests): YouTube/article/GitHub README
  fixture imports, PDF and Markdown uploads, provider-fixture concept
  extraction, local fallback, blocked/unreachable/transcript-unavailable/
  unsupported/invalid-file/size-limit errors, no partial persistence on failure,
  viewer 403 and intruder 404 isolation.
- Backend `test_export_formats.py` (6 tests): Markdown wikilinks/frontmatter,
  multi-page PDF with non-ASCII parsed by `pypdf`, `.apkg` zip + SQLite
  notes/cards/models/decks, valid empty `.apkg`, deterministic sanitized
  Mermaid, ownership and invalid-format checks, no secret/storage-path leakage.
- Frontend `export-formats.test.ts` (7 tests): Obsidian outline builder, blob
  download helper, export blob/filename fetch, structured export/import errors,
  URL and multipart import API wrappers.
- Frontend `export-settings.test.tsx` (existing LSI-045 tests preserved + 4 new):
  format selection/download, default Markdown, error/retry, disabled state,
  privacy copy.
- Frontend `import-source-modal.test.tsx` (5 tests): validation, source-kind
  detection, progress/disabled state, success refresh callback, retry after
  structured failure, document upload validation/success, library toolbar
  integration refreshing files and graph.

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
# 21 passed in 43.50s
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
# Test Files 3 passed (3); Tests 16 passed (16)
```

```bash
pnpm --filter @graphmind/web test
# Test Files 133 passed (133); Tests 738 passed (738)
```

```bash
pnpm --filter @graphmind/web typecheck
# tsc --noEmit — passed
```

```bash
pnpm --filter @graphmind/web build
# Next.js production build succeeded (routes compiled; pre-existing lint warnings only)
```

No live provider, search or external network calls were made; all backend tests
used deterministic fetcher/provider fixtures and the isolated
`graphmind_codex_roadmap_test` database. No database migration was added because
import provenance reuses existing JSON metadata columns.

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

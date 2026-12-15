# Unified roadmap workspace — verification record

Branch: `codex/unified-roadmap-workspace`. Initial verification recorded 13 October 2026;
headless/mocked follow-on verification recorded 15 December 2026.
The user authorized the full implementation plan and parallel multi-agent work.
Tasks 1–6 are implemented. Task 7's automated gates and core integrated browser
journey are verified. On 15 December 2026 the remaining verification matrix was
completed with automated/headless component, route, keyboard, responsive-structure
and permission tests plus a deterministic scripted/mocked research fixture; no live
provider, search or external network calls were made and no live research-quality
evaluation is claimed. Visual browser layout/breakpoint judgment beyond structural
assertions remains a manual-only limitation. The pre-existing roadmap research-quality
and independent whole-branch review gate remains active and is not replaced by these
checks.

## Automated checks observed

| Check | Result | Notes |
| --- | --- | --- |
| Full web Vitest suite | 362 passed across 72 files | `/tmp/graphmind-unified-frontend-final.log` |
| Focused frontend integration suites | 35 passed | Final focused rerun, including chat/roadmap journey coverage |
| Shared-package Vitest suite | 16 passed | `/tmp/graphmind-unified-shared-tests.log` |
| Web TypeScript typecheck | Passed | Full web project typecheck |
| Shared-package TypeScript check | Passed | Direct local compiler invocation; pnpm 11 refused the repository symlink build invocation |
| Next.js production build | Passed | Isolated frontend copy and output directory; final source snapshot build log `/tmp/graphmind-unified-production-build-final.log`; required an approved network retry to fetch the configured font; existing lint warnings remain |
| Full API and ai-core pytest suite | 539 passed; 2 pre-existing dependency/deprecation warnings | Ran on isolated database `graphmind_codex_roadmap_test`; database for the browser walkthrough remained separate |
| Ruff | Passed | Full-repository `ruff check .` |
| API mypy comparison | Passed with unchanged diagnostics | Branch and main each have 55 diagnostics across 13 files; normalized diagnostic diff is empty. Source count changed from 88 to 90. Strict checks for the four new/critical services passed. Logs: `/tmp/graphmind-unified-current-mypy.log` and `/tmp/graphmind-unified-main-mypy.log` |
| Alembic migration 0005 | Upgrade, downgrade to 0004, and upgrade to head passed | Isolated database `graphmind_migration_test` |

## Local browser journey

The walkthrough used a copied frontend on port 3301, an isolated API on port 8301,
and PostgreSQL database `graphmind_codex_ui_test`. It did not use or migrate the
live development database. The flow exercised was:

1. Create a general conversation from the roadmap workspace with its first prompt
   saved as the root and two selected active topic preferences.
2. Confirm the general chat opened at its canonical chat URL, streamed one answer,
   and appeared in the General conversations group. Database inspection showed one
   root with the selected topic IDs and one completed assistant response.
3. Open a topic lesson, create and stream a nested branch, and return to the general
   conversation to create a separate nested branch there.
4. Prepare a promotion from the general nested branch, review a one-topic additive
   proposal, and apply it in the browser.
5. Confirm the new topic appeared under Further learning and its brief displayed
   “Added from exploration” with the source title and nested branch transcript.
   Database inspection confirmed the applied revision was current and the origin
   retained the expected workspace, chat, node, privacy flag, and source excerpt.
6. Follow Open source branch. The canonical `?node=` URL reopened the actual
   nested branch side peek, with the general chat's selected topic context visible.
7. Start the promoted topic's own primary lesson and confirm a response streamed.
   Reload its canonical chat URL, verify the persisted answer, return to the roadmap,
   and verify the topic offers its saved Primary lesson session and Continue lesson.

The promotion job was completed with a **scripted worker fixture**, not an actual
research or generation run. The fixture used the saved job candidate, profile,
source snapshot, typed `StageResult` checkpoints, the real curriculum validator,
`JobRepository`, and `PublicationService`; it made no external provider calls. The
browser review and Apply actions and origin persistence were real application
behavior. Source deletion/unavailable-origin behavior was not exercised in the
browser; backend automated publication tests cover that lifecycle. The browser
walkthrough did not exhaustively test light/dark appearance, keyboard-only use,
responsive breakpoints, back/forward navigation, canvas switching, or every
permission/failure scenario. Live-provider generation and the existing delivery's
research-quality evaluation were not exercised here.

The isolated UI database had a pre-existing schema and was initially brought to the
then-current model shape with an additive `source_private` column and ORM table
creation. After the post-commit development failure, inspection found that the
development database also had an older, empty `curriculum_topic_origins` table.
`create_all()` did not add columns to that existing table, and migration 0005 had
returned early whenever the table existed. The migration now converges compatible
partial tables, recovers owners from surviving `TopicChat` rows, and marks legacy
origins private when their visibility is unknown. An unavailable source remains
private with no inferred owner.

The additive 0005 upgrade was applied directly to the development database after
the column mismatch was confirmed. It added `source_owner_id`, `source_private`,
the owner foreign key, and the missing uniqueness constraint; the existing
revision index was retained. The table had zero origin rows before and after, and
the database had no Alembic version table, which was left unchanged. A read-only
`CurriculumRepository.read` then returned the existing workspace roadmap for its
owner (309 topics, current revision present), and the browser rendered the Cyber
Security roadmap without the prior server error.

Four migration regression tests pass on `graphmind_codex_roadmap_test` using
temporary schemas rolled back after each test. They cover fresh creation and
idempotency, legacy-table privacy backfill including a deleted source, preserving
explicit general/private/unavailable visibility, constraints, and downgrade with
an equivalent legacy index name. Migration 0005's separate
upgrade/downgrade/upgrade round trip also passed on `graphmind_migration_test`.

## Implementation coverage

- General-chat creation persists the actual first user root before navigation and
  streaming. Prepared-root retries reuse that message, reject completed responses
  and responses with descendants, and retain failed/interrupted lifecycle metadata.
- Normal and branch messages await their user-node save before the API verifies
  persisted ancestry. Conversation scope and roadmap context are resolved by one
  server-side path for completion and streaming.
- General chats can store up to three selected active roadmap topics on the root;
  the server revalidates preferences and bounds injected roadmap context.
- Topic conversations remain tied to `TopicChat`; branch promotion creates a
  reviewable additive revision with typed source provenance and an explicit Apply
  step. Origin deep links resolve nested branches through canonical URL helpers.

The automated gates and core integrated browser journey are complete. The remaining
manual browser matrix was subsequently covered headlessly/structurally and the
research/generation path with deterministic scripted/mocked fixtures on 15 December
2026 (see below); live-provider/research-quality evaluation is still not performed
and the existing roadmap research-quality gate remains separate.

## 2026-12-15 headless and mocked follow-on verification

Approved scope: close the remaining Unified Roadmap Workspace verification matrix
headlessly and with deterministic mocks, with no live provider/search calls or
spend. All commands below ran from the isolated task worktree. Backend tests used
`ENVIRONMENT=test` and isolated PostgreSQL database `graphmind_codex_roadmap_test`;
the development database was not used or migrated. Frontend tests ran in jsdom.

### Defects found and fixed

1. **Nested chat-options keyboard activation also selected the chat row.** In
   `ChatSidebar`, pressing Enter/Space on a chat's "More options" trigger (or menu)
   bubbled to the outer `role="button"` row handler, which called `onSelectChat` and
   called `preventDefault`. Descendant key events are now ignored by the row handler
   (`e.target !== e.currentTarget`), with a keyboard-only menu regression test in
   `apps/web/src/components/chat/__tests__/chat-sidebar.test.tsx`.
2. **Read-only roadmap viewers still saw write affordances.** A `canWrite: false`
   view still rendered roadmap editing actions, the landing "Start learning" /
   "Continue learning" CTA, and topic-brief progress/start/edit controls even though
   the API rejects writes. `RoadmapWorkspace`, `TopicBriefDrawer` and `ChatContainer`
   now gate these controls on write access (and `startTopic` defensively refuses
   read-only views). Regression tests cover read-only roadmap landing/topic brief,
   the hidden landing CTA with no topic-session POST, and `RoadmapWorkspace` CTAs in
   `chat-container.test.tsx`, `branch-promotion-backlink.test.tsx`, and
   `roadmap-workspace.test.tsx`.

### Matrix coverage added

| Remaining matrix area | Automated/headless/mocked evidence |
| --- | --- |
| Light/dark tokens on unified surfaces | `branch-promotion-backlink.test.tsx` scans unified chat/roadmap/shell surfaces for forbidden palette/literal colors and required semantic tokens, and verifies `:root`/`.dark` declarations for core roles; `design-tokens.test.ts` and existing `PreferencesContext`/`preferences-settings`/`canvas-theme`/`compiled-theme` tests cover theme application and contrast. |
| Keyboard-only navigation, menus, dialogs, Escape/focus | `chat-sidebar.test.tsx`: Space row selection, keyboard menu open, no accidental row select, arrow/Enter action, Escape returns focus, mobile/collapsed structure. `new-workspace-chat-modal.test.tsx`: keyboard-only open/compose/Tab submit/focus return, Escape dismissal/focus return, duplicate-submit guard, workspace-change handoff drop. `branch-promotion-backlink.test.tsx`: learning-brief drawer and promotion modal focus entry, Escape return, responsive dialog structure. Existing `modal`/`drawer`/`dropdown-menu`/`overlay-stacking`/`final-review` tests cover shared primitive focus trap/stacking behavior. |
| Responsive sidebar/modal structure | `chat-sidebar.test.tsx` asserts mobile backdrop (`md:hidden`) click-to-close and collapsed rail width/visibility; `branch-promotion-backlink.test.tsx` asserts responsive drawer width classes and component modal sizing; existing `responsive-shell`/`shell-verification` cover shell breakpoints structurally. |
| Back/forward route state and List⇄Canvas switching | `chat-container.test.tsx` rerenders route-driven view/chat state across chat→canvas→chat→workspace landing, verifies canonical `buildChatUrl`/`buildCanvasUrl`/`buildWorkspaceUrl` pushes and roadmap List⇄Canvas anchor routing; `roadmap-header.test.tsx` covers keyboard Enter/Space round-trip and asserts `replace` is not used. `routing-and-state.test.tsx` continues to assert zero direct `history.pushState`/`replaceState` calls and legacy redirects. |
| Permissions, failure recovery, rapid switching, deletion/anchor | `chat-container.test.tsx`: read-only hides creation/edit/send-promotion controls; stale chat-tree response rejected during rapid chat switching; last visible chat deletion returns to roadmap landing without touching the protected anchor (sidebar excludes anchor); assistant persistence failure surfaces "Response save failed" and recovers on retry; root save failure and stream error retry/dismiss remain covered. Existing hooks tests cover late roadmap/lesson response rejection (`useRoadmap`, `useTopicSession`). |
| Ordinary workspaces, duplicate roots, placeholders, persistence | `chat-container.test.tsx` verifies ordinary workspace New Chat navigates without roadmap composer or modal and has no roadmap sidebar entry; existing `test_general_workspaces.py` covers ordinary workspace lifecycle and absence; existing creation/retry tests and `test_end_to_end.py` cover durable roots/response persistence. |
| Deterministic mocked research/generation evaluation | `apps/api/tests/roadmap/test_end_to_end.py` explicitly labels the journey scripted/mocked (no live provider/search/network calls) and now asserts persisted usage (`searches == 1`, `unique_fetches == 2`, positive model calls), immutable successful tool receipts (one `search_web`, two `fetch_source`), and published inspected source provenance (`evidenceJobId`, scripted fixture marker, evidence text). This is plumbing/provenance evidence only, not live research quality. |

### Commands and results

- Focused frontend verification (9 files listed below): **9 files passed, 68 tests passed**.

  ```sh
  pnpm --filter @graphmind/web exec vitest run \
    src/components/chat/__tests__/chat-container.test.tsx \
    src/components/chat/__tests__/chat-sidebar.test.tsx \
    src/components/chat/__tests__/new-workspace-chat-modal.test.tsx \
    src/components/roadmap/__tests__/branch-promotion-backlink.test.tsx \
    src/components/roadmap/__tests__/roadmap-header.test.tsx \
    src/components/ui/__tests__/modal.test.tsx \
    src/components/ui/__tests__/drawer.test.tsx \
    src/components/ui/__tests__/design-tokens.test.ts \
    src/components/layout/__tests__/routing-and-state.test.tsx
  ```

- Full web Vitest suite after the review follow-up fix: **130 files passed, 718 tests passed**.

  ```sh
  pnpm --filter @graphmind/web test
  ```

- Web TypeScript typecheck: **passed** (`pnpm --filter @graphmind/web typecheck`).
- Shared-package Vitest suite: **1 file passed, 16 tests passed** (`pnpm --filter @graphmind/shared test`).
- Production build: **passed** (`pnpm build`; shared `tsc` then Next.js production build succeeded with existing lint warnings only).
- Focused backend roadmap suites (end-to-end, branch promotion, general workspaces,
  curriculum API, tutor, refinement, publication): **60 passed in 15.39s**.

  ```sh
  ENVIRONMENT=test DATABASE_URL="postgresql:///graphmind_codex_roadmap_test" \
    .venv/bin/python -m pytest \
    apps/api/tests/roadmap/test_end_to_end.py \
    apps/api/tests/roadmap/test_branch_promotion.py \
    apps/api/tests/roadmap/test_general_workspaces.py \
    apps/api/tests/roadmap/test_curriculum_api.py \
    apps/api/tests/roadmap/test_tutor.py \
    apps/api/tests/roadmap/test_refinement.py \
    apps/api/tests/roadmap/test_publication.py -q
  ```

- Broader roadmap + standalone chat backend regression: **465 passed in 86.99s**
  (`apps/api/tests/roadmap` and `apps/api/tests/test_standalone_chat.py`).
- Ruff: **passed** for `apps/api/src`, `apps/api/tests/roadmap` and
  `packages/ai-core/src`. The wider plan command including all `apps/api/tests`
  reports 3 pre-existing issues in untouched files (`test_branch_integrity.py`
  import order; `test_standalone_chat.py` import order and unused
  `GenerationResult`); no new lint issues were introduced by this change.

### Explicit limitations

- jsdom validates accessible roles, focus/Escape behavior, state and canonical URL
  helpers; it cannot prove real browser CSS breakpoints, pixel layout, scrolling,
  touch/pointer behavior or visual dark/light appearance. Those visual browser
  checks remain manual-only beyond the token/contrast/structural assertions above.
- Real browser history integration is approximated by mocked route rerenders and
  static checks forbidding direct `history.pushState`/`replaceState`; actual
  browser back/forward behavior remains a manual-only nuance.
- Live provider generation, live web search/source fetching and research-quality
  evaluation were not performed. The scripted provider/search/MockTransport fixture
  verifies persistence, receipts, provenance and publication boundaries only and
  must not be cited as live research evidence.

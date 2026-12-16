# Evidence — Social Learning (BD-121)

- **Date:** 2026-12-16
- **Branch:** `agent/coder/bd-121` (starting commit `73ec050`, merged current `origin/stage` `a57dc68`, targets `stage`)
- **Feature:** FEATURE_RESEARCH §8.1 Public Roadmap Gallery, §8.2 Study Buddy Pairing, §8.3 Weekly Learning Challenges
- **Migration re-chain:** `20261215_0015_add_social_learning.py` (`revision = "20261215_0015"`, `down_revision = "20261215_0014"`), chained after `stage`'s `20261215_0014_add_canvas_view_state.py` so `alembic heads` reports a single head `20261215_0015`.

## What changed

### Backend
- `apps/api/src/models/social_learning.py`, `apps/api/src/models/__init__.py` — `StudyBuddyPair`, `StudyBuddyNote`, `WeeklyChallenge`, `ChallengeParticipant`, `UserBadge` models with cascade FKs, unique constraints, status/limit checks.
- `apps/api/src/models/public_snapshot.py`, `apps/api/src/models/public_snapshot_copy.py` — frozen `author_label` on public snapshots; durable `source_slug`/`source_title` provenance on copies.
- `apps/api/alembic/versions/20261215_0015_add_social_learning.py` — additive, idempotent, reversible migration for social learning tables and new columns.
- `apps/api/src/services/roadmap/gallery_publication.py`, `apps/api/src/routers/publications.py` — owner-only publication status/publish/unpublish routes wrapping `PublicSnapshotService` with explicit opt-in metadata and author-safe label frozen from publisher display name only (no email/user/workspace IDs).
- `apps/api/src/services/roadmap/public_snapshots.py`, `apps/api/src/schemas/public.py` — additive `authorLabel` on public gallery DTOs built from vetted snapshot fields.
- `apps/api/src/services/roadmap/save_copy.py`, `apps/api/src/services/roadmap/curriculum_repository.py`, `apps/api/src/services/workspace_service.py`, `apps/api/src/schemas/enrollment.py`, `apps/api/src/schemas/workspace.py`, `apps/api/src/schemas/curriculum.py` — persisted fork provenance and additive `forkedFrom` metadata (`templateId`, `slug`, `title`, `snapshotVersion`) in enrollment/workspace views; provenance survives unpublishing without leaking private data.
- `apps/api/src/services/study_buddy_service.py`, `apps/api/src/routers/study_buddies.py`, `apps/api/src/schemas/study_buddy.py` — opt-in invite/pair flow with hashed invite codes and expiry, active-participant-only access (pending/revoked/third-party fail closed with 404), anonymized title + exploration-pattern signals only, bounded buddy notes, immediate revoke/unpair.
- `apps/api/src/services/weekly_challenges.py`, `apps/api/src/routers/weekly_challenges.py`, `apps/api/src/schemas/weekly_challenges.py`, `scripts/seed_weekly_challenges.py` — idempotent per-`week_key` seed validating published starter, challenge list/join reusing `SaveCopyService` (fresh workspace when needed, idempotent on retry), persisted completion tracking and race-safe badge upsert.
- `apps/api/src/main.py` — registered publications, study buddies, and weekly challenges routers.

### Frontend
- `apps/web/src/lib/publicationApi.ts`, `studyBuddyApi.ts`, `challengesApi.ts`, `enrollmentApi.ts`, `publicCatalogApi.ts`, `publicSnapshotApi.ts`, `roadmapTypes.ts`, `workspaceApi.ts` — typed API clients and additive `authorLabel`/`forkedFrom` types.
- `apps/web/src/hooks/useWorkspacePublication.ts`, `useStudyBuddy.ts`, `useChallenges.ts` — persisted state/loading/error hooks.
- `apps/web/src/components/roadmap/PublishRoadmapDialog.tsx`, `RoadmapActions.tsx`, `RoadmapWorkspace.tsx` — owner-only publish/unpublish dialog with explicit privacy confirmation and metadata inputs; "Forked from <title>" provenance link.
- `apps/web/src/components/settings/StudyBuddyPanel.tsx`, `WeeklyChallengesPanel.tsx`, `SettingsPage.tsx` — accessible Study buddy and Challenges tabs (invite code create/copy, accept, signals, notes add/delete, unpair confirm; join/progress/badge states) using shared `@/components/ui` primitives and semantic tokens.
- `apps/web/src/components/studio/StudioCatalogView.tsx`, `PublicCourseView.tsx` — gallery/detail author label display.

### Tests & evidence
- `apps/api/tests/roadmap/test_public_gallery.py` — publication authorization, privacy DTO forbidden-token assertions, slug hijack protection, fork provenance survival after unpublish, legacy `author_label` acceptance.
- `apps/api/tests/test_study_buddy.py` — pair signals/notes/revocation and cross-user authorization boundaries (signals never expose content).
- `apps/api/tests/test_weekly_challenges.py` — seed idempotence/starter validation, join/progress/completion/badge persistence, authorization.
- `apps/api/tests/test_social_learning_migration.py` — linear single-head link, fresh upgrade idempotence, downgrade round-trip, constraints/columns.
- `apps/api/tests/test_challenge_migration.py`, `test_study_planner_migration.py`, `test_teach_back_migration.py` — updated single-head assertions to `20261215_0015`.
- Web: `publish-roadmap-dialog.test.tsx`, `study-buddy-panel.test.tsx`, `weekly-challenges-panel.test.tsx`, extended `settings-page`, `roadmap-workspace`, `StudioCatalogView`, `PublicCourseView` tests.

## Commands run and results

```bash
# Merged current origin/stage (a57dc68) into agent/coder/bd-121; resolved one SettingsPage.tsx conflict (kept both shortcuts catalog and new tabs)
git merge origin/stage --no-edit
git mv apps/api/alembic/versions/20261215_0014_add_social_learning.py \
  apps/api/alembic/versions/20261215_0015_add_social_learning.py
# revision = "20261215_0015", down_revision = "20261215_0014"

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd121_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini heads
# 20261215_0015 (head)

# Fresh isolated test DB created and migrated through test metadata:
dropdb --if-exists graphmind_bd121_test && createdb graphmind_bd121_test

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd121_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_test_database_guard.py apps/api/tests/roadmap/test_public_gallery.py \
  apps/api/tests/roadmap/test_save_copy.py apps/api/tests/roadmap/test_public_snapshots.py \
  apps/api/tests/roadmap/test_public_catalog.py apps/api/tests/roadmap/test_public_snapshot_api.py \
  apps/api/tests/test_study_buddy.py apps/api/tests/test_weekly_challenges.py \
  apps/api/tests/test_social_learning_migration.py -q
# 63 passed, 1 warning (Alembic path_separator deprecation)

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd121_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 749 passed, 14 warnings

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check <all touched backend files and tests>
# All checks passed!

pnpm --filter @graphmind/web typecheck
# tsc --noEmit exited 0

pnpm --filter @graphmind/web exec vitest run \
  src/components/settings/__tests__/study-buddy-panel.test.tsx \
  src/components/settings/__tests__/weekly-challenges-panel.test.tsx \
  src/components/roadmap/__tests__/publish-roadmap-dialog.test.tsx \
  src/components/settings/__tests__/settings-page.test.tsx \
  src/components/roadmap/__tests__/roadmap-workspace.test.tsx \
  src/components/studio/__tests__/PublicCourseView.test.tsx \
  src/components/studio/__tests__/StudioCatalogView.test.tsx
# 7 files passed, 43 tests passed

pnpm --filter @graphmind/web exec vitest run --maxWorkers=1 --minWorkers=1
# 153 files passed / 1 failed, 832 tests passed / 1 failed: pre-existing unrelated
# src/components/ui/__tests__/modal.test.tsx "names the dialog, focuses inside it, and restores trigger focus"
# (file unchanged from origin/stage; fails identically alone)

pnpm --filter @graphmind/web build
# next build succeeded
```

## Limitations / notes
- Full backend suite was run against a fresh isolated `graphmind_bd121_test` database because the shared `graphmind_codex_roadmap_test` schema was stale (missing stage's `20261215_0014` canvas columns); the fresh DB passes all 749 tests including canvas layout tests.
- One pre-existing unrelated frontend unit test (`src/components/ui/__tests__/modal.test.tsx` focus assertion) fails unchanged from `origin/stage`; all social-learning and touched frontend tests pass and `next build` succeeds.
- No external deployment, live provider/search calls, or shared status-doc edits (`ROADMAP.md`, `PRD.md`, `HANDOFF.md`, `LEARNING_STUDIO_BACKLOG.md`).

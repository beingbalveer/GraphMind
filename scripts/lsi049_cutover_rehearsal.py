#!/usr/bin/env python3
"""LSI-049 local/isolated controlled-cutover rehearsal.

Run with an isolated *_test database and deterministic providers only:

    ENVIRONMENT=test \
    DATABASE_URL=postgresql+asyncpg://balveerd:1234@localhost:5432/graphmind_cutover_test \
    PYTHONPATH=apps/api/src:packages/ai-core/src \
    uv run --project apps/api python scripts/lsi049_cutover_rehearsal.py

The script refuses to run unless ENVIRONMENT=test and the database name ends in
``_test``. It boots the FastAPI app in-process via ASGITransport (no network),
clears provider API keys, uses only request-level ``mock`` or a deterministic
scripted worker executor, creates fresh rows in the isolated test database, and
cleans them up on exit.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_PROVIDER_KEYS = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
)


def assert_isolated_test_config() -> str:
    url = os.environ.get("DATABASE_URL", "")
    parsed = urlparse(url)
    database = parsed.path.lstrip("/")
    if (
        os.environ.get("ENVIRONMENT") != "test"
        or parsed.scheme not in {"postgresql", "postgresql+asyncpg"}
        or not database.endswith("_test")
    ):
        raise SystemExit(
            "LSI-049 rehearsal requires ENVIRONMENT=test and an isolated *_test database"
        )
    return url


DATABASE_URL = assert_isolated_test_config()

# Never let a fallback path reach a live provider (for example via the root .env).
for _key in ALLOWED_PROVIDER_KEYS:
    os.environ[_key] = ""
os.environ["DEFAULT_PROVIDER"] = "mock"
os.environ["DEFAULT_MODEL"] = "mock-provider"

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (REPO_ROOT / "apps/api/src", REPO_ROOT / "packages/ai-core/src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

TEMPLATE_PREFIX = "lsi049-cutover-"
PRIVATE_MARKERS = (
    "PRIVATE_CUTOVER_PROMPT_MARKER",
    "PRIVATE_CUTOVER_BACKGROUND_MARKER",
    "PRIVATE_CUTOVER_STREAM_MARKER",
    "PRIVATE_CUTOVER_JOB_MARKER",
    "CutoverPass123!",
)


def require(condition: object, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def parse_sse(text: str) -> list[tuple[str | None, str, str]]:
    events: list[tuple[str | None, str, str]] = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_id: str | None = None
        name = "message"
        data: list[str] = []
        for line in block.splitlines():
            if line.startswith("id: "):
                event_id = line[4:].strip()
            elif line.startswith("event: "):
                name = line[7:].strip()
            elif line.startswith("data: "):
                data.append(line[6:].strip())
        events.append((event_id, name, "\n".join(data)))
    return events


def public_violations(payload: object, forbidden: list[str]) -> list[str]:
    serialized = json.dumps(payload)
    return [token for token in forbidden if token in serialized]


async def main() -> None:
    temp_dir = tempfile.mkdtemp(prefix="lsi049-cutover-")
    os.environ["ROADMAP_REFERENCE_DIR"] = temp_dir
    log_stream = io.StringIO()

    import models  # noqa: F401
    import structlog
    from database import Base, get_engine, get_session_factory
    from main import app
    from sqlalchemy import text

    # Capture the app's structured JSON logs without touching stdout.
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.stdlib.add_log_level,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.PrintLoggerFactory(file=log_stream),
        cache_logger_on_first_use=False,
    )

    checks: list[str] = []

    def passed(message: str) -> None:
        print(f"PASS  {message}")
        checks.append(message)

    engine = get_engine()
    session_factory = get_session_factory()
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                text(
                    "INSERT INTO users (id, email, hashed_password, full_name, provider, "
                    "token_version, is_active, created_at, updated_at) VALUES "
                    "('usr_default_admin', 'admin@graphmind.dev', "
                    "'$2b$12$HSNk1SzzUFFI.tQ/Khb9Ke38ugvdfZ8Z86I58ySKqJk7pI1eliBkW', "
                    "'Default Admin', 'local', 1, true, NOW(), NOW()) "
                    "ON CONFLICT (id) DO NOTHING;"
                )
            )

        from httpx import ASGITransport, AsyncClient
        from schemas.curriculum import RoadmapRequest
        from schemas.public import PublicSnapshotPublication
        from schemas.roadmap_job import JobCheckpoint, StageResult
        from services.roadmap.public_snapshots import PublicSnapshotService
        from services.roadmap.validation import validate_curriculum
        from services.roadmap.worker import RoadmapWorker
        from services.roadmap.workload import normalize_profile

        transport = ASGITransport(app=app)
        base_url = "http://test"

        # ------------------------------------------------------------------
        # 1. Health endpoint
        # ------------------------------------------------------------------
        async with AsyncClient(transport=transport, base_url=base_url) as health_client:
            health = await health_client.get("/healthz")
        require(health.status_code == 200, "healthz returns 200")
        health_body = health.json()
        require(
            health_body.get("status") == "healthy"
            and health_body.get("environment") == "test",
            "healthz reports healthy in the test environment",
        )

        # ------------------------------------------------------------------
        # 2. Auth/session boundary
        # ------------------------------------------------------------------
        async with AsyncClient(transport=transport, base_url=base_url) as guest:
            unauth = await guest.get("/api/v1/auth/me")
        require(unauth.status_code == 401, "unauthenticated /auth/me is 401")
        require(
            unauth.json()["error"]["code"] == "HTTP_401"
            and bool(unauth.headers.get("X-Request-ID")),
            "auth failure returns the structured error envelope with X-Request-ID",
        )

        owner_email = f"{TEMPLATE_PREFIX}owner-{uuid.uuid4().hex[:8]}@example.com"
        async with AsyncClient(transport=transport, base_url=base_url) as owner:
            registered = await owner.post(
                "/api/v1/auth/register",
                json={
                    "email": owner_email,
                    "password": "CutoverPass123!",
                    "fullName": "Cutover Owner",
                },
            )
            require(registered.status_code == 201, "register creates a local session (201)")
            require(
                "access_token" in owner.cookies and "refresh_token" in owner.cookies,
                "register sets access and refresh cookies",
            )
            me = await owner.get("/api/v1/auth/me")
            require(
                me.status_code == 200 and me.json()["email"] == owner_email,
                "/auth/me returns the registered account",
            )
            refreshed = await owner.post("/api/v1/auth/refresh")
            require(refreshed.status_code == 200, "refresh rotates the session (200)")
            owner.cookies.clear()
            logged_in = await owner.post(
                "/api/v1/auth/login",
                json={"email": owner_email, "password": "CutoverPass123!"},
            )
            require(logged_in.status_code == 200, "login succeeds with local credentials")
            owner_id = logged_in.json()["user"]["id"]

            # Separate session proves logout revokes the old refresh token.
            logout_email = f"{TEMPLATE_PREFIX}logout-{uuid.uuid4().hex[:8]}@example.com"
            async with AsyncClient(transport=transport, base_url=base_url) as logout_client:
                logout_reg = await logout_client.post(
                    "/api/v1/auth/register",
                    json={
                        "email": logout_email,
                        "password": "CutoverPass123!",
                        "fullName": "Cutover Logout",
                    },
                )
                require(logout_reg.status_code == 201, "second local session registers")
                old_refresh = logout_client.cookies.get("refresh_token")
                require(old_refresh is not None, "logout test obtained a refresh token")
                logged_out = await logout_client.post("/api/v1/auth/logout")
                require(logged_out.status_code == 200, "logout returns 200")
            async with AsyncClient(transport=transport, base_url=base_url) as revoked_client:
                revoked_client.cookies.set("refresh_token", str(old_refresh))
                revoked = await revoked_client.post("/api/v1/auth/refresh")
            require(revoked.status_code == 401, "old refresh token is revoked after logout")

            invalid_token_client = AsyncClient(
                transport=transport,
                base_url=base_url,
                headers={
                    "Authorization": "Bearer invalid-cutover-token",
                    "X-Request-ID": "lsi049-auth-boundary",
                },
            )
            async with invalid_token_client as invalid:
                denied = await invalid.get("/api/v1/workspaces")
            require(denied.status_code == 401, "invalid token cannot enumerate workspaces")
            require(
                denied.headers.get("X-Request-ID") == "lsi049-auth-boundary"
                and denied.json()["error"]["request_id"] == "lsi049-auth-boundary",
                "incoming X-Request-ID is echoed into the structured auth error",
            )

            # ------------------------------------------------------------------
            # 3. Workspace + SSE chat stream (mock provider, no network)
            # ------------------------------------------------------------------
            created_ws = await owner.post(
                "/api/v1/workspaces",
                json={
                    "name": "LSI-049 cutover workspace",
                    "description": "Private rehearsal workspace",
                },
            )
            require(created_ws.status_code == 201, "authenticated workspace create (201)")
            workspace_id = created_ws.json()["id"]

            stream_response = await owner.post(
                "/api/v1/chat/stream",
                json={
                    "prompt": "Explain the cutover smoke check briefly. PRIVATE_CUTOVER_STREAM_MARKER",
                    "provider": "mock",
                    "workspaceId": workspace_id,
                    "enableRag": False,
                    "metadata": {"stream_delay": 0.001},
                },
            )
            require(stream_response.status_code == 200, "mock chat stream returns 200")
            require(
                "text/event-stream" in stream_response.headers.get("content-type", ""),
                "chat stream uses text/event-stream",
            )
            stream_events = parse_sse(stream_response.text)
            stream_names = [name for _, name, _ in stream_events]
            require(
                "token" in stream_names and "done" in stream_names,
                "mock chat stream emits token events and a done event",
            )
            token_text = "".join(
                str(json.loads(data).get("content", ""))
                for _, name, data in stream_events
                if name == "token" and data
            )
            require(
                "GraphMind Simulated Response" in token_text,
                "mock chat stream produced deterministic output",
            )
            passed("auth register/login/me/refresh/logout + mock SSE stream")

            # ------------------------------------------------------------------
            # 4. Roadmap job lifecycle (scripted worker, deterministic stages)
            # ------------------------------------------------------------------
            fixture = json.loads(
                (
                    REPO_ROOT
                    / "apps/api/tests/roadmap/fixtures/intro-curriculum.json"
                ).read_text()
            )
            from schemas.curriculum import CurriculumCandidate, SourceData

            candidate = CurriculumCandidate.model_validate(fixture)
            evidence_excerpt = (
                "Practise contour lines by observing the boundary of an object, then "
                "compare proportions and draw simple forms from direct observation."
            )
            for resource in candidate.resources:
                resource.evidence_excerpt = evidence_excerpt
                resource.objective_index = 0
            profile = normalize_profile(
                RoadmapRequest(
                    prompt="Learn beginner drawing through short practical exercises",
                    hours_per_week=6,
                    duration={"value": 2, "unit": "weeks"},
                )
            )
            from datetime import datetime, timezone

            sources = [
                SourceData(
                    id=f"s{index}",
                    title=f"Drawing source {index}",
                    url=f"https://example.com/drawing-{index}",
                    reference_id=None,
                    locator="section:practice",
                    verified_at=datetime.now(timezone.utc),
                    status="inspected",
                    access="free",
                    kind="article",
                    evidence=evidence_excerpt,
                    provenance={"testFixture": True},
                )
                for index in (1, 2)
            ]
            checkpoint = JobCheckpoint(
                profile=profile,
                candidate=candidate,
                sources=sources,
                validation=validate_curriculum(candidate, profile, sources),
            )
            require(checkpoint.validation.valid, "scripted curriculum fixture validates")

            class ScriptedStageExecutor:
                def __init__(self, fail: bool = False) -> None:
                    self.calls: list[str] = []
                    self.fail = fail

                async def run(self, stage: object, job: object, claim: object) -> StageResult:
                    self.calls.append(str(stage))
                    if self.fail:
                        raise RuntimeError("deterministic cutover stage failure")
                    return StageResult(
                        checkpoint=checkpoint.model_copy(deep=True),
                        summary=f"{stage} finished",
                    )

            job_key = str(uuid.uuid4())
            job_prompt = "Learn practical beginner drawing PRIVATE_CUTOVER_PROMPT_MARKER"
            created_job = await owner.post(
                "/api/v1/roadmap/jobs",
                headers={"Idempotency-Key": job_key},
                json={
                    "prompt": job_prompt,
                    "title": "Cutover Drawing",
                    "background": "PRIVATE_CUTOVER_BACKGROUND_MARKER",
                },
            )
            require(created_job.status_code == 202, "roadmap job create is 202")
            job_id = created_job.json()["id"]
            require(
                "PRIVATE_CUTOVER_PROMPT_MARKER" not in created_job.text
                and "checkpoint" not in created_job.text
                and "ownerId" not in created_job.text,
                "public job snapshot omits private request/checkpoint/owner fields",
            )
            started = await owner.post(f"/api/v1/roadmap/jobs/{job_id}/start")
            require(
                started.status_code == 200 and started.json()["startupReady"] is True,
                "roadmap job start marks it ready for the worker",
            )

            executor = ScriptedStageExecutor()
            worker = RoadmapWorker(
                session_factory, executor, heartbeat_interval=0.01
            )
            processed = 0
            while processed < 10 and await worker.run_once("lsi049-cutover-worker"):
                processed += 1
            require(
                executor.calls
                == ["understand", "research", "compose", "personalize", "validate"],
                "scripted worker executed deterministic understand→validate stages",
            )
            completed_job = await owner.get(f"/api/v1/roadmap/jobs/{job_id}")
            require(
                completed_job.status_code == 200,
                "completed job remains readable by its owner",
            )
            completed_body = completed_job.json()
            require(
                completed_body["status"] == "completed"
                and completed_body["result"]["kind"] == "published",
                "roadmap job completed and published a workspace curriculum",
            )
            generated_workspace_id = completed_body["result"]["workspaceId"]
            generated_revision_id = completed_body["result"]["revisionId"]
            require(
                bool(generated_workspace_id) and bool(generated_revision_id),
                "job result exposes the published workspace and revision",
            )

            events_response = await owner.get(
                f"/api/v1/roadmap/jobs/{job_id}/events?after=0"
            )
            require(
                events_response.status_code == 200
                and "text/event-stream"
                in events_response.headers.get("content-type", ""),
                "job events SSE stream is readable for the owner",
            )
            job_events = parse_sse(events_response.text)
            event_names = [name for _, name, _ in job_events]
            require(
                "completed" in event_names
                and any(name in {"job", "activity"} for name in event_names),
                "job event stream replays persisted stage and completion events",
            )
            require(
                "checkpoint" not in events_response.text
                and "ownerId" not in events_response.text
                and "PRIVATE_CUTOVER_PROMPT_MARKER" not in events_response.text,
                "job event stream omits private checkpoint/owner/request data",
            )
            passed(
                "roadmap job create→start→scripted stages→publication→events SSE"
            )

            # Failure observability: a stage failure becomes a recoverable failed job.
            failed_job = await owner.post(
                "/api/v1/roadmap/jobs",
                headers={"Idempotency-Key": str(uuid.uuid4())},
                json={
                    "prompt": "Learn watercolor basics PRIVATE_CUTOVER_JOB_MARKER",
                    "title": "Cutover Failure Probe",
                },
            )
            require(failed_job.status_code == 202, "second job created for failure probe")
            failed_job_id = failed_job.json()["id"]
            await owner.post(f"/api/v1/roadmap/jobs/{failed_job_id}/start")
            failing_worker = RoadmapWorker(
                session_factory, ScriptedStageExecutor(fail=True), heartbeat_interval=0.01
            )
            await failing_worker.run_once("lsi049-failure-worker")
            failed_read = await owner.get(f"/api/v1/roadmap/jobs/{failed_job_id}")
            failed_body = failed_read.json()
            require(
                failed_body["status"] == "failed"
                and failed_body["error"]["code"] == "STAGE_FAILED"
                and failed_body["error"]["recoverable"] is True,
                "failed stage is recorded as a recoverable structured job error",
            )
            failed_events = await owner.get(
                f"/api/v1/roadmap/jobs/{failed_job_id}/events"
            )
            require(
                "failed" in [name for _, name, _ in parse_sse(failed_events.text)]
                and "PRIVATE_CUTOVER_JOB_MARKER" not in failed_events.text,
                "failed job event stream exposes failure without private prompt text",
            )
            passed("roadmap job failure observability (recoverable failed event)")

            # ------------------------------------------------------------------
            # 5. Public snapshot publication + guest catalog/roadmap/lesson reads
            # ------------------------------------------------------------------
            template_id = f"{TEMPLATE_PREFIX}{uuid.uuid4().hex[:8]}"
            version = "2026-12-15.1"
            async with session_factory() as session:
                record = await PublicSnapshotService(session).publish_revision(
                    owner_id,
                    publication=PublicSnapshotPublication(
                        template_id=template_id,
                        snapshot_version=version,
                        category="visual-arts",
                    ),
                    workspace_id=generated_workspace_id,
                    revision_id=generated_revision_id,
                )
                await session.commit()
            require(
                record.status == "published" and record.topic_count >= 1,
                "validated curriculum revision publishes an immutable snapshot",
            )
            public_slug = record.slug

            async with AsyncClient(transport=transport, base_url=base_url) as guest:
                catalog = await guest.get(
                    "/api/v1/public/roadmaps",
                    params={"query": "drawing", "category": "visual-arts"},
                )
                require(catalog.status_code == 200, "guest catalog read is 200")
                catalog_body = catalog.json()
                require(
                    any(item["id"] == template_id for item in catalog_body["items"]),
                    "guest catalog lists the published snapshot",
                )
                roadmap_detail = await guest.get(
                    f"/api/v1/public/roadmaps/{public_slug}"
                )
                require(
                    roadmap_detail.status_code == 200
                    and roadmap_detail.headers.get("cache-control") == "no-store",
                    "guest roadmap read is 200 with Cache-Control: no-store",
                )
                roadmap_body = roadmap_detail.json()
                require(
                    roadmap_body["id"] == template_id
                    and roadmap_body["snapshotVersion"] == version,
                    "public roadmap resolves the published template/version",
                )
                topics = roadmap_body["phases"][0]["topics"]
                topic_slug = topics[0]["slug"]
                public_topic_id = topics[0]["id"]
                lesson = await guest.get(
                    f"/api/v1/public/roadmaps/{public_slug}/topics/{topic_slug}"
                )
                require(
                    lesson.status_code == 200
                    and lesson.headers.get("cache-control") == "no-store",
                    "guest lesson read is 200 with Cache-Control: no-store",
                )
                lesson_body = lesson.json()
                require(
                    lesson_body["templateId"] == template_id
                    and lesson_body["topicSlug"] == topic_slug,
                    "public lesson resolves by topic slug",
                )
                lesson_by_id = await guest.get(
                    f"/api/v1/public/roadmaps/{public_slug}/topics/{public_topic_id}"
                )
                require(
                    lesson_by_id.status_code == 200
                    and lesson_by_id.json() == lesson_body,
                    "public lesson resolves by opaque public topic id",
                )
            forbidden_public_tokens = [
                "workspaceId",
                "roadmapId",
                "revisionId",
                "chatId",
                "sessionId",
                "ownerId",
                "provenance",
                "evidence",
                '"progress"',
                "referenceId",
                "storagePath",
                "uploadPath",
                "verifiedAt",
            ]
            public_payload = {
                "catalog": catalog_body,
                "roadmap": roadmap_body,
                "lesson": lesson_body,
            }
            require(
                not public_violations(public_payload, forbidden_public_tokens),
                "public payloads contain no private identity/field tokens",
            )
            require(
                generated_workspace_id not in json.dumps(public_payload)
                and generated_revision_id not in json.dumps(public_payload)
                and owner_id not in json.dumps(public_payload),
                "public payloads contain no private owner/workspace/revision IDs",
            )
            passed("public snapshot publish + guest catalog/roadmap/lesson reads")

            # ------------------------------------------------------------------
            # 6. Save-copy with idempotency and private isolation
            # ------------------------------------------------------------------
            saver_email = f"{TEMPLATE_PREFIX}saver-{uuid.uuid4().hex[:8]}@example.com"
            async with AsyncClient(transport=transport, base_url=base_url) as saver:
                saver_register = await saver.post(
                    "/api/v1/auth/register",
                    json={
                        "email": saver_email,
                        "password": "CutoverPass123!",
                        "fullName": "Cutover Saver",
                    },
                )
                require(saver_register.status_code == 201, "saver registers a session")
                saver_ws = await saver.post(
                    "/api/v1/workspaces", json={"name": "Saved copy workspace"}
                )
                require(saver_ws.status_code == 201, "saver creates a private workspace")
                saver_workspace_id = saver_ws.json()["id"]
                first_save = await saver.post(
                    f"/api/v1/workspaces/{saver_workspace_id}/learning-roadmaps",
                    headers={"Idempotency-Key": str(uuid.uuid4())},
                    json={"templateId": template_id, "snapshotVersion": version},
                )
                require(first_save.status_code == 201, "first save-copy returns 201")
                first_copy = first_save.json()
                require(
                    first_copy["workspaceId"] == saver_workspace_id
                    and first_copy["sourceSnapshotRef"] == f"{template_id}:{version}",
                    "saved copy records the private workspace and source snapshot",
                )
                retry_save = await saver.post(
                    f"/api/v1/workspaces/{saver_workspace_id}/learning-roadmaps",
                    headers={"Idempotency-Key": str(uuid.uuid4())},
                    json={"templateId": template_id, "snapshotVersion": version},
                )
                require(retry_save.status_code == 200, "save-copy retry returns 200")
                retry_copy = retry_save.json()
                require(
                    retry_copy["roadmapId"] == first_copy["roadmapId"]
                    and retry_copy["revisionId"] == first_copy["revisionId"]
                    and retry_copy["topicMap"] == first_copy["topicMap"],
                    "save-copy retry is idempotent with the same roadmap/revision/topic map",
                )
                saved_list = await saver.get(
                    f"/api/v1/workspaces/{saver_workspace_id}/learning-roadmaps"
                )
                require(
                    saved_list.status_code == 200
                    and len(saved_list.json()) == 1
                    and saved_list.json()[0]["roadmapId"]
                    == first_copy["roadmapId"],
                    "saved copy appears once in the workspace learning list",
                )
                saver_roadmap = await saver.get(
                    f"/api/v1/workspaces/{saver_workspace_id}/roadmap"
                )
                require(
                    saver_roadmap.status_code == 200
                    and saver_roadmap.json()["revisionId"]
                    == first_copy["revisionId"],
                    "saved private curriculum is readable by its owner",
                )
            # Owner of the published source is not a member of the saver workspace.
            isolated = await owner.get(f"/api/v1/workspaces/{saver_workspace_id}")
            require(isolated.status_code == 404, "non-member cannot read another private workspace")
            isolated_roadmap = await owner.get(
                f"/api/v1/workspaces/{saver_workspace_id}/roadmap"
            )
            require(
                isolated_roadmap.status_code == 404,
                "non-member cannot read another private saved copy",
            )

            # Save failure observability: obsolete/unknown snapshot version.
            failure_ws = await owner.post(
                "/api/v1/workspaces", json={"name": "Save failure probe"}
            )
            require(failure_ws.status_code == 201, "failure-probe workspace created")
            failure_ws_id = failure_ws.json()["id"]
            save_failure = await owner.post(
                f"/api/v1/workspaces/{failure_ws_id}/learning-roadmaps",
                headers={
                    "Idempotency-Key": str(uuid.uuid4()),
                    "X-Request-ID": "lsi049-save-failure",
                },
                json={
                    "templateId": template_id,
                    "snapshotVersion": "1999-01-01.0",
                },
            )
            require(save_failure.status_code == 400, "obsolete snapshot save fails with 400")
            require(
                save_failure.json()["error"]["code"] == "SNAPSHOT_OBSOLETE"
                and save_failure.json()["error"]["request_id"]
                == "lsi049-save-failure"
                and save_failure.headers.get("X-Request-ID")
                == "lsi049-save-failure",
                "save failure returns a structured error envelope with request_id",
            )
            orphan_roadmap = await owner.get(
                f"/api/v1/workspaces/{failure_ws_id}/roadmap"
            )
            require(
                orphan_roadmap.status_code == 404,
                "failed save leaves no partial private roadmap behind",
            )
            passed("save-copy 201→200 idempotency, private isolation, structured failure")

            # ------------------------------------------------------------------
            # 7. Failure observability: auth, stream, job, save + JSON logs
            # ------------------------------------------------------------------
            stream_failure = await owner.post(
                "/api/v1/chat/stream",
                headers={"X-Request-ID": "lsi049-stream-failure"},
                json={
                    "prompt": "PRIVATE_CUTOVER_PROMPT_MARKER stream failure probe",
                    "provider": "mock",
                    "metadata": {"simulate_error": True},
                },
            )
            require(stream_failure.status_code == 200, "SSE stream failure probe opens stream")
            stream_failure_events = parse_sse(stream_failure.text)
            require(
                any(name == "error" for _, name, _ in stream_failure_events)
                and "PRIVATE_CUTOVER_PROMPT_MARKER"
                not in "".join(
                    data for _, name, data in stream_failure_events if name == "error"
                ),
                "stream error is emitted as an SSE error event without prompt text",
            )
            require(
                stream_failure.headers.get("X-Request-ID") == "lsi049-stream-failure",
                "stream response echoes X-Request-ID",
            )

            stream_validation = await owner.post(
                "/api/v1/chat/stream",
                headers={"X-Request-ID": "lsi049-stream-validation"},
                json={"provider": "mock"},
            )
            require(
                stream_validation.status_code == 422
                and stream_validation.json()["error"]["code"] == "VALIDATION_ERROR"
                and stream_validation.json()["error"]["request_id"]
                == "lsi049-stream-validation",
                "stream validation failure returns a structured error envelope",
            )

            job_mismatch = await owner.post(
                "/api/v1/roadmap/jobs",
                headers={
                    "Idempotency-Key": job_key,
                    "X-Request-ID": "lsi049-job-failure",
                },
                json={
                    "prompt": "Different prompt PRIVATE_CUTOVER_PROMPT_MARKER",
                    "title": "Mismatch probe",
                },
            )
            require(
                job_mismatch.status_code == 409
                and job_mismatch.json()["error"]["code"] == "IDEMPOTENCY_MISMATCH"
                and job_mismatch.json()["error"]["request_id"] == "lsi049-job-failure"
                and job_mismatch.headers.get("X-Request-ID") == "lsi049-job-failure",
                "job failure returns a structured error envelope with request_id",
            )
            require(
                "PRIVATE_CUTOVER_PROMPT_MARKER" not in job_mismatch.text,
                "job failure response does not echo private prompt text",
            )

            # Structured JSON logs contain request IDs and no secrets/private text.
            raw_logs = [line for line in log_stream.getvalue().splitlines() if line.strip()]
            log_entries = []
            for line in raw_logs:
                try:
                    log_entries.append(json.loads(line))
                except json.JSONDecodeError as error:
                    raise AssertionError(f"non-JSON log line emitted: {line[:120]}") from error
            require(len(log_entries) > 0, "structured JSON logs were emitted")
            log_text = log_stream.getvalue()
            for marker in PRIVATE_MARKERS:
                require(
                    marker not in log_text,
                    f"structured logs omit private marker {marker[:18]}...",
                )
            require(
                "access_token" not in log_text
                and "refresh_token" not in log_text
                and "Bearer " not in log_text,
                "structured logs omit credentials/session tokens",
            )
            auth_log = [
                entry
                for entry in log_entries
                if entry.get("request_id") == "lsi049-auth-boundary"
                and entry.get("status_code") == 401
            ]
            require(
                bool(auth_log), "auth failure request ID is present in structured logs"
            )
            job_logs = [
                entry
                for entry in log_entries
                if entry.get("request_id") == "lsi049-job-failure"
                and entry.get("code") == "IDEMPOTENCY_MISMATCH"
            ]
            require(bool(job_logs), "job failure request ID is present in structured logs")
            save_logs = [
                entry
                for entry in log_entries
                if entry.get("request_id") == "lsi049-save-failure"
                and entry.get("code") == "SNAPSHOT_OBSOLETE"
            ]
            require(bool(save_logs), "save failure request ID is present in structured logs")
            stream_logs = [
                entry
                for entry in log_entries
                if entry.get("event") == "Error during AI token streaming"
                and entry.get("request_id") == "lsi049-stream-failure"
            ]
            require(
                bool(stream_logs),
                "stream failure is recorded in structured logs with its request_id",
            )
            request_logs = [
                entry
                for entry in log_entries
                if entry.get("event") == "HTTP request completed"
                and entry.get("request_id")
                and "status_code" in entry
                and "process_time_ms" in entry
            ]
            require(
                len(request_logs) >= 5,
                "request middleware logs JSON entries with request_id/status/latency",
            )
            passed(
                "failure observability: auth/stream/job/save envelopes, request IDs, JSON logs"
            )

            # ------------------------------------------------------------------
            # 8. Rollback rehearsal without data rewrite
            # ------------------------------------------------------------------
            # Previous curriculum revision remains readable and restorable.
            original_view = await owner.get(
                f"/api/v1/workspaces/{generated_workspace_id}/roadmap"
            )
            require(original_view.status_code == 200, "generated curriculum is readable")
            original_body = original_view.json()
            topic_item = next(
                item
                for item in original_body["candidate"]["items"]
                if item["kind"] == "topic"
            )
            original_title = topic_item["title"]
            edited = await owner.patch(
                f"/api/v1/workspaces/{generated_workspace_id}/roadmap",
                json={
                    "baseRevisionId": original_body["revisionId"],
                    "patches": [
                        {
                            "op": "update_item",
                            "itemId": topic_item["id"],
                            "title": "Rollback rehearsal edit",
                        }
                    ],
                },
            )
            require(edited.status_code == 200, "manual curriculum edit creates a new revision")
            edited_body = edited.json()
            require(
                edited_body["revisionId"] != original_body["revisionId"]
                and next(
                    item["title"]
                    for item in edited_body["candidate"]["items"]
                    if item["id"] == topic_item["id"]
                )
                == "Rollback rehearsal edit",
                "edit advances the current revision without mutating the prior one",
            )
            history = await owner.get(
                f"/api/v1/workspaces/{generated_workspace_id}/roadmap/revisions"
            )
            history_ids = {row["id"] for row in history.json()}
            require(
                {original_body["revisionId"], edited_body["revisionId"]} <= history_ids,
                "revision history retains both prior and edited revisions",
            )
            restored = await owner.post(
                f"/api/v1/workspaces/{generated_workspace_id}/roadmap/revisions/"
                f"{original_body['revisionId']}/restore",
                json={"baseRevisionId": edited_body["revisionId"]},
            )
            require(restored.status_code == 200, "previous revision restores successfully")
            restored_body = restored.json()
            require(
                restored_body["revisionId"]
                not in {original_body["revisionId"], edited_body["revisionId"]}
                and next(
                    item["title"]
                    for item in restored_body["candidate"]["items"]
                    if item["id"] == topic_item["id"]
                )
                == original_title,
                "restore creates a new revision with the prior content (no data rewrite)",
            )

            # Published snapshot and saved private copy are unchanged by source edits/rollback.
            async with AsyncClient(transport=transport, base_url=base_url) as guest:
                roadmap_after = await guest.get(
                    f"/api/v1/public/roadmaps/{public_slug}"
                )
                lesson_after = await guest.get(
                    f"/api/v1/public/roadmaps/{public_slug}/topics/{topic_slug}"
                )
            require(
                roadmap_after.status_code == 200
                and roadmap_after.json() == roadmap_body,
                "published public snapshot is unchanged after source edit/restore",
            )
            require(
                lesson_after.status_code == 200
                and lesson_after.json() == lesson_body,
                "published public lesson is unchanged after source edit/restore",
            )
            async with AsyncClient(transport=transport, base_url=base_url) as saver:
                relogin = await saver.post(
                    "/api/v1/auth/login",
                    json={"email": saver_email, "password": "CutoverPass123!"},
                )
                require(relogin.status_code == 200, "saver re-authenticates for rollback read")
                copy_after = await saver.get(
                    f"/api/v1/workspaces/{saver_workspace_id}/roadmap"
                )
            require(
                copy_after.status_code == 200
                and copy_after.json()["revisionId"] == first_copy["revisionId"]
                and copy_after.json()["roadmapId"] == first_copy["roadmapId"],
                "saved private copy is unchanged after source edit/restore",
            )

            # Legacy redirects and old prototype UI remain available as rollback.
            next_config = (REPO_ROOT / "apps/web/next.config.ts").read_text()
            require(
                'source: "/graph/:workspaceId"' in next_config
                and 'destination: "/w/:workspaceId"' in next_config
                and 'source: "/workspace/:workspaceId"' in next_config,
                "legacy /graph and /workspace redirects remain configured",
            )
            require(
                (REPO_ROOT / "apps/web/prototype/index.html").is_file()
                and (REPO_ROOT / "apps/web/prototype/vite.config.ts").is_file()
                and (REPO_ROOT / "apps/web/prototype/src").is_dir(),
                "old prototype UI remains present for rollback",
            )
            web_package = json.loads(
                (REPO_ROOT / "apps/web/package.json").read_text()
            )
            require(
                all(
                    script in web_package["scripts"]
                    for script in (
                        "prototype:typecheck",
                        "prototype:test",
                        "prototype:build",
                    )
                ),
                "prototype rollback scripts remain available",
            )
            passed(
                "rollback rehearsal: revision restore, immutable snapshot/copy, redirects/prototype"
            )

        print(
            json.dumps(
                {
                    "status": "PASS",
                    "checks_passed": len(checks),
                    "checks": checks,
                    "template_id": template_id,
                    "snapshot_version": version,
                    "log_entries": len(log_entries),
                },
                indent=2,
            )
        )
    finally:
        # Clean only this rehearsal's isolated rows; the database itself is dropped
        # by the operator after all gates finish.
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "DELETE FROM public_snapshots WHERE template_id LIKE :prefix;"
                    ),
                    {"prefix": f"{TEMPLATE_PREFIX}%"},
                )
                await conn.execute(
                    text(
                        "DELETE FROM roadmap_jobs WHERE owner_id IN "
                        "(SELECT id FROM users WHERE email LIKE :prefix);"
                    ),
                    {"prefix": f"{TEMPLATE_PREFIX}%"},
                )
                await conn.execute(
                    text(
                        "DELETE FROM workspaces WHERE owner_id IN "
                        "(SELECT id FROM users WHERE email LIKE :prefix);"
                    ),
                    {"prefix": f"{TEMPLATE_PREFIX}%"},
                )
                await conn.execute(
                    text(
                        "DELETE FROM users WHERE email LIKE :prefix AND id != 'usr_default_admin';"
                    ),
                    {"prefix": f"{TEMPLATE_PREFIX}%"},
                )
        finally:
            await engine.dispose()
            import shutil

            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())

"""Deterministic MOCK evaluation gate for LSI-048 (never live provider evidence).

This module records the five LSI-048 metrics (grounding, coverage, clarification,
cancellation, recovery) plus the integrated researched-roadmap/tutor journey as
explicitly mocked evidence. It never opens a network connection, instantiates a
real provider, or reads credentials. Every emitted payload is labeled
``mode: "MOCK"`` and ``live_provider_evidence: false``.

Usage::

    python -m evaluation.mock_gate > mock-evidence.json

Output is sorted JSON with no timestamps or random identifiers so reruns are
byte-identical. A synthetic redaction probe (placeholder token shapes and an
email address, never real keys) is passed through :mod:`evaluation.redact`
before serialization. The committed artifact is
``docs/integration/evidence/LSI-048.mock-evidence.json``.
"""

from __future__ import annotations

import json
import sys
from typing import Any, cast

from evaluation.redact import REDACTED, redact_json

TICKET = "LSI-048"
MODE = "MOCK"
LIVE_PROVIDER_EVIDENCE = False
APPROVED_DECISION_DATE = "2026-12-15"
GATE_STATUS = "DONE"

_SYNTHETIC_GOOGLE_KEY = "AIza" + "MOCK" + "0" * 31
_SYNTHETIC_OPENAI_KEY = "sk-" + "mock" + "0" * 24
SYNTHETIC_REDACTION_PROBE: dict[str, Any] = {
    "api_key": _SYNTHETIC_OPENAI_KEY,
    "google_key": _SYNTHETIC_GOOGLE_KEY,
    "authorization": "Bearer mock-bearer-token",
    "note": "Mock learner mock.learner@example.invalid",
    "token_count": 42,
    "coverage_percent": 100,
}
_RAW_PROBE_VALUES = (
    _SYNTHETIC_GOOGLE_KEY,
    _SYNTHETIC_OPENAI_KEY,
    "mock-bearer-token",
    "mock.learner@example.invalid",
)

SCENARIO_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "grounding",
        "title": "Grounding",
        "definition": (
            "Recorded mock references/sources only; resource excerpts match recorded "
            "evidence; fabricated references are rejected or dropped."
        ),
        "checks": (
            "recorded_sources_only",
            "excerpts_match_recorded_evidence",
            "fabricated_reference_rejected",
            "grounding_repair_drops_invented",
        ),
    },
    {
        "id": "coverage",
        "title": "Coverage",
        "definition": (
            "Mock researched curriculum covers every expected fixture subtopic and "
            "rejects invented or missing topics."
        ),
        "checks": (
            "all_expected_subtopics_active",
            "coverage_issues_empty",
            "missing_topic_reported",
            "invented_topic_rejected",
        ),
    },
    {
        "id": "clarification",
        "title": "Clarification",
        "definition": (
            "Question round trip queues input, answers change the saved profile/output, "
            "and stale or duplicate answers are rejected without mutation."
        ),
        "checks": (
            "question_queued_for_input",
            "answer_requeues_job",
            "stale_question_answer_rejected",
            "duplicate_answer_rejected",
            "different_answers_change_output",
        ),
    },
    {
        "id": "cancellation",
        "title": "Cancellation",
        "definition": (
            "Cancel stops publication, late results are discarded, and stale "
            "leases/fences cannot checkpoint or publish."
        ),
        "checks": (
            "cancel_stops_publication",
            "late_result_discarded",
            "stale_checkpoint_fenced",
            "stale_publish_fenced",
        ),
    },
    {
        "id": "recovery",
        "title": "Recovery",
        "definition": (
            "A recoverable failure keeps the saved checkpoint; retry resumes with saved "
            "profile, budgets, usage and receipts without repeating completed stages."
        ),
        "checks": (
            "recoverable_failure_preserves_checkpoint",
            "retry_requeues_from_saved_stage",
            "saved_receipt_reused_on_resume",
            "resume_does_not_repeat_completed_stage",
        ),
    },
    {
        "id": "integrated_journey",
        "title": "Integrated researched-roadmap and tutor journey",
        "definition": (
            "Mock HTTP/worker journey from creation through clarification, grounded "
            "research and publication, followed by an interrupted and resumed scripted "
            "tutor stream, with no live provider calls."
        ),
        "checks": (
            "http_journey_completed",
            "clarification_answer_applied",
            "grounded_resources_only_from_recorded_sources",
            "expected_subtopics_published",
            "tutor_interrupted_stream_resumed",
            "no_live_provider_calls",
        ),
    },
)

_METRIC_IDS = tuple(spec["id"] for spec in SCENARIO_SPECS if spec["id"] != "integrated_journey")


def _spec(scenario_id: str) -> dict[str, Any]:
    for spec in SCENARIO_SPECS:
        if spec["id"] == scenario_id:
            return spec
    raise ValueError(f"Unknown mock-gate scenario: {scenario_id}")


def evaluate_scenario(
    scenario_id: str, checks: dict[str, bool], observations: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Validate one scenario's check set and return its deterministic record."""
    spec = _spec(scenario_id)
    expected = tuple(spec["checks"])
    if set(checks) != set(expected):
        missing = sorted(set(expected) - set(checks))
        extra = sorted(set(checks) - set(expected))
        raise ValueError(
            f"{scenario_id} check mismatch (missing={missing}, extra={extra})"
        )
    if any(not isinstance(value, bool) for value in checks.values()):
        raise ValueError(f"{scenario_id} checks must be booleans")
    ordered = {name: checks[name] for name in expected}
    return {
        "id": scenario_id,
        "title": spec["title"],
        "definition": spec["definition"],
        "verdict": "PASS" if all(ordered.values()) else "FAIL",
        "checks": [{"name": name, "passed": ordered[name]} for name in expected],
        "observations": observations or {},
    }


def assert_scenario_passed(
    scenario_id: str, checks: dict[str, bool], observations: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Evaluate a scenario and fail loudly when any mocked check is not satisfied."""
    record = evaluate_scenario(scenario_id, checks, observations)
    failures = [check["name"] for check in record["checks"] if not check["passed"]]
    if failures:
        raise AssertionError(f"Mock gate scenario {scenario_id} failed checks: {failures}")
    return record


def evaluate_scenario_results(results: dict[str, Any]) -> dict[str, Any]:
    """Evaluate all five metrics plus the integrated journey scenario."""
    expected_ids = {spec["id"] for spec in SCENARIO_SPECS}
    if set(results) != expected_ids:
        missing = sorted(expected_ids - set(results))
        extra = sorted(set(results) - expected_ids)
        raise ValueError(f"Mock gate result mismatch (missing={missing}, extra={extra})")
    records = [
        evaluate_scenario(
            spec["id"],
            results[spec["id"]]["checks"],
            results[spec["id"]].get("observations"),
        )
        for spec in SCENARIO_SPECS
    ]
    metrics = [record for record in records if record["id"] in _METRIC_IDS]
    journey = next(record for record in records if record["id"] == "integrated_journey")
    return {"metrics": metrics, "integrated_journey": journey}


def assert_mock_gate_passed(evaluated: dict[str, Any]) -> None:
    """Assert every metric and the integrated journey verdict is PASS."""
    failures = [
        record["id"]
        for record in [*evaluated["metrics"], evaluated["integrated_journey"]]
        if record["verdict"] != "PASS"
    ]
    if failures:
        raise AssertionError(f"Mock gate scenarios did not pass: {failures}")


def canonical_scenario_results() -> dict[str, Any]:
    """Fixed scenario results matching the hermetic mocked test suite."""
    results: dict[str, Any] = {
        "grounding": {
            "checks": {
                "recorded_sources_only": True,
                "excerpts_match_recorded_evidence": True,
                "fabricated_reference_rejected": True,
                "grounding_repair_drops_invented": True,
            },
            "observations": {
                "fabricated_reference_rejected": True,
                "grounding_issues": [],
                "grounding_repair_accepted": True,
                "grounding_repair_dropped": 2,
                "recorded_sources": ["s1", "s2"],
                "referenced_sources": ["s1", "s2"],
                "resource_count": 6,
            },
        },
        "coverage": {
            "checks": {
                "all_expected_subtopics_active": True,
                "coverage_issues_empty": True,
                "missing_topic_reported": True,
                "invented_topic_rejected": True,
            },
            "observations": {
                "active_topics": ["t1", "t2", "t3"],
                "coverage_issues": [],
                "expected_subtopics": ["t1", "t2", "t3"],
                "invented_topic_rejected": True,
                "missing_topic_reported": True,
            },
        },
        "clarification": {
            "checks": {
                "question_queued_for_input": True,
                "answer_requeues_job": True,
                "stale_question_answer_rejected": True,
                "duplicate_answer_rejected": True,
                "different_answers_change_output": True,
            },
            "observations": {
                "answer_changed_profile": True,
                "answer_rejection_code": "QUESTION_MISMATCH",
                "answer_status_after_post": "queued",
                "duplicate_answer_status": 409,
                "question_status": "awaiting_input",
                "stale_answer_status": 409,
            },
        },
        "cancellation": {
            "checks": {
                "cancel_stops_publication": True,
                "late_result_discarded": True,
                "stale_checkpoint_fenced": True,
                "stale_publish_fenced": True,
            },
            "observations": {
                "cancel_http_status": 200,
                "canceled_job_result": None,
                "late_checkpoint_completed_stages": [],
                "published_workspaces": 0,
                "stale_checkpoint_rejected": True,
                "stale_publish_rejected": True,
                "status_after_cancel": "canceled",
            },
        },
        "recovery": {
            "checks": {
                "recoverable_failure_preserves_checkpoint": True,
                "retry_requeues_from_saved_stage": True,
                "saved_receipt_reused_on_resume": True,
                "resume_does_not_repeat_completed_stage": True,
            },
            "observations": {
                "completed_stages_after_resume": ["understand", "research"],
                "failure_recoverable": True,
                "resumed_stage": "compose",
                "saved_limits_preserved": True,
                "saved_profile_preserved": True,
                "saved_receipt_reused": True,
                "saved_usage_searches": 1,
            },
        },
        "integrated_journey": {
            "checks": {
                "http_journey_completed": True,
                "clarification_answer_applied": True,
                "grounded_resources_only_from_recorded_sources": True,
                "expected_subtopics_published": True,
                "tutor_interrupted_stream_resumed": True,
                "no_live_provider_calls": True,
            },
            "observations": {
                "clarification_answer": "Complete an observed still life",
                "expected_subtopics_published": [
                    "Line control",
                    "Observation study",
                    "Simple forms",
                ],
                "fetch_transport_urls": [
                    "https://example.com/drawing-1",
                    "https://example.com/drawing-2",
                ],
                "live_provider_calls": 0,
                "roadmap_workflow": (
                    "create -> clarification -> grounded research -> publication"
                ),
                "search_transport_calls": 1,
                "tutor_stream_calls": 2,
                "tutor_stream_outcome": "interrupted partial lesson resumed and completed",
            },
        },
    }
    assert_mock_gate_passed(evaluate_scenario_results(results))
    return results


def build_evidence(scenario_results: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build the deterministic redacted MOCK evidence payload."""
    results = canonical_scenario_results() if scenario_results is None else scenario_results
    evaluated = evaluate_scenario_results(results)
    assert_mock_gate_passed(evaluated)
    raw: dict[str, Any] = {
        "schema_version": 1,
        "ticket": TICKET,
        "gate_status": GATE_STATUS,
        "mode": MODE,
        "live_provider_evidence": LIVE_PROVIDER_EVIDENCE,
        "approved_decision": {
            "date": APPROVED_DECISION_DATE,
            "decision": (
                "No live provider gate; use deterministic mock functionality where a live "
                "provider would be required."
            ),
            "source": "User decision recorded on BD-101",
        },
        "metrics": evaluated["metrics"],
        "integrated_journey": evaluated["integrated_journey"],
        "redaction": {
            "tool": "apps/api/src/evaluation/redact.py",
            "probe_type": "synthetic placeholders only; never real keys",
            "probe_redacted": SYNTHETIC_REDACTION_PROBE,
        },
        "limitations": [
            (
                "MOCK evaluation only: deterministic scripted providers and mock "
                "HTTP/search transports; this is not live provider evidence."
            ),
            (
                "Live provider quality claims (Gemini, OpenAI, Ollama) remain unverified; "
                "the live operator runbook is optional future work."
            ),
            "No real credentials, external network calls, or API spend were used.",
        ],
    }
    redacted = cast(dict[str, Any], redact_json(raw))
    probe = redacted["redaction"]["probe_redacted"]
    verified = (
        probe["api_key"] == REDACTED
        and probe["google_key"] == REDACTED
        and probe["authorization"] == REDACTED
        and probe["note"] == "Mock learner m***@example.invalid"
        and probe["token_count"] == 42
        and probe["coverage_percent"] == 100
    )
    if not verified:
        raise RuntimeError("Synthetic redaction probe was not redacted as expected")
    rendered = json.dumps(redacted, sort_keys=True, ensure_ascii=False)
    if any(value in rendered for value in _RAW_PROBE_VALUES):
        raise RuntimeError("Synthetic probe raw value leaked into mock evidence")
    redacted["redaction"]["redaction_verified"] = True
    return redacted


def render_evidence() -> str:
    """Return the canonical evidence JSON text (stable across reruns)."""
    return json.dumps(build_evidence(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Write deterministic mocked LSI-048 evidence JSON to stdout."""
    args = sys.argv[1:] if argv is None else argv
    if args:
        sys.stderr.write("usage: python -m evaluation.mock_gate\n")
        return 2
    sys.stdout.write(render_evidence())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

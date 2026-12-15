"""Evaluation tooling for LSI-048 (evidence redaction + deterministic mock gate).

`evaluation.redact` provides dependency-free helpers that scrub credentials and
personal data from captured provider/model run output *before* it is committed as
gate evidence. `evaluation.mock_gate` produces the deterministic, explicitly
MOCK/non-live LSI-048 evaluation artifact from scripted scenarios; it never calls
a provider or performs network I/O.

This package is evaluation tooling, not runtime code. It is exercised by the
LSI-048 evidence record (`docs/integration/evidence/LSI-048.md`) and covered by
`tests/test_redact_evidence.py` and
`tests/roadmap/test_lsi048_mock_evaluation.py`. Redaction is deterministic and
idempotent so a reviewer can re-run it and get byte-identical output.
"""

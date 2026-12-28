import math
from datetime import datetime, timedelta, timezone

import pytest
from services import fsrs
from services.fsrs import (
    DEFAULT_WEIGHTS,
    FsrsCardState,
    FsrsValidationError,
    initial_difficulty,
    initial_stability,
    next_difficulty,
    next_interval_days,
    normalize_rating,
    retrievability,
    schedule_review,
)

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)


def test_default_weights_are_fsrs5_and_parameterizable() -> None:
    assert len(DEFAULT_WEIGHTS) == 19
    assert DEFAULT_WEIGHTS[0] <= DEFAULT_WEIGHTS[1] <= DEFAULT_WEIGHTS[2] <= DEFAULT_WEIGHTS[3]
    doubled = list(DEFAULT_WEIGHTS)
    doubled[0] = DEFAULT_WEIGHTS[0] * 2
    assert initial_stability(1, doubled) == pytest.approx(
        initial_stability(1, DEFAULT_WEIGHTS) * 2
    )
    with pytest.raises(FsrsValidationError):
        schedule_review(None, "good", NOW, weights=DEFAULT_WEIGHTS[:5])


def test_initial_stability_and_difficulty_follow_rating_bounds() -> None:
    stabilities = [initial_stability(rating) for rating in (1, 2, 3, 4)]
    assert stabilities == sorted(stabilities)
    assert stabilities[0] > 0

    difficulties = [initial_difficulty(rating) for rating in (1, 2, 3, 4)]
    assert difficulties == sorted(difficulties, reverse=True)
    assert all(1.0 <= value <= 10.0 for value in difficulties)
    assert initial_difficulty(4) >= 1.0


def test_retrievability_formula_and_decay() -> None:
    stability = 10.0
    assert retrievability(0.0, stability) == pytest.approx(1.0)
    assert retrievability(stability, stability) == pytest.approx(0.9, abs=1e-9)
    assert retrievability(2 * stability, stability) < retrievability(stability, stability)
    assert 0.0 <= retrievability(1000.0, stability) <= 1.0
    assert retrievability(-5.0, stability) == pytest.approx(1.0)
    with pytest.raises(FsrsValidationError):
        retrievability(1.0, 0.0)


def test_next_interval_targets_desired_retention() -> None:
    for stability in (0.5, 3.0, 20.0):
        assert next_interval_days(stability, 0.9) == pytest.approx(stability, rel=1e-9)
        assert next_interval_days(stability, 0.8) > next_interval_days(stability, 0.9)
    assert next_interval_days(1e-9, 0.9) == fsrs.MIN_INTERVAL_DAYS
    with pytest.raises(FsrsValidationError):
        next_interval_days(3.0, 0.0)


def test_difficulty_mean_reversion_and_clamping() -> None:
    easy_anchor = initial_difficulty(4)
    high = next_difficulty(10.0, 4)
    low = next_difficulty(1.0, 1)
    assert 1.0 <= high <= 10.0
    assert 1.0 <= low <= 10.0
    assert high < 10.0
    assert next_difficulty(easy_anchor, 3) == pytest.approx(easy_anchor, abs=0.5)


def test_new_card_schedule_is_deterministic_and_orders_intervals() -> None:
    again = schedule_review(None, "again", NOW)
    hard = schedule_review(None, "hard", NOW)
    good = schedule_review(None, "good", NOW)
    easy = schedule_review(None, "easy", NOW)
    assert again == schedule_review(None, "again", NOW)
    assert again.interval_days <= fsrs.MAX_AGAIN_INTERVAL_DAYS
    assert again.due_at > NOW
    assert hard.interval_days < good.interval_days < easy.interval_days
    assert again.state == "learning"
    assert again.lapses == 1 and again.reps == 1
    assert good.state == "review" and good.lapses == 0 and good.reps == 1
    assert 1.0 <= good.difficulty <= 10.0
    assert good.stability == pytest.approx(initial_stability(3))
    assert good.due_at == NOW + timedelta(days=good.interval_days)
    assert good.retrievability_at_review == pytest.approx(1.0)


def test_existing_card_success_and_failure_updates() -> None:
    state = FsrsCardState(
        difficulty=5.0,
        stability=10.0,
        due_at=NOW,
        last_review_at=NOW - timedelta(days=10),
        reps=3,
        lapses=0,
        state="review",
    )
    elapsed = 10.0
    expected_recall = retrievability(elapsed, state.stability)

    good = schedule_review(state, "good", NOW)
    easy = schedule_review(state, "easy", NOW)
    again = schedule_review(state, "again", NOW)

    assert good.elapsed_days == pytest.approx(elapsed)
    assert good.retrievability_at_review == pytest.approx(expected_recall)
    assert good.stability > state.stability
    assert easy.stability > good.stability
    assert good.reps == 4 and good.lapses == 0
    assert good.state == "review"
    assert good.difficulty != state.difficulty
    assert 1.0 <= good.difficulty <= 10.0

    assert again.stability <= state.stability
    assert again.reps == 4 and again.lapses == 1
    assert again.state == "relearning"
    assert again.interval_days <= fsrs.MAX_AGAIN_INTERVAL_DAYS
    assert again.due_at > NOW


def test_same_day_success_uses_short_term_stability() -> None:
    state = FsrsCardState(
        difficulty=5.0,
        stability=4.0,
        due_at=NOW,
        last_review_at=NOW - timedelta(hours=6),
        reps=1,
        lapses=0,
        state="review",
    )
    good = schedule_review(state, "good", NOW)
    expected = 4.0 * math.exp(DEFAULT_WEIGHTS[17] * (3 - 3 + DEFAULT_WEIGHTS[18]))
    assert good.stability == pytest.approx(expected)


def test_schedule_review_is_clock_injectable_and_timezone_aware() -> None:
    with pytest.raises(FsrsValidationError):
        schedule_review(None, "good", datetime(2026, 12, 15, 12, 0, 0))
    offset = timezone(timedelta(hours=5, minutes=30))
    local_now = datetime(2026, 12, 15, 17, 30, 0, tzinfo=offset)
    scheduled = schedule_review(None, "good", local_now)
    assert scheduled.last_review_at == NOW
    assert scheduled.due_at == NOW + timedelta(days=scheduled.interval_days)

    state = FsrsCardState(
        difficulty=5.0,
        stability=10.0,
        due_at=NOW,
        last_review_at=NOW.replace(tzinfo=None),
        reps=1,
        lapses=0,
        state="review",
    )
    with pytest.raises(FsrsValidationError):
        schedule_review(state, "good", NOW)
    earlier_state = FsrsCardState(
        difficulty=5.0,
        stability=10.0,
        due_at=NOW,
        last_review_at=NOW,
        reps=1,
        lapses=0,
        state="review",
    )
    clock_skew = schedule_review(earlier_state, "good", NOW - timedelta(days=1))
    assert clock_skew.elapsed_days == 0.0


@pytest.mark.parametrize(
    ("value", "expected"),
    [("again", 1), ("HARD", 2), (" good ", 3), ("easy", 4), (1, 1), (4, 4), ("2", 2)],
)
def test_normalize_rating_accepts_api_strings(value: object, expected: int) -> None:
    assert normalize_rating(value) == expected  # type: ignore[arg-type]


@pytest.mark.parametrize("value", ["unknown", "", 0, 5, True])
def test_normalize_rating_rejects_invalid_values(value: object) -> None:
    with pytest.raises(FsrsValidationError):
        normalize_rating(value)  # type: ignore[arg-type]

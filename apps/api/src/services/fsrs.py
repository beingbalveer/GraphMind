"""Deterministic FSRS-5 spaced-repetition scheduler.

All functions are pure: callers pass an explicit timezone-aware ``now`` and the
default FSRS-5 weights, so tests and production share identical math and never
consult the wall clock inside this module.

The implementation follows the publicly documented FSRS-5 family:

* Retrievability: ``R(t, S) = (1 + 19/81 * t / S) ** -0.5``.
* Next interval at desired retention ``r``:
  ``I = S / FACTOR * (r ** (1 / DECAY) - 1)`` (equals ``S`` at 0.90).
* Initial stability / difficulty are weight-indexed per rating (1–4).
* Difficulty clamps to [1, 10] and mean-reverts toward the Easy initial value.
* Successful reviews grow stability from recall probability and rating;
  failures replace stability with the bounded post-lapse formula.
* Same-day successful reviews use the FSRS-5 short-term stability formula
  (weights w17/w18); failures always use the failure formula.

The scheduler intentionally avoids fuzzing so tests are deterministic.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Sequence

# FSRS-5 default weights (w0..w18).
DEFAULT_WEIGHTS: tuple[float, ...] = (
    0.40255,
    1.18385,
    3.173,
    15.69105,
    7.1949,
    0.5345,
    1.4604,
    0.0046,
    1.54575,
    0.1192,
    1.01925,
    1.9395,
    0.11,
    0.29605,
    2.2698,
    0.2315,
    2.9898,
    0.51655,
    0.6621,
)

DECAY = -0.5
FACTOR = 19.0 / 81.0
DESIRED_RETENTION = 0.9
MIN_DIFFICULTY = 1.0
MAX_DIFFICULTY = 10.0
MIN_STABILITY = 0.1
MIN_INTERVAL_DAYS = 10.0 / 1440.0  # 10 minutes: a graded Again card leaves today's queue.
MAX_AGAIN_INTERVAL_DAYS = 1.0
SECONDS_PER_DAY = 86400.0

RATING_VALUES: dict[str, int] = {
    "again": 1,
    "hard": 2,
    "good": 3,
    "easy": 4,
}
RATING_NAMES: dict[int, str] = {value: key for key, value in RATING_VALUES.items()}


class FsrsValidationError(ValueError):
    """Raised when scheduler inputs or weights are invalid."""


@dataclass(frozen=True)
class FsrsCardState:
    """The subset of persisted review state required to schedule the next review."""

    difficulty: float
    stability: float
    due_at: datetime
    last_review_at: datetime
    reps: int
    lapses: int
    state: str


@dataclass(frozen=True)
class FsrsSchedule:
    """Deterministic result of grading a card at a specific instant."""

    difficulty: float
    stability: float
    retrievability_at_review: float
    due_at: datetime
    last_review_at: datetime
    reps: int
    lapses: int
    state: str
    elapsed_days: float
    scheduled_days: float
    interval_days: float


def normalize_rating(value: str | int) -> int:
    """Normalize an API string rating or numeric FSRS rating to 1..4."""
    if isinstance(value, bool):
        raise FsrsValidationError("Rating must be again, hard, good, easy or 1..4")
    if isinstance(value, int):
        if 1 <= value <= 4:
            return value
        raise FsrsValidationError("Rating must be between 1 and 4")
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in RATING_VALUES:
            return RATING_VALUES[normalized]
        if normalized.isdigit() and 1 <= int(normalized) <= 4:
            return int(normalized)
    raise FsrsValidationError("Rating must be again, hard, good, easy or 1..4")


def rating_name(rating: int) -> str:
    """Return the lowercase API name for a numeric rating."""
    normalized = normalize_rating(rating)
    return RATING_NAMES[normalized]


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def _require_utc(value: datetime, label: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise FsrsValidationError(f"{label} must be a timezone-aware datetime")
    return value.astimezone(timezone.utc)


def _require_weights(weights: Sequence[float]) -> tuple[float, ...]:
    if len(weights) < 19:
        raise FsrsValidationError("FSRS-5 scheduling requires 19 weights")
    return tuple(float(weight) for weight in weights)


def _require_retention(desired_retention: float) -> float:
    retention = float(desired_retention)
    if not 0.0 < retention <= 1.0:
        raise FsrsValidationError("desired_retention must be in (0, 1]")
    return retention


def initial_stability(rating: int, weights: Sequence[float] = DEFAULT_WEIGHTS) -> float:
    """Initial stability S0 for a first review with rating 1..4."""
    normalized = normalize_rating(rating)
    resolved = _require_weights(weights)
    return max(resolved[normalized - 1], MIN_STABILITY)


def initial_difficulty(rating: int, weights: Sequence[float] = DEFAULT_WEIGHTS) -> float:
    """Initial difficulty D0 for a first review, clamped to [1, 10]."""
    normalized = normalize_rating(rating)
    resolved = _require_weights(weights)
    raw = resolved[4] - math.exp(resolved[5] * (normalized - 1)) + 1.0
    return _clamp(raw, MIN_DIFFICULTY, MAX_DIFFICULTY)


def retrievability(
    elapsed_days: float,
    stability: float,
) -> float:
    """Probability of recall after ``elapsed_days`` given stability."""
    if stability <= 0 or not math.isfinite(stability):
        raise FsrsValidationError("stability must be a positive finite number")
    days = max(0.0, float(elapsed_days))
    return _clamp((1.0 + FACTOR * days / stability) ** DECAY, 0.0, 1.0)


def next_interval_days(
    stability: float,
    desired_retention: float = DESIRED_RETENTION,
) -> float:
    """Days until recall probability drops to ``desired_retention``."""
    if stability <= 0 or not math.isfinite(stability):
        raise FsrsValidationError("stability must be a positive finite number")
    retention = _require_retention(desired_retention)
    raw = stability / FACTOR * (retention ** (1.0 / DECAY) - 1.0)
    return max(raw, MIN_INTERVAL_DAYS)


def next_difficulty(
    difficulty: float,
    rating: int,
    weights: Sequence[float] = DEFAULT_WEIGHTS,
) -> float:
    """Update difficulty with rating-based adjustment and mean reversion."""
    normalized = normalize_rating(rating)
    resolved = _require_weights(weights)
    previous = _clamp(float(difficulty), MIN_DIFFICULTY, MAX_DIFFICULTY)
    easy_anchor = initial_difficulty(4, resolved)
    adjusted = previous - resolved[6] * (normalized - 3)
    updated = resolved[7] * easy_anchor + (1.0 - resolved[7]) * adjusted
    return _clamp(updated, MIN_DIFFICULTY, MAX_DIFFICULTY)


def _success_stability(
    stability: float,
    difficulty: float,
    recall: float,
    rating: int,
    weights: tuple[float, ...],
) -> float:
    hard_penalty = weights[15] if rating == 2 else 1.0
    easy_bonus = weights[16] if rating == 4 else 1.0
    growth = (
        math.exp(weights[8])
        * (11.0 - difficulty)
        * (stability ** (-weights[9]))
        * (math.exp(weights[10] * (1.0 - recall)) - 1.0)
        * hard_penalty
        * easy_bonus
    )
    return max(stability * (1.0 + growth), MIN_STABILITY)


def _failure_stability(
    stability: float,
    difficulty: float,
    recall: float,
    weights: tuple[float, ...],
) -> float:
    lapsed = (
        weights[11]
        * (difficulty ** (-weights[12]))
        * ((stability + 1.0) ** weights[13] - 1.0)
        * math.exp(weights[14] * (1.0 - recall))
    )
    return max(min(lapsed, stability), MIN_STABILITY)


def _short_term_stability(
    stability: float,
    rating: int,
    weights: tuple[float, ...],
) -> float:
    return max(stability * math.exp(weights[17] * (rating - 3 + weights[18])), MIN_STABILITY)


def schedule_review(
    state: FsrsCardState | None,
    rating: str | int,
    now: datetime,
    *,
    weights: Sequence[float] = DEFAULT_WEIGHTS,
    desired_retention: float = DESIRED_RETENTION,
) -> FsrsSchedule:
    """Compute the next FSRS schedule for a new (``None``) or reviewed card."""
    normalized_rating = normalize_rating(rating)
    resolved_weights = _require_weights(weights)
    retention = _require_retention(desired_retention)
    reviewed_at = _require_utc(now, "now")

    if state is None:
        difficulty = initial_difficulty(normalized_rating, resolved_weights)
        stability = initial_stability(normalized_rating, resolved_weights)
        elapsed_days = 0.0
        recall_at_review = 1.0
        reps = 1
        lapses = 1 if normalized_rating == 1 else 0
        next_state = "learning" if normalized_rating == 1 else "review"
    else:
        last_review_at = _require_utc(state.last_review_at, "last_review_at")
        elapsed_days = max(0.0, (reviewed_at - last_review_at).total_seconds() / SECONDS_PER_DAY)
        previous_stability = max(float(state.stability), MIN_STABILITY)
        previous_difficulty = _clamp(
            float(state.difficulty), MIN_DIFFICULTY, MAX_DIFFICULTY
        )
        recall_at_review = retrievability(elapsed_days, previous_stability)
        difficulty = next_difficulty(previous_difficulty, normalized_rating, resolved_weights)
        if normalized_rating == 1:
            stability = _failure_stability(
                previous_stability,
                previous_difficulty,
                recall_at_review,
                resolved_weights,
            )
        elif elapsed_days < 1.0:
            stability = _short_term_stability(
                previous_stability, normalized_rating, resolved_weights
            )
        else:
            stability = _success_stability(
                previous_stability,
                previous_difficulty,
                recall_at_review,
                normalized_rating,
                resolved_weights,
            )
        reps = state.reps + 1
        lapses = state.lapses + (1 if normalized_rating == 1 else 0)
        if normalized_rating == 1:
            next_state = "relearning" if state.state != "learning" else "learning"
        else:
            next_state = "review"

    interval_days = next_interval_days(stability, retention)
    if normalized_rating == 1:
        interval_days = min(
            max(interval_days, MIN_INTERVAL_DAYS),
            MAX_AGAIN_INTERVAL_DAYS,
        )
    else:
        interval_days = max(interval_days, MIN_INTERVAL_DAYS)

    due_at = reviewed_at + timedelta(days=interval_days)
    return FsrsSchedule(
        difficulty=difficulty,
        stability=stability,
        retrievability_at_review=recall_at_review,
        due_at=due_at,
        last_review_at=reviewed_at,
        reps=reps,
        lapses=lapses,
        state=next_state,
        elapsed_days=elapsed_days,
        scheduled_days=interval_days,
        interval_days=interval_days,
    )

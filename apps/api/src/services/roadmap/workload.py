import heapq
import math
from datetime import date, datetime, timezone

from schemas.curriculum import (
    CurriculumCandidate,
    CurriculumItemData,
    LearningProfile,
    RoadmapRequest,
    WeeklySession,
)


class WorkloadError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def utc_today() -> date:
    """Server UTC calendar date: the authoritative source for unlock boundaries."""
    return datetime.now(timezone.utc).date()


def has_deadline(profile: RoadmapRequest | LearningProfile) -> bool:
    return profile.target_date is not None and profile.daily_minutes is not None


def deadline_days(profile: RoadmapRequest | LearningProfile) -> int | None:
    if profile.start_date is None or profile.target_date is None:
        return None
    return (profile.target_date - profile.start_date).days + 1


def capacity_minutes(profile: RoadmapRequest | LearningProfile) -> int | None:
    """Total study capacity. A deadline uses actual days, not week-rounded capacity."""
    if has_deadline(profile):
        days = deadline_days(profile)
        if days is not None and profile.daily_minutes is not None:
            return days * profile.daily_minutes
        return None
    if profile.study_weeks is not None and profile.weekly_minutes is not None:
        return profile.study_weeks * profile.weekly_minutes
    return None


def normalize_profile(request: RoadmapRequest, *, today: date | None = None) -> LearningProfile:
    if has_deadline(request):
        start = getattr(request, "start_date", None) or today or utc_today()
        assert request.target_date is not None and request.daily_minutes is not None
        days = (request.target_date - start).days + 1
        if days < 1 or days > 366:
            raise WorkloadError("INVALID_DEADLINE")
        weeks = math.ceil(days / 7)
        if not 1 <= weeks <= 104:
            raise WorkloadError("INVALID_DEADLINE")
        return LearningProfile(
            **request.model_dump(exclude={"outcome"}),
            start_date=start,
            study_weeks=weeks,
            weekly_minutes=request.daily_minutes * 7,
            outcome=request.outcome or request.prompt,
        )
    weeks = (
        request.duration.value * (4 if request.duration.unit == "months" else 1)
        if request.duration
        else None
    )
    return LearningProfile(
        **request.model_dump(exclude={"outcome"}),
        study_weeks=int(weeks) if weeks is not None else None,
        weekly_minutes=int(request.hours_per_week * 60)
        if request.hours_per_week is not None
        else None,
        outcome=request.outcome or request.prompt,
    )


def selected_core_topics(candidate: CurriculumCandidate) -> list[CurriculumItemData]:
    items = {i.id: i for i in candidate.items}
    parents = {r.target_id: r.source_id for r in candidate.relations if r.kind == "contains"}
    choices = {c.choice_id: c.selected_id for c in candidate.choices}

    def included(item: CurriculumItemData) -> bool:
        visited: set[str] = set()
        current: CurriculumItemData | None = item
        while current:
            if current.id in visited or current.path != "core" or current.participation != "active":
                return False
            visited.add(current.id)
            parent = items.get(parents.get(current.id, ""))
            if parent and parent.kind == "choice" and choices.get(parent.id) != current.id:
                return False
            current = parent
        return True

    topics = {i.id: i for i in candidate.items if i.kind == "topic" and included(i)}

    def hierarchy_rank(key: str) -> tuple[tuple[int, str], ...]:
        rank: list[tuple[int, str]] = []
        seen: set[str] = set()
        current = items.get(key)
        while current and current.id not in seen:
            seen.add(current.id)
            rank.append((current.order, current.id))
            current = items.get(parents.get(current.id, ""))
        return tuple(reversed(rank))

    incoming = {key: 0 for key in topics}
    outgoing: dict[str, set[str]] = {key: set() for key in topics}
    for relation in candidate.relations:
        if (
            relation.kind not in {"prerequisite", "recommended_next"}
            or relation.source_id not in topics
            or relation.target_id not in topics
        ):
            continue
        if relation.target_id not in outgoing[relation.source_id]:
            outgoing[relation.source_id].add(relation.target_id)
            incoming[relation.target_id] += 1
    ready = [(hierarchy_rank(key), key) for key, count in incoming.items() if not count]
    heapq.heapify(ready)
    result = []
    while ready:
        _, key = heapq.heappop(ready)
        result.append(topics[key])
        for target in sorted(outgoing[key]):
            incoming[target] -= 1
            if not incoming[target]:
                heapq.heappush(ready, (hierarchy_rank(target), target))
    if len(result) != len(topics):
        raise WorkloadError("ORDER_CYCLE")
    return result


def schedule_core(candidate: CurriculumCandidate, profile: LearningProfile) -> list[WeeklySession]:
    if profile.weekly_minutes is None:
        return []
    if profile.weekly_minutes < 1:
        raise WorkloadError("INVALID_WEEKLY_CAPACITY")
    sessions: list[WeeklySession] = []
    week, used = 1, 0
    for topic in selected_core_topics(candidate):
        remaining = topic.estimate_minutes or 0
        sequence = 0
        while remaining:
            if len(sessions) >= 10000:
                raise WorkloadError("SCHEDULE_LIMIT")
            available = profile.weekly_minutes - used
            if not available:
                week, used = week + 1, 0
                available = profile.weekly_minutes
            minutes = min(remaining, available)
            sessions.append(
                WeeklySession(week=week, topic_id=topic.id, sequence=sequence, minutes=minutes)
            )
            remaining, used, sequence = remaining - minutes, used + minutes, sequence + 1
    return sessions

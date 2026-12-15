"""Workspace-scoped review queue, FSRS grading, stats, and decay alerts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, cast

from models.flashcard import (
    FlashcardModel,
    FlashcardReviewModel,
    FlashcardReviewStateModel,
)
from models.roadmap import CurriculumTopicOrigin, Roadmap
from models.workspace import NodeModel
from schemas.review import (
    DecayAlert,
    DecayAlertsResponse,
    FlashcardSchedule,
    RatingDistribution,
    ReviewGradeResponse,
    ReviewQueueCard,
    ReviewQueueResponse,
    ReviewRating,
    ReviewStatsResponse,
    ReviewSummaryResponse,
    UpcomingReviewBucket,
)
from services import fsrs
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_DECAY_THRESHOLD = 0.70
DEFAULT_STALE_DAYS = 14
UPCOMING_DAYS = 7


class ReviewError(Exception):
    pass


class ReviewCardNotFoundError(ReviewError):
    pass


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Review timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


def _day_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def _elapsed_days(now: datetime, since: datetime) -> float:
    return max(0.0, (now - since).total_seconds() / fsrs.SECONDS_PER_DAY)


def _excerpt(content: str, limit: int = 160) -> str:
    collapsed = " ".join((content or "").split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1].rstrip() + "…"


def _schedule_payload(
    flashcard_id: str,
    state: FlashcardReviewStateModel,
    now: datetime,
) -> FlashcardSchedule:
    current_retrievability = fsrs.retrievability(
        _elapsed_days(now, _utc(state.last_review_at)),
        state.stability,
    )
    return FlashcardSchedule(
        flashcard_id=flashcard_id,
        difficulty=state.difficulty,
        stability=state.stability,
        retrievability=current_retrievability,
        due_at=state.due_at,
        last_review_at=state.last_review_at,
        reps=state.reps,
        lapses=state.lapses,
        state=state.state,
        elapsed_days=state.elapsed_days,
        scheduled_days=state.scheduled_days,
    )


async def _load_node_map(
    db: AsyncSession, workspace_id: str
) -> dict[str, tuple[str | None, str]]:
    rows = (
        await db.execute(
            select(NodeModel.id, NodeModel.parent_id, NodeModel.content).where(
                NodeModel.workspace_id == workspace_id
            )
        )
    ).all()
    return {row[0]: (row[1], row[2] or "") for row in rows}


def _resolve_chat_id(node_id: str, node_map: dict[str, tuple[str | None, str]]) -> str | None:
    current: str | None = node_id
    seen: set[str] = set()
    while current is not None and current in node_map:
        if current in seen:
            return None
        seen.add(current)
        parent_id = node_map[current][0]
        if parent_id is None or parent_id not in node_map:
            return current
        current = parent_id
    return None


class ReviewService:
    @classmethod
    async def _count_state_rows(
        cls, db: AsyncSession, workspace_id: str
    ) -> list[FlashcardReviewStateModel]:
        result = await db.execute(
            select(FlashcardReviewStateModel).where(
                FlashcardReviewStateModel.workspace_id == workspace_id
            )
        )
        return list(result.scalars().all())

    @classmethod
    async def _build_decay_alerts(
        cls,
        db: AsyncSession,
        workspace_id: str,
        now: datetime,
        threshold: float,
        stale_days: int,
        *,
        include_topics: bool,
    ) -> list[DecayAlert]:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold must be between 0 and 1")
        if stale_days < 1:
            raise ValueError("stale_days must be at least 1")

        cards = list(
            (
                await db.execute(
                    select(FlashcardModel).where(FlashcardModel.workspace_id == workspace_id)
                )
            )
            .scalars()
            .all()
        )
        states = await cls._count_state_rows(db, workspace_id)
        state_by_card = {state.flashcard_id: state for state in states}
        node_map = await _load_node_map(db, workspace_id)
        _, day_end = _day_bounds(now)

        cards_by_node: dict[str, list[FlashcardModel]] = {}
        for card in cards:
            cards_by_node.setdefault(card.source_node_id, []).append(card)

        at_risk: dict[str, list[dict[str, Any]]] = {}
        for card in cards:
            state = state_by_card.get(card.id)
            if state is None:
                continue
            last_review_at = _utc(state.last_review_at)
            elapsed = _elapsed_days(now, last_review_at)
            current_r = fsrs.retrievability(elapsed, state.stability)
            stale = elapsed >= float(stale_days)
            below = current_r < threshold
            if not (stale or below):
                continue
            if card.source_node_id not in node_map:
                continue
            at_risk.setdefault(card.source_node_id, []).append(
                {
                    "card": card,
                    "state": state,
                    "retrievability": current_r,
                    "elapsed_days": elapsed,
                    "stale": stale,
                    "below_threshold": below,
                    "last_review_at": last_review_at,
                }
            )

        topic_map: dict[str, set[str]] = {}
        if include_topics and at_risk:
            origin_rows = (
                await db.execute(
                    select(
                        CurriculumTopicOrigin.source_node_id,
                        CurriculumTopicOrigin.source_chat_id,
                        CurriculumTopicOrigin.topic_id,
                    )
                    .join(Roadmap, Roadmap.id == CurriculumTopicOrigin.roadmap_id)
                    .where(Roadmap.workspace_id == workspace_id)
                )
            ).all()
            node_ids = set(at_risk.keys())
            for source_node_id, source_chat_id, topic_id in origin_rows:
                if source_node_id in node_ids:
                    topic_map.setdefault(source_node_id, set()).add(topic_id)
                if source_chat_id in node_ids:
                    topic_map.setdefault(source_chat_id, set()).add(topic_id)

        alerts: list[DecayAlert] = []
        for node_id, entries in at_risk.items():
            _parent_id, content = node_map[node_id]
            node_cards = cards_by_node.get(node_id, [])
            due_cards = 0
            for card in node_cards:
                state = state_by_card.get(card.id)
                if state is None or _utc(state.due_at) <= day_end:
                    due_cards += 1
            min_retrievability = min(entry["retrievability"] for entry in entries)
            days_since_review = max(entry["elapsed_days"] for entry in entries)
            last_review_at = min(entry["last_review_at"] for entry in entries)
            excerpt_source = content
            if not excerpt_source.strip():
                excerpt_source = entries[0]["card"].question
            alerts.append(
                DecayAlert(
                    node_id=node_id,
                    chat_id=_resolve_chat_id(node_id, node_map),
                    excerpt=_excerpt(excerpt_source),
                    min_retrievability=min_retrievability,
                    days_since_review=days_since_review,
                    due_cards=due_cards,
                    total_cards=len(node_cards),
                    at_risk_cards=len(entries),
                    topic_ids=sorted(topic_map.get(node_id, set())),
                    flashcard_ids=sorted(entry["card"].id for entry in entries),
                    is_stale=any(entry["stale"] for entry in entries),
                    below_threshold=any(entry["below_threshold"] for entry in entries),
                    last_review_at=last_review_at,
                )
            )
        alerts.sort(key=lambda alert: (alert.min_retrievability, alert.node_id))
        return alerts

    @classmethod
    async def get_summary(
        cls,
        db: AsyncSession,
        workspace_id: str,
        now: datetime,
        *,
        threshold: float = DEFAULT_DECAY_THRESHOLD,
        stale_days: int = DEFAULT_STALE_DAYS,
    ) -> ReviewSummaryResponse:
        as_of = _utc(now)
        day_start, day_end = _day_bounds(as_of)

        total_cards = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(FlashcardModel)
                    .where(FlashcardModel.workspace_id == workspace_id)
                )
            ).scalar_one()
        )
        states = await cls._count_state_rows(db, workspace_id)
        reviewed_cards = len(states)
        new_cards = max(total_cards - reviewed_cards, 0)
        due_today = new_cards + sum(1 for state in states if _utc(state.due_at) <= day_end)
        overdue = sum(1 for state in states if _utc(state.due_at) < as_of)
        next_due_candidates = [
            _utc(state.due_at) for state in states if _utc(state.due_at) > as_of
        ]
        next_due_at = min(next_due_candidates) if next_due_candidates else None

        reviewed_today = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(FlashcardReviewModel)
                    .where(
                        FlashcardReviewModel.workspace_id == workspace_id,
                        FlashcardReviewModel.reviewed_at >= day_start,
                        FlashcardReviewModel.reviewed_at < day_end,
                    )
                )
            ).scalar_one()
        )
        total_reviews = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(FlashcardReviewModel)
                    .where(FlashcardReviewModel.workspace_id == workspace_id)
                )
            ).scalar_one()
        )
        alerts = await cls._build_decay_alerts(
            db,
            workspace_id,
            as_of,
            threshold,
            stale_days,
            include_topics=False,
        )
        return ReviewSummaryResponse(
            workspace_id=workspace_id,
            due_today=due_today,
            overdue=overdue,
            total_cards=total_cards,
            reviewed_today=reviewed_today,
            total_reviews=total_reviews,
            at_risk=len(alerts),
            next_due_at=next_due_at,
            as_of=as_of,
        )

    @classmethod
    async def get_queue(
        cls,
        db: AsyncSession,
        workspace_id: str,
        now: datetime,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> ReviewQueueResponse:
        as_of = _utc(now)
        _, day_end = _day_bounds(as_of)
        join_condition = and_(
            FlashcardReviewStateModel.flashcard_id == FlashcardModel.id,
            FlashcardReviewStateModel.workspace_id == FlashcardModel.workspace_id,
        )
        due_filter = or_(
            FlashcardReviewStateModel.flashcard_id.is_(None),
            FlashcardReviewStateModel.due_at <= day_end,
        )
        total = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(FlashcardModel)
                    .outerjoin(FlashcardReviewStateModel, join_condition)
                    .where(FlashcardModel.workspace_id == workspace_id, due_filter)
                )
            ).scalar_one()
        )
        overdue = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(FlashcardReviewStateModel)
                    .where(
                        FlashcardReviewStateModel.workspace_id == workspace_id,
                        FlashcardReviewStateModel.due_at < as_of,
                    )
                )
            ).scalar_one()
        )
        ordering_bucket = case(
            (FlashcardReviewStateModel.flashcard_id.is_(None), 2),
            (FlashcardReviewStateModel.due_at < as_of, 0),
            else_=1,
        )
        rows = (
            await db.execute(
                select(FlashcardModel, FlashcardReviewStateModel)
                .outerjoin(FlashcardReviewStateModel, join_condition)
                .where(FlashcardModel.workspace_id == workspace_id, due_filter)
                .order_by(
                    ordering_bucket,
                    FlashcardReviewStateModel.due_at.asc().nulls_last(),
                    FlashcardModel.created_at.asc(),
                    FlashcardModel.id.asc(),
                )
                .offset(offset)
                .limit(limit)
            )
        ).all()
        node_map = await _load_node_map(db, workspace_id)
        items: list[ReviewQueueCard] = []
        for card, state in rows:
            node_info = node_map.get(card.source_node_id)
            excerpt = _excerpt(node_info[1]) if node_info and node_info[1] else None
            if state is None:
                items.append(
                    ReviewQueueCard(
                        id=card.id,
                        workspace_id=card.workspace_id,
                        source_node_id=card.source_node_id,
                        chat_id=_resolve_chat_id(card.source_node_id, node_map),
                        source_excerpt=excerpt,
                        question=card.question,
                        answer=card.answer,
                        position=card.position,
                        created_at=card.created_at,
                        updated_at=card.updated_at,
                        is_new=True,
                        is_due=True,
                        overdue_days=0.0,
                        due_at=None,
                        schedule=None,
                    )
                )
                continue
            due_at = _utc(state.due_at)
            is_due = due_at <= as_of
            items.append(
                ReviewQueueCard(
                    id=card.id,
                    workspace_id=card.workspace_id,
                    source_node_id=card.source_node_id,
                    chat_id=_resolve_chat_id(card.source_node_id, node_map),
                    source_excerpt=excerpt,
                    question=card.question,
                    answer=card.answer,
                    position=card.position,
                    created_at=card.created_at,
                    updated_at=card.updated_at,
                    is_new=False,
                    is_due=is_due,
                    overdue_days=_elapsed_days(as_of, due_at) if due_at < as_of else 0.0,
                    due_at=due_at,
                    schedule=_schedule_payload(card.id, state, as_of),
                )
            )
        return ReviewQueueResponse(
            workspace_id=workspace_id,
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            due_today=total,
            overdue=overdue,
            as_of=as_of,
        )

    @classmethod
    async def grade_card(
        cls,
        db: AsyncSession,
        workspace_id: str,
        flashcard_id: str,
        rating: str | int,
        now: datetime,
    ) -> ReviewGradeResponse:
        as_of = _utc(now)
        rating_code = fsrs.normalize_rating(rating)
        card = await db.scalar(
            select(FlashcardModel)
            .where(
                FlashcardModel.id == flashcard_id,
                FlashcardModel.workspace_id == workspace_id,
            )
            .with_for_update()
        )
        if card is None:
            raise ReviewCardNotFoundError(
                f"Card '{flashcard_id}' not found in workspace '{workspace_id}'"
            )
        state = await db.scalar(
            select(FlashcardReviewStateModel)
            .where(
                FlashcardReviewStateModel.flashcard_id == card.id,
                FlashcardReviewStateModel.workspace_id == workspace_id,
            )
            .with_for_update()
        )
        previous_state = (
            fsrs.FsrsCardState(
                difficulty=state.difficulty,
                stability=state.stability,
                due_at=state.due_at,
                last_review_at=state.last_review_at,
                reps=state.reps,
                lapses=state.lapses,
                state=state.state,
            )
            if state is not None
            else None
        )
        schedule = fsrs.schedule_review(previous_state, rating_code, as_of)

        difficulty_before = state.difficulty if state is not None else None
        stability_before = state.stability if state is not None else None
        if state is None:
            state = FlashcardReviewStateModel(
                flashcard_id=card.id,
                workspace_id=workspace_id,
                difficulty=schedule.difficulty,
                stability=schedule.stability,
                retrievability=schedule.retrievability_at_review,
                due_at=schedule.due_at,
                last_review_at=as_of,
                reps=schedule.reps,
                lapses=schedule.lapses,
                state=schedule.state,
                elapsed_days=schedule.elapsed_days,
                scheduled_days=schedule.scheduled_days,
            )
            db.add(state)
        else:
            state.difficulty = schedule.difficulty
            state.stability = schedule.stability
            state.retrievability = schedule.retrievability_at_review
            state.due_at = schedule.due_at
            state.last_review_at = as_of
            state.reps = schedule.reps
            state.lapses = schedule.lapses
            state.state = schedule.state
            state.elapsed_days = schedule.elapsed_days
            state.scheduled_days = schedule.scheduled_days

        db.add(
            FlashcardReviewModel(
                workspace_id=workspace_id,
                flashcard_id=card.id,
                rating=rating_code,
                reviewed_at=as_of,
                elapsed_days=schedule.elapsed_days,
                scheduled_days=schedule.scheduled_days,
                retrievability_at_review=schedule.retrievability_at_review,
                difficulty_before=difficulty_before,
                stability_before=stability_before,
                difficulty_after=schedule.difficulty,
                stability_after=schedule.stability,
                next_due_at=schedule.due_at,
            )
        )
        await db.flush()

        current_retrievability = fsrs.retrievability(0.0, schedule.stability)
        schedule_payload = FlashcardSchedule(
            flashcard_id=card.id,
            difficulty=schedule.difficulty,
            stability=schedule.stability,
            retrievability=current_retrievability,
            due_at=schedule.due_at,
            last_review_at=as_of,
            reps=schedule.reps,
            lapses=schedule.lapses,
            state=schedule.state,
            elapsed_days=schedule.elapsed_days,
            scheduled_days=schedule.scheduled_days,
        )
        return ReviewGradeResponse(
            workspace_id=workspace_id,
            flashcard_id=card.id,
            rating=cast(ReviewRating, fsrs.rating_name(rating_code)),
            reviewed_at=as_of,
            next_due_at=schedule.due_at,
            interval_days=schedule.interval_days,
            elapsed_days=schedule.elapsed_days,
            retrievability_at_review=schedule.retrievability_at_review,
            schedule=schedule_payload,
        )

    @classmethod
    async def get_stats(
        cls,
        db: AsyncSession,
        workspace_id: str,
        now: datetime,
    ) -> ReviewStatsResponse:
        as_of = _utc(now)
        day_start, day_end = _day_bounds(as_of)
        total_cards = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(FlashcardModel)
                    .where(FlashcardModel.workspace_id == workspace_id)
                )
            ).scalar_one()
        )
        states = await cls._count_state_rows(db, workspace_id)
        reviewed_cards = len(states)
        new_cards = max(total_cards - reviewed_cards, 0)
        due_today = new_cards + sum(1 for state in states if _utc(state.due_at) <= day_end)
        overdue = sum(1 for state in states if _utc(state.due_at) < as_of)
        average_difficulty = (
            sum(state.difficulty for state in states) / len(states) if states else 0.0
        )
        average_stability = (
            sum(state.stability for state in states) / len(states) if states else 0.0
        )

        rating_rows = (
            await db.execute(
                select(FlashcardReviewModel.rating, func.count())
                .where(FlashcardReviewModel.workspace_id == workspace_id)
                .group_by(FlashcardReviewModel.rating)
            )
        ).all()
        rating_counts = {int(rating): int(count) for rating, count in rating_rows}
        distribution = RatingDistribution(
            again=rating_counts.get(1, 0),
            hard=rating_counts.get(2, 0),
            good=rating_counts.get(3, 0),
            easy=rating_counts.get(4, 0),
        )
        total_reviews = sum(rating_counts.values())
        reviews_today = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(FlashcardReviewModel)
                    .where(
                        FlashcardReviewModel.workspace_id == workspace_id,
                        FlashcardReviewModel.reviewed_at >= day_start,
                        FlashcardReviewModel.reviewed_at < day_end,
                    )
                )
            ).scalar_one()
        )
        retention_rate = (
            (total_reviews - distribution.again) / total_reviews if total_reviews else 0.0
        )

        upcoming: list[UpcomingReviewBucket] = []
        for day_offset in range(UPCOMING_DAYS):
            bucket_start = day_start + timedelta(days=day_offset)
            bucket_end = bucket_start + timedelta(days=1)
            bucket_count = sum(
                1
                for state in states
                if bucket_start <= _utc(state.due_at) < bucket_end
            )
            upcoming.append(
                UpcomingReviewBucket(
                    date=bucket_start.date().isoformat(),
                    count=bucket_count,
                )
            )

        return ReviewStatsResponse(
            workspace_id=workspace_id,
            total_cards=total_cards,
            new_cards=new_cards,
            reviewed_cards=reviewed_cards,
            due_today=due_today,
            overdue=overdue,
            total_reviews=total_reviews,
            reviews_today=reviews_today,
            retention_rate=retention_rate,
            rating_distribution=distribution,
            average_difficulty=average_difficulty,
            average_stability=average_stability,
            upcoming=upcoming,
            as_of=as_of,
        )

    @classmethod
    async def get_decay_alerts(
        cls,
        db: AsyncSession,
        workspace_id: str,
        now: datetime,
        *,
        threshold: float = DEFAULT_DECAY_THRESHOLD,
        stale_days: int = DEFAULT_STALE_DAYS,
    ) -> DecayAlertsResponse:
        as_of = _utc(now)
        alerts = await cls._build_decay_alerts(
            db,
            workspace_id,
            as_of,
            threshold,
            stale_days,
            include_topics=True,
        )
        return DecayAlertsResponse(
            workspace_id=workspace_id,
            threshold=float(threshold),
            stale_days=int(stale_days),
            as_of=as_of,
            alerts=alerts,
        )

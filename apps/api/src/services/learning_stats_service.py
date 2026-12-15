from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

import structlog
from models.flashcard import FlashcardModel
from models.learning_stats import (
    FlashcardReviewState,
    LearningActivityEvent,
    LearningStreak,
    StreakFreeze,
)
from models.workspace import ConceptModel, NodeModel
from schemas.learning_stats import (
    ConsistencyDay,
    ConsistencyGrid,
    ConsistencyWeek,
    DueReviewSummary,
    FlashcardReviewCreate,
    FlashcardReviewResponse,
    LearningActivityCreate,
    LearningActivityResponse,
    LearningStatsDashboard,
    MasteryMovementConcept,
    MasteryMovementSummary,
    StreakFreezeCreate,
    StreakStatus,
    TodaySessionSummary,
)
from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

CONSISTENCY_WEEKS = 12
AGAIN_INTERVAL_DAYS = 1


class LearningStatsError(Exception):
    """Base error for learning stats operations."""


class LearningStatsNotFoundError(LearningStatsError):
    """Referenced workspace entity does not exist."""


class LearningStatsConflictError(LearningStatsError):
    """Request conflicts with existing persisted state."""


class LearningStatsValidationError(LearningStatsError):
    """Request is not valid for the current streak/activity state."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _iso_week_key(day: date) -> str:
    iso = day.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _dedupe_key(event_type: str, activity_date: date, subject: Optional[str]) -> str:
    return f"{event_type}:{activity_date.isoformat()}:{subject or 'general'}"


def _activity_response(event: LearningActivityEvent) -> LearningActivityResponse:
    return LearningActivityResponse(
        id=event.id,
        workspace_id=event.workspace_id,
        user_id=event.user_id,
        event_type=event.event_type,
        subject_id=event.subject_id,
        activity_date=event.activity_date,
        metadata=event.metadata_payload or {},
        created_at=event.created_at,
    )


def _review_response(state: FlashcardReviewState) -> FlashcardReviewResponse:
    return FlashcardReviewResponse(
        id=state.id,
        flashcard_id=state.flashcard_id,
        workspace_id=state.workspace_id,
        user_id=state.user_id,
        due_at=state.due_at,
        interval_days=state.interval_days,
        ease_factor=state.ease_factor,
        review_count=state.review_count,
        last_rating=state.last_rating,
        last_reviewed_at=state.last_reviewed_at,
    )


def _longest_continuous_streak(qualifying: Set[date], frozen: Set[date]) -> int:
    effective_days = sorted(qualifying | frozen)
    best = 0
    run = 0
    previous: Optional[date] = None
    for day in effective_days:
        if previous is not None and (day - previous).days == 1:
            if day in qualifying:
                run += 1
        else:
            run = 1 if day in qualifying else 0
        best = max(best, run)
        previous = day
    return best


def _streak_ending_on(day: date, qualifying: Set[date], frozen: Set[date]) -> int:
    effective = qualifying | frozen
    if day not in effective:
        return 0
    count = 0
    cursor = day
    while cursor in effective:
        if cursor in qualifying:
            count += 1
        cursor -= timedelta(days=1)
    return count


class LearningStatsService:
    """Aggregates persisted learning activity, review schedules, and streaks."""

    @staticmethod
    async def _get_or_create_streak_row(
        db: AsyncSession, workspace_id: str, user_id: str
    ) -> LearningStreak:
        stmt = select(LearningStreak).where(
            LearningStreak.workspace_id == workspace_id,
            LearningStreak.user_id == user_id,
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
        if row is None:
            row = LearningStreak(
                workspace_id=workspace_id,
                user_id=user_id,
                current_streak=0,
                longest_streak=0,
            )
            db.add(row)
            await db.flush()
        return row

    @staticmethod
    async def _qualifying_dates(
        db: AsyncSession, workspace_id: str, user_id: str
    ) -> Set[date]:
        stmt = select(distinct(LearningActivityEvent.activity_date)).where(
            LearningActivityEvent.workspace_id == workspace_id,
            LearningActivityEvent.user_id == user_id,
        )
        result = await db.execute(stmt)
        return set(result.scalars().all())

    @staticmethod
    async def _frozen_dates(
        db: AsyncSession, workspace_id: str, user_id: str
    ) -> Set[date]:
        stmt = select(StreakFreeze.frozen_date).where(
            StreakFreeze.workspace_id == workspace_id,
            StreakFreeze.user_id == user_id,
        )
        result = await db.execute(stmt)
        return set(result.scalars().all())

    @staticmethod
    async def _compute_streak_status(
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        today: date,
        *,
        persist: bool = False,
    ) -> StreakStatus:
        qualifying = await LearningStatsService._qualifying_dates(db, workspace_id, user_id)
        frozen = await LearningStatsService._frozen_dates(db, workspace_id, user_id)
        effective = qualifying | frozen
        yesterday = today - timedelta(days=1)
        day_before_yesterday = yesterday - timedelta(days=1)

        longest = _longest_continuous_streak(qualifying, frozen)

        if today in qualifying:
            state = "active"
            current = _streak_ending_on(today, qualifying, frozen)
        elif today in frozen:
            state = "frozen"
            current = _streak_ending_on(today, qualifying, frozen)
        elif yesterday in effective:
            current = _streak_ending_on(yesterday, qualifying, frozen)
            state = "frozen" if yesterday in frozen else "at_risk"
        else:
            current = 0
            state = "broken"

        longest = max(longest, current)
        last_qualifying = max(qualifying) if qualifying else None
        last_freeze = max(frozen) if frozen else None
        freeze_used_this_week = any(
            _iso_week_key(day) == _iso_week_key(today) for day in frozen
        )
        # A freeze only protects a missed day that continues an existing streak:
        # the day before the missed yesterday must itself be qualifying or frozen.
        can_use_freeze = (
            yesterday not in qualifying
            and yesterday not in frozen
            and day_before_yesterday in effective
            and not any(
                _iso_week_key(day) == _iso_week_key(yesterday) for day in frozen
            )
        )

        if persist:
            row = await LearningStatsService._get_or_create_streak_row(
                db, workspace_id, user_id
            )
            row.current_streak = current
            row.longest_streak = longest
            row.last_qualifying_date = last_qualifying
            row.last_freeze_week = _iso_week_key(last_freeze) if last_freeze else None
            await db.flush()

        return StreakStatus(
            current=current,
            longest=longest,
            state=state,  # type: ignore[arg-type]
            last_qualifying_date=last_qualifying,
            freeze_used_this_week=freeze_used_this_week,
            can_use_freeze=can_use_freeze,
            freeze_target_date=yesterday if can_use_freeze else None,
            last_freeze_date=last_freeze,
        )

    @staticmethod
    async def _create_or_get_activity_event(
        db: AsyncSession,
        *,
        workspace_id: str,
        user_id: str,
        event_type: str,
        subject_id: Optional[str],
        metadata: Dict[str, Any],
        now: datetime,
    ) -> LearningActivityEvent:
        today = now.date()
        subject = subject_id.strip() if subject_id and subject_id.strip() else None
        dedupe_key = _dedupe_key(event_type, today, subject)
        existing_stmt = select(LearningActivityEvent).where(
            LearningActivityEvent.workspace_id == workspace_id,
            LearningActivityEvent.user_id == user_id,
            LearningActivityEvent.dedupe_key == dedupe_key,
        )
        existing = (await db.execute(existing_stmt)).scalar_one_or_none()
        if existing is not None:
            return existing

        event = LearningActivityEvent(
            workspace_id=workspace_id,
            user_id=user_id,
            event_type=event_type,
            subject_id=subject,
            activity_date=today,
            dedupe_key=dedupe_key,
            metadata_payload=metadata or {},
            created_at=now,
        )
        db.add(event)
        await db.flush()
        return event

    @classmethod
    async def record_activity(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        data: LearningActivityCreate,
        now: Optional[datetime] = None,
    ) -> LearningActivityResponse:
        clock = _as_utc(now or utc_now())
        subject = data.subject_id.strip() if data.subject_id and data.subject_id.strip() else None

        if data.event_type == "flashcard_reviewed":
            raise LearningStatsValidationError(
                "flashcard_reviewed is recorded through the flashcard review endpoint"
            )
        if data.event_type == "node_explored":
            if not subject:
                raise LearningStatsValidationError("node_explored requires a subjectId")
            node_stmt = select(NodeModel.id).where(
                NodeModel.id == subject,
                NodeModel.workspace_id == workspace_id,
            )
            if (await db.execute(node_stmt)).scalar_one_or_none() is None:
                raise LearningStatsNotFoundError(
                    f"Node '{subject}' not found in workspace '{workspace_id}'"
                )

        event = await cls._create_or_get_activity_event(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            event_type=data.event_type,
            subject_id=subject,
            metadata=data.metadata or {},
            now=clock,
        )
        await cls._compute_streak_status(
            db, workspace_id, user_id, clock.date(), persist=True
        )
        return _activity_response(event)

    @classmethod
    async def record_flashcard_review(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        flashcard_id: str,
        data: FlashcardReviewCreate,
        now: Optional[datetime] = None,
    ) -> FlashcardReviewResponse:
        clock = _as_utc(now or utc_now())
        card_stmt = select(FlashcardModel.created_at).where(
            FlashcardModel.id == flashcard_id,
            FlashcardModel.workspace_id == workspace_id,
        )
        card_created_at = (await db.execute(card_stmt)).scalar_one_or_none()
        if card_created_at is None:
            raise LearningStatsNotFoundError(
                f"Flashcard '{flashcard_id}' not found in workspace '{workspace_id}'"
            )

        state_stmt = select(FlashcardReviewState).where(
            FlashcardReviewState.workspace_id == workspace_id,
            FlashcardReviewState.user_id == user_id,
            FlashcardReviewState.flashcard_id == flashcard_id,
        )
        state = (await db.execute(state_stmt)).scalar_one_or_none()
        effective_due = _as_utc(state.due_at if state is not None else card_created_at)
        was_due = effective_due <= clock
        if state is None:
            state = FlashcardReviewState(
                workspace_id=workspace_id,
                user_id=user_id,
                flashcard_id=flashcard_id,
                due_at=clock,
                interval_days=0,
                ease_factor=2.5,
                review_count=0,
                last_rating=data.rating,
                last_reviewed_at=clock,
                created_at=clock,
                updated_at=clock,
            )
            db.add(state)

        previous_interval = state.interval_days or 0
        ease = state.ease_factor or 2.5
        if data.rating == "got_it":
            interval = 3 if previous_interval == 0 else max(1, round(previous_interval * ease))
            ease = min(3.0, ease + 0.05)
        elif data.rating == "almost":
            interval = 1 if previous_interval == 0 else max(1, round(previous_interval * 1.2))
            ease = max(1.3, ease - 0.05)
        else:
            interval = AGAIN_INTERVAL_DAYS
            ease = max(1.3, ease - 0.2)

        state.due_at = clock + timedelta(days=interval)
        state.interval_days = interval
        state.ease_factor = round(ease, 2)
        state.review_count = (state.review_count or 0) + 1
        state.last_rating = data.rating
        state.last_reviewed_at = clock
        state.updated_at = clock
        await db.flush()

        # Early reviews still update the schedule but only due reviews count as
        # a meaningful learning action for the dashboard and streak.
        if was_due:
            await cls._create_or_get_activity_event(
                db,
                workspace_id=workspace_id,
                user_id=user_id,
                event_type="flashcard_reviewed",
                subject_id=flashcard_id,
                metadata={"rating": data.rating},
                now=clock,
            )
        await cls._compute_streak_status(
            db, workspace_id, user_id, clock.date(), persist=True
        )
        return _review_response(state)

    @classmethod
    async def use_streak_freeze(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        data: Optional[StreakFreezeCreate] = None,
        now: Optional[datetime] = None,
    ) -> StreakStatus:
        clock = _as_utc(now or utc_now())
        today = clock.date()
        target = data.date if data and data.date else today - timedelta(days=1)

        if target >= today:
            raise LearningStatsValidationError(
                "Streak freezes can only protect a past UTC day"
            )

        qualifying = await cls._qualifying_dates(db, workspace_id, user_id)
        frozen = await cls._frozen_dates(db, workspace_id, user_id)

        if target in qualifying:
            raise LearningStatsConflictError("That day already counts toward your streak")
        if target in frozen:
            raise LearningStatsConflictError("That day is already protected by a streak freeze")

        day_before_target = target - timedelta(days=1)
        if day_before_target not in (qualifying | frozen):
            raise LearningStatsConflictError(
                "A streak freeze can only protect a missed day that extends an existing streak"
            )

        iso_week = _iso_week_key(target)
        freeze_stmt = select(StreakFreeze.id).where(
            StreakFreeze.workspace_id == workspace_id,
            StreakFreeze.user_id == user_id,
            StreakFreeze.iso_week == iso_week,
        )
        if (await db.execute(freeze_stmt)).scalar_one_or_none() is not None:
            raise LearningStatsConflictError(
                "A streak freeze has already been used this week"
            )

        freeze = StreakFreeze(
            workspace_id=workspace_id,
            user_id=user_id,
            iso_week=iso_week,
            frozen_date=target,
            created_at=clock,
        )
        db.add(freeze)
        await db.flush()

        logger.info(
            "Streak freeze used",
            workspace_id=workspace_id,
            user_id=user_id,
            frozen_date=target.isoformat(),
        )
        # Recompute state after the freeze is visible to the date queries.
        # The row object is not expired; share the same session so the new
        # freeze row is included in the follow-up SELECT.
        return await cls._compute_streak_status(
            db, workspace_id, user_id, today, persist=True
        )

    @classmethod
    async def get_dashboard(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        now: Optional[datetime] = None,
    ) -> LearningStatsDashboard:
        clock = _as_utc(now or utc_now())
        today = clock.date()
        day_start = _day_start(today)
        next_day = day_start + timedelta(days=1)

        events_stmt = select(LearningActivityEvent).where(
            LearningActivityEvent.workspace_id == workspace_id,
            LearningActivityEvent.user_id == user_id,
            LearningActivityEvent.activity_date == today,
        )
        events = list((await db.execute(events_stmt)).scalars().all())
        topics_covered = len(
            {
                event.subject_id
                for event in events
                if event.event_type in ("node_explored", "quiz_completed")
                and event.subject_id
            }
        )
        quizzes_completed = sum(1 for event in events if event.event_type == "quiz_completed")
        flashcards_reviewed = len(
            {
                event.subject_id or event.id
                for event in events
                if event.event_type == "flashcard_reviewed"
            }
        )
        # NodeModel has no per-user author column, so questions asked is a
        # workspace-wide count of user-role nodes created today (UTC).
        questions_stmt = select(func.count(NodeModel.id)).where(
            NodeModel.workspace_id == workspace_id,
            NodeModel.role == "user",
            NodeModel.created_at >= day_start,
            NodeModel.created_at < next_day,
        )
        questions_asked = int((await db.execute(questions_stmt)).scalar_one() or 0)
        today_summary = TodaySessionSummary(
            date=today,
            topics_covered=topics_covered,
            questions_asked=questions_asked,
            flashcards_reviewed=flashcards_reviewed,
            quizzes_completed=quizzes_completed,
            total_actions=len(events),
            is_active=bool(events),
        )

        current_week_start = _week_start(today)
        window_start = current_week_start - timedelta(weeks=CONSISTENCY_WEEKS - 1)
        window_end = current_week_start + timedelta(days=6)
        grid_events_stmt = select(LearningActivityEvent.activity_date).where(
            LearningActivityEvent.workspace_id == workspace_id,
            LearningActivityEvent.user_id == user_id,
            LearningActivityEvent.activity_date >= window_start,
            LearningActivityEvent.activity_date <= window_end,
        )
        counts: Dict[date, int] = {}
        for activity_date in (await db.execute(grid_events_stmt)).scalars().all():
            counts[activity_date] = counts.get(activity_date, 0) + 1

        weeks: List[ConsistencyWeek] = []
        for week_offset in range(CONSISTENCY_WEEKS):
            week_start = window_start + timedelta(weeks=week_offset)
            days: List[ConsistencyDay] = []
            for day_offset in range(7):
                day = week_start + timedelta(days=day_offset)
                count = counts.get(day, 0)
                if count <= 0:
                    level = 0
                elif count == 1:
                    level = 1
                elif count == 2:
                    level = 2
                elif count <= 4:
                    level = 3
                else:
                    level = 4
                days.append(
                    ConsistencyDay(
                        date=day,
                        count=count,
                        level=level,
                        is_today=day == today,
                        is_future=day > today,
                    )
                )
            weeks.append(ConsistencyWeek(week_start=week_start, days=days))
        consistency = ConsistencyGrid(
            weeks=weeks,
            total_active_days=len([day for day, count in counts.items() if count > 0]),
            window_start=window_start,
            window_end=window_end,
        )

        mastery_week_start = current_week_start
        mastery_week_end = current_week_start + timedelta(days=6)
        mastery_stmt = (
            select(ConceptModel)
            .where(
                ConceptModel.workspace_id == workspace_id,
                ConceptModel.last_reviewed_at >= _day_start(mastery_week_start),
                ConceptModel.last_reviewed_at < _day_start(mastery_week_end + timedelta(days=1)),
                ConceptModel.mastery_level.in_(("quizzed", "mastered")),
                ConceptModel.times_quizzed > 0,
            )
            .order_by(ConceptModel.last_reviewed_at.desc())
        )
        concepts = list((await db.execute(mastery_stmt)).scalars().all())
        mastery_movement = MasteryMovementSummary(
            week_start=mastery_week_start,
            week_end=mastery_week_end,
            quizzed=sum(1 for concept in concepts if concept.mastery_level == "quizzed"),
            mastered=sum(1 for concept in concepts if concept.mastery_level == "mastered"),
            concepts=[
                MasteryMovementConcept(
                    concept_id=concept.id,
                    name=concept.name,
                    mastery_level=concept.mastery_level,
                    confidence_score=round(concept.confidence_score, 4),
                    last_reviewed_at=concept.last_reviewed_at
                    or concept.updated_at,
                )
                for concept in concepts
            ],
        )

        card_stmt = select(FlashcardModel.id, FlashcardModel.created_at).where(
            FlashcardModel.workspace_id == workspace_id
        )
        cards = list((await db.execute(card_stmt)).all())
        state_stmt = select(
            FlashcardReviewState.flashcard_id, FlashcardReviewState.due_at
        ).where(
            FlashcardReviewState.workspace_id == workspace_id,
            FlashcardReviewState.user_id == user_id,
        )
        states = {
            row[0]: row[1] for row in (await db.execute(state_stmt)).all()
        }
        due = 0
        overdue = 0
        for card_id, created_at in cards:
            effective_due = _as_utc(states.get(card_id) or created_at)
            if effective_due <= clock:
                due += 1
            if effective_due < day_start:
                overdue += 1
        due_reviews = DueReviewSummary(due=due, overdue=overdue)

        streak = await cls._compute_streak_status(db, workspace_id, user_id, today)

        return LearningStatsDashboard(
            workspace_id=workspace_id,
            generated_at=clock,
            today=today_summary,
            consistency=consistency,
            mastery_movement=mastery_movement,
            due_reviews=due_reviews,
            streak=streak,
        )

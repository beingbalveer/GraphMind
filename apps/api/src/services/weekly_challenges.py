"""Weekly learning challenges and persisted badge awards (§8.3).

Challenges are defined by a deterministic seed/admin service rather than an
external CMS. Joining forks (or reuses) the starter public roadmap through the
same transactional ``SaveCopyService`` as ``/learn``, then progress is recomputed
from the participant's completed private topics via the durable copy topic map.
"""

from collections.abc import Callable, Sequence
from datetime import datetime

from models.public_snapshot import PublicSnapshot
from models.public_snapshot_copy import PublicSnapshotCopy, PublicSnapshotCopyTopic
from models.roadmap import Roadmap, TopicProgress, new_id, utc_now
from models.social_learning import ChallengeParticipant, UserBadge, WeeklyChallenge
from models.user import WorkspaceMember
from models.workspace import Workspace
from schemas.enrollment import SaveRoadmapCopyRequest
from schemas.weekly_challenges import (
    ChallengeWindowStatus,
    WeeklyChallengeBadge,
    WeeklyChallengeList,
    WeeklyChallengeSeed,
    WeeklyChallengeView,
)
from schemas.workspace import WorkspaceCreate
from services.roadmap.save_copy import SaveCopyError, SaveCopyService
from services.workspace_service import WorkspaceService
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession


class ChallengeError(ValueError):
    def __init__(self, code: str, message: str, *, status: int = 400) -> None:
        self.code = code
        self.message = message
        self.status = status
        self.detail: list[str] = []
        super().__init__(message)


def challenge_badge_key(challenge: WeeklyChallenge) -> str:
    return f"weekly-challenge:{challenge.week_key}"[:96]


def challenge_badge_label(challenge: WeeklyChallenge) -> str:
    return f"{challenge.title} badge"[:180]


def _window_status(challenge: WeeklyChallenge, now: datetime) -> ChallengeWindowStatus:
    if now < challenge.starts_at:
        return "upcoming"
    if now > challenge.ends_at:
        return "ended"
    return "active"


async def seed_weekly_challenges(
    session: AsyncSession, definitions: Sequence[WeeklyChallengeSeed]
) -> list[WeeklyChallenge]:
    """Idempotently define challenges by ``week_key``; starter snapshots must be published."""
    results: list[WeeklyChallenge] = []
    for seed in definitions:
        snapshot = await session.scalar(
            select(PublicSnapshot).where(
                PublicSnapshot.template_id == seed.starter_template_id,
                PublicSnapshot.snapshot_version == seed.starter_snapshot_version,
                PublicSnapshot.status == "published",
            )
        )
        if snapshot is None:
            raise ChallengeError(
                "CHALLENGE_SNAPSHOT_NOT_PUBLISHED",
                "The starter roadmap snapshot must be published before seeding a challenge",
                status=409,
            )
        existing = await session.scalar(
            select(WeeklyChallenge).where(WeeklyChallenge.week_key == seed.week_key)
        )
        if existing is not None:
            results.append(existing)
            continue
        challenge = WeeklyChallenge(
            week_key=seed.week_key,
            title=seed.title,
            summary=seed.summary,
            starter_template_id=seed.starter_template_id,
            starter_snapshot_version=seed.starter_snapshot_version,
            target_completions=seed.target_completions,
            starts_at=seed.starts_at,
            ends_at=seed.ends_at,
        )
        session.add(challenge)
        await session.flush()
        results.append(challenge)
    return results


class WeeklyChallengeService:
    """Owns no commit: the request transaction persists progress and badges."""

    def __init__(
        self, session: AsyncSession, *, clock: Callable[[], datetime] | None = None
    ) -> None:
        self.session = session
        self.clock = clock or utc_now

    async def _authorized_workspace(self, actor_id: str, workspace_id: str) -> Workspace:
        workspace = await self.session.get(Workspace, workspace_id)
        if workspace is None:
            raise ChallengeError("WORKSPACE_NOT_FOUND", "Workspace not found", status=404)
        if workspace.owner_id == actor_id:
            return workspace
        member = await self.session.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == actor_id,
            )
        )
        if member is None or member.role not in {"owner", "editor"}:
            raise ChallengeError("WORKSPACE_NOT_FOUND", "Workspace not found", status=404)
        return workspace

    async def _award_badge(
        self, actor_id: str, challenge: WeeklyChallenge, now: datetime
    ) -> UserBadge:
        key = challenge_badge_key(challenge)
        stmt = (
            pg_insert(UserBadge)
            .values(
                id=new_id("badge"),
                user_id=actor_id,
                challenge_id=challenge.id,
                badge_key=key,
                label=challenge_badge_label(challenge),
                earned_at=now,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(
                index_elements=["user_id", "badge_key", "challenge_id"]
            )
        )
        await self.session.execute(stmt)
        await self.session.flush()
        badge = await self.session.scalar(
            select(UserBadge).where(
                UserBadge.user_id == actor_id,
                UserBadge.challenge_id == challenge.id,
                UserBadge.badge_key == key,
            )
        )
        assert badge is not None
        return badge

    async def _refresh_progress(
        self, challenge: WeeklyChallenge, participant: ChallengeParticipant
    ) -> UserBadge | None:
        now = self.clock()
        copy = await self.session.scalar(
            select(PublicSnapshotCopy).where(
                PublicSnapshotCopy.workspace_id == participant.workspace_id,
                PublicSnapshotCopy.template_id == challenge.starter_template_id,
            )
        )
        completed = 0
        if copy is not None:
            completed = int(
                (
                    await self.session.scalar(
                        select(func.count())
                        .select_from(PublicSnapshotCopyTopic)
                        .join(
                            TopicProgress,
                            and_(
                                TopicProgress.roadmap_id == copy.roadmap_id,
                                TopicProgress.topic_id
                                == PublicSnapshotCopyTopic.private_topic_id,
                                TopicProgress.owner_id == participant.user_id,
                                TopicProgress.status == "completed",
                            ),
                        )
                        .where(PublicSnapshotCopyTopic.copy_id == copy.id)
                    )
                )
                or 0
            )
        participant.completed_count = completed
        badge: UserBadge | None = await self.session.scalar(
            select(UserBadge).where(
                UserBadge.user_id == participant.user_id,
                UserBadge.challenge_id == challenge.id,
                UserBadge.badge_key == challenge_badge_key(challenge),
            )
        )
        if completed >= challenge.target_completions:
            if participant.completed_at is None:
                participant.completed_at = now
            if badge is None:
                badge = await self._award_badge(participant.user_id, challenge, now)
        await self.session.flush()
        return badge

    async def _view(
        self,
        challenge: WeeklyChallenge,
        actor_id: str,
        participant: ChallengeParticipant | None = None,
    ) -> WeeklyChallengeView:
        if participant is None:
            participant = await self.session.scalar(
                select(ChallengeParticipant).where(
                    ChallengeParticipant.challenge_id == challenge.id,
                    ChallengeParticipant.user_id == actor_id,
                )
            )
        completed_count = 0
        completed_at: datetime | None = None
        workspace_id: str | None = None
        badge_view: WeeklyChallengeBadge | None = None
        if participant is not None:
            badge = await self._refresh_progress(challenge, participant)
            completed_count = participant.completed_count
            completed_at = participant.completed_at
            workspace_id = participant.workspace_id
            if badge is not None:
                badge_view = WeeklyChallengeBadge(
                    key=badge.badge_key, label=badge.label, earned_at=badge.earned_at
                )
        now = self.clock()
        return WeeklyChallengeView(
            id=challenge.id,
            week_key=challenge.week_key,
            title=challenge.title,
            summary=challenge.summary,
            starter_template_id=challenge.starter_template_id,
            starter_snapshot_version=challenge.starter_snapshot_version,
            target_completions=challenge.target_completions,
            starts_at=challenge.starts_at,
            ends_at=challenge.ends_at,
            window_status=_window_status(challenge, now),
            joined=participant is not None,
            completed_count=completed_count,
            completed_at=completed_at,
            workspace_id=workspace_id,
            badge=badge_view,
        )

    async def _challenge(self, challenge_id: str) -> WeeklyChallenge:
        challenge = await self.session.get(WeeklyChallenge, challenge_id)
        if challenge is None:
            raise ChallengeError("CHALLENGE_NOT_FOUND", "Challenge not found", status=404)
        return challenge

    async def list_challenges(self, actor_id: str) -> WeeklyChallengeList:
        rows = (
            await self.session.scalars(
                select(WeeklyChallenge).order_by(
                    WeeklyChallenge.starts_at.desc(), WeeklyChallenge.id
                )
            )
        ).all()
        return WeeklyChallengeList(
            items=[await self._view(challenge, actor_id) for challenge in rows]
        )

    async def get_challenge(self, actor_id: str, challenge_id: str) -> WeeklyChallengeView:
        return await self._view(await self._challenge(challenge_id), actor_id)

    async def join_challenge(
        self, actor_id: str, challenge_id: str, workspace_id: str | None
    ) -> WeeklyChallengeView:
        challenge = await self._challenge(challenge_id)
        existing = await self.session.scalar(
            select(ChallengeParticipant).where(
                ChallengeParticipant.challenge_id == challenge.id,
                ChallengeParticipant.user_id == actor_id,
            )
        )
        if existing is not None:
            return await self._view(challenge, actor_id, existing)

        snapshot = await self.session.scalar(
            select(PublicSnapshot).where(
                PublicSnapshot.template_id == challenge.starter_template_id,
                PublicSnapshot.snapshot_version == challenge.starter_snapshot_version,
                PublicSnapshot.status == "published",
            )
        )
        if snapshot is None:
            raise ChallengeError(
                "CHALLENGE_UNAVAILABLE",
                "This challenge's starter roadmap is not currently available",
                status=409,
            )

        target_workspace_id: str | None = None
        if workspace_id is not None:
            await self._authorized_workspace(actor_id, workspace_id)
            existing_copy = await self.session.scalar(
                select(PublicSnapshotCopy).where(
                    PublicSnapshotCopy.workspace_id == workspace_id,
                    PublicSnapshotCopy.template_id == challenge.starter_template_id,
                )
            )
            occupied = await self.session.scalar(
                select(Roadmap).where(Roadmap.workspace_id == workspace_id)
            )
            if existing_copy is not None or occupied is None:
                target_workspace_id = workspace_id
        if target_workspace_id is None:
            reusable = await self.session.scalar(
                select(PublicSnapshotCopy)
                .join(Workspace, Workspace.id == PublicSnapshotCopy.workspace_id)
                .where(
                    Workspace.owner_id == actor_id,
                    PublicSnapshotCopy.template_id == challenge.starter_template_id,
                    PublicSnapshotCopy.snapshot_version == challenge.starter_snapshot_version,
                )
                .order_by(PublicSnapshotCopy.created_at)
            )
            target_workspace_id = reusable.workspace_id if reusable is not None else None

        async def save_into(workspace_id_to_use: str) -> str:
            try:
                detail, _ = await SaveCopyService(self.session).save(
                    actor_id,
                    workspace_id_to_use,
                    SaveRoadmapCopyRequest(
                        template_id=challenge.starter_template_id,
                        snapshot_version=challenge.starter_snapshot_version,
                    ),
                    f"challenge-{challenge.id}"[:64],
                )
            except SaveCopyError as error:
                raise ChallengeError(error.code, error.message, status=error.status) from None
            return detail.workspace_id

        try:
            if target_workspace_id is None:
                created = await WorkspaceService.create_workspace(
                    self.session,
                    WorkspaceCreate(
                        name=challenge.title[:120],
                        description=f"Weekly learning challenge: {challenge.week_key}",
                    ),
                    owner_id=actor_id,
                )
                target_workspace_id = created.id
            participant_workspace_id = await save_into(target_workspace_id)
        except ChallengeError as error:
            if error.code != "WORKSPACE_HAS_ROADMAP":
                raise
            created = await WorkspaceService.create_workspace(
                self.session,
                WorkspaceCreate(
                    name=challenge.title[:120],
                    description=f"Weekly learning challenge: {challenge.week_key}",
                ),
                owner_id=actor_id,
            )
            participant_workspace_id = await save_into(created.id)

        participant = ChallengeParticipant(
            challenge_id=challenge.id,
            user_id=actor_id,
            workspace_id=participant_workspace_id,
            completed_count=0,
        )
        self.session.add(participant)
        await self.session.flush()
        return await self._view(challenge, actor_id, participant)

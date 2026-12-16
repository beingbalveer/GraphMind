"""Study buddy pairing service (§8.2).

Pairs are opt-in and revocable. Signals are built exclusively from a buddy's
current active topic titles and exploration metadata (progress status, topic
chat count, last activity): lesson/message content and private IDs never cross
the boundary. Notes are visible only while the pair is active.
"""

import hashlib
import secrets
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import cast

from models.roadmap import RevisionItem, Roadmap, TopicChat, TopicProgress, utc_now
from models.social_learning import StudyBuddyNote, StudyBuddyPair
from models.user import WorkspaceMember
from models.workspace import Workspace
from schemas.study_buddy import (
    BuddyAcceptRequest,
    BuddyInviteResponse,
    BuddyNoteView,
    BuddyPairView,
    BuddySignal,
    StudyBuddyState,
)
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

INVITE_TTL = timedelta(days=7)
MAX_SIGNALS = 20


class StudyBuddyError(ValueError):
    def __init__(self, code: str, message: str, *, status: int = 400) -> None:
        self.code = code
        self.message = message
        self.status = status
        self.detail: list[str] = []
        super().__init__(message)


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _new_invite_code() -> str:
    return secrets.token_hex(4).upper()


class StudyBuddyService:
    """Owns no commit: routes commit the pair/note mutation atomically."""

    def __init__(
        self, session: AsyncSession, *, clock: Callable[[], datetime] | None = None
    ) -> None:
        self.session = session
        self.clock = clock or utc_now

    async def _authorized_workspace(
        self, actor_id: str, workspace_id: str, *, write: bool = True
    ) -> Workspace:
        workspace = await self.session.get(Workspace, workspace_id)
        if workspace is None:
            raise StudyBuddyError("WORKSPACE_NOT_FOUND", "Workspace not found", status=404)
        if workspace.owner_id == actor_id:
            return workspace
        member = await self.session.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == actor_id,
            )
        )
        if member is None or (write and member.role not in {"owner", "editor"}):
            raise StudyBuddyError("WORKSPACE_NOT_FOUND", "Workspace not found", status=404)
        return workspace

    async def _active_pair_for_user(self, user_id: str) -> StudyBuddyPair | None:
        return cast(
            StudyBuddyPair | None,
            await self.session.scalar(
                select(StudyBuddyPair).where(
                    StudyBuddyPair.status == "active",
                    or_(
                        StudyBuddyPair.requester_user_id == user_id,
                        StudyBuddyPair.partner_user_id == user_id,
                    ),
                )
            ),
        )

    async def create_invite(self, actor_id: str, workspace_id: str) -> BuddyInviteResponse:
        await self._authorized_workspace(actor_id, workspace_id)
        if await self._active_pair_for_user(actor_id) is not None:
            raise StudyBuddyError(
                "ALREADY_PAIRED", "You already have an active study buddy", status=409
            )
        now = self.clock()
        # Rotate any previous pending invite so only the newest code can be accepted.
        pending = (
            await self.session.scalars(
                select(StudyBuddyPair).where(
                    StudyBuddyPair.requester_user_id == actor_id,
                    StudyBuddyPair.requester_workspace_id == workspace_id,
                    StudyBuddyPair.status == "pending",
                )
            )
        ).all()
        for row in pending:
            row.status = "revoked"
            row.revoked_at = now
        code = _new_invite_code()
        pair = StudyBuddyPair(
            invite_code_hash=_hash_code(code),
            status="pending",
            requester_user_id=actor_id,
            requester_workspace_id=workspace_id,
            expires_at=now + INVITE_TTL,
        )
        self.session.add(pair)
        await self.session.flush()
        return BuddyInviteResponse(
            pair_id=pair.id,
            invite_code=code,
            status="pending",
            expires_at=pair.expires_at,
            created_at=pair.created_at,
        )

    async def accept_invite(self, actor_id: str, request: BuddyAcceptRequest) -> StudyBuddyState:
        await self._authorized_workspace(actor_id, request.workspace_id)
        pair = await self.session.scalar(
            select(StudyBuddyPair)
            .where(StudyBuddyPair.invite_code_hash == _hash_code(request.invite_code))
            .with_for_update()
        )
        now = self.clock()
        if pair is None or pair.status != "pending" or pair.expires_at <= now:
            raise StudyBuddyError("INVITE_NOT_FOUND", "This invite code is not valid", status=404)
        if pair.requester_user_id == actor_id:
            raise StudyBuddyError(
                "INVALID_INVITE", "You cannot accept your own study buddy invite", status=400
            )
        if (
            await self._active_pair_for_user(actor_id) is not None
            or await self._active_pair_for_user(pair.requester_user_id) is not None
        ):
            raise StudyBuddyError(
                "ALREADY_PAIRED", "One of the learners already has an active study buddy", status=409
            )
        pair.status = "active"
        pair.partner_user_id = actor_id
        pair.partner_workspace_id = request.workspace_id
        pair.accepted_at = now
        await self.session.flush()
        return await self.state(actor_id, request.workspace_id)

    async def _active_pair_for_workspace(
        self, actor_id: str, workspace_id: str, *, include_pending: bool = True
    ) -> StudyBuddyPair | None:
        conditions = [StudyBuddyPair.status == "active"]
        if include_pending:
            conditions = [StudyBuddyPair.status.in_(("pending", "active"))]
        pair = await self.session.scalar(
            select(StudyBuddyPair)
            .where(
                *conditions,
                or_(
                    (StudyBuddyPair.requester_workspace_id == workspace_id)
                    & (StudyBuddyPair.requester_user_id == actor_id),
                    (StudyBuddyPair.partner_workspace_id == workspace_id)
                    & (StudyBuddyPair.partner_user_id == actor_id),
                ),
            )
            .order_by(StudyBuddyPair.created_at.desc())
        )
        return cast(StudyBuddyPair | None, pair)

    async def _require_participant(
        self, actor_id: str, pair_id: str, *, active_only: bool = True
    ) -> StudyBuddyPair:
        pair = await self.session.get(StudyBuddyPair, pair_id)
        if (
            pair is None
            or actor_id not in (pair.requester_user_id, pair.partner_user_id)
            or (active_only and pair.status != "active")
        ):
            raise StudyBuddyError("PAIR_NOT_FOUND", "Study buddy pair not found", status=404)
        return pair

    async def state(self, actor_id: str, workspace_id: str) -> StudyBuddyState:
        await self._authorized_workspace(actor_id, workspace_id, write=False)
        pair = await self._active_pair_for_workspace(actor_id, workspace_id)
        if pair is None:
            return StudyBuddyState()
        if pair.status == "pending":
            return StudyBuddyState(
                pair=BuddyPairView(
                    id=pair.id,
                    status="pending",
                    role="requester",
                    created_at=pair.created_at,
                    accepted_at=None,
                )
            )
        if pair.requester_user_id == actor_id:
            role = "requester"
            buddy_workspace_id = pair.partner_workspace_id
        else:
            role = "partner"
            buddy_workspace_id = pair.requester_workspace_id
        notes = (
            await self.session.scalars(
                select(StudyBuddyNote)
                .where(StudyBuddyNote.pair_id == pair.id)
                .order_by(StudyBuddyNote.created_at, StudyBuddyNote.id)
            )
        ).all()
        signals = (
            await self._signals(buddy_workspace_id, workspace_id)
            if buddy_workspace_id is not None
            else []
        )
        return StudyBuddyState(
            pair=BuddyPairView(
                id=pair.id,
                status="active",
                role=role,
                created_at=pair.created_at,
                accepted_at=pair.accepted_at,
            ),
            signals=signals,
            notes=[
                BuddyNoteView(
                    id=note.id,
                    body=note.body,
                    mine=note.author_user_id == actor_id,
                    created_at=note.created_at,
                )
                for note in notes
            ],
        )

    async def _topic_titles(self, workspace_id: str | None) -> tuple[Roadmap | None, dict[str, str]]:
        if workspace_id is None:
            return None, {}
        roadmap = await self.session.scalar(
            select(Roadmap).where(Roadmap.workspace_id == workspace_id)
        )
        if roadmap is None or not roadmap.current_revision_id:
            return None, {}
        rows = (
            await self.session.scalars(
                select(RevisionItem).where(
                    RevisionItem.revision_id == roadmap.current_revision_id,
                    RevisionItem.kind == "topic",
                    RevisionItem.participation == "active",
                )
            )
        ).all()
        titles: dict[str, str] = {}
        for row in rows:
            raw = (row.payload or {}).get("title")
            if isinstance(raw, str) and raw.strip():
                titles[row.item_id] = raw.strip()[:180]
        return roadmap, titles

    async def _signals(
        self, buddy_workspace_id: str, viewer_workspace_id: str
    ) -> list[BuddySignal]:
        buddy_roadmap, buddy_titles = await self._topic_titles(buddy_workspace_id)
        if buddy_roadmap is None or not buddy_titles:
            return []
        _, viewer_titles = await self._topic_titles(viewer_workspace_id)
        viewer_title_set = {title.casefold() for title in viewer_titles.values()}

        owner_id = buddy_roadmap.owner_id
        progress_rows = (
            await self.session.scalars(
                select(TopicProgress).where(
                    TopicProgress.roadmap_id == buddy_roadmap.id,
                    TopicProgress.owner_id == owner_id,
                )
            )
        ).all()
        progress = {row.topic_id: row for row in progress_rows}
        chat_rows = (
            await self.session.scalars(
                select(TopicChat).where(
                    TopicChat.roadmap_id == buddy_roadmap.id,
                    TopicChat.owner_id == owner_id,
                )
            )
        ).all()
        session_counts: dict[str, int] = defaultdict(int)
        last_chat: dict[str, datetime] = {}
        for chat in chat_rows:
            session_counts[chat.topic_id] += 1
            last_chat[chat.topic_id] = max(
                last_chat.get(chat.topic_id, chat.updated_at), chat.updated_at
            )

        signals: list[BuddySignal] = []
        for topic_id, title in buddy_titles.items():
            row = progress.get(topic_id)
            status = row.status if row is not None else "not_started"
            sessions = session_counts.get(topic_id, 0)
            if status == "not_started" and sessions == 0:
                continue
            last_explored: datetime | None = last_chat.get(topic_id)
            if row is not None and row.updated_at is not None:
                last_explored = (
                    max(last_explored, row.updated_at) if last_explored else row.updated_at
                )
            signals.append(
                BuddySignal(
                    title=title,
                    status=cast("object", status),
                    session_count=sessions,
                    last_explored_at=last_explored,
                    also_in_your_roadmap=title.casefold() in viewer_title_set,
                )
            )
        signals.sort(
            key=lambda signal: (
                -(signal.last_explored_at.timestamp() if signal.last_explored_at else 0.0),
                signal.title.casefold(),
            )
        )
        return signals[:MAX_SIGNALS]

    async def add_note(self, actor_id: str, pair_id: str, body: str) -> BuddyNoteView:
        pair = await self._require_participant(actor_id, pair_id)
        note = StudyBuddyNote(pair_id=pair.id, author_user_id=actor_id, body=body)
        self.session.add(note)
        await self.session.flush()
        return BuddyNoteView(
            id=note.id, body=note.body, mine=True, created_at=note.created_at
        )

    async def delete_note(self, actor_id: str, pair_id: str, note_id: str) -> None:
        await self._require_participant(actor_id, pair_id)
        note = await self.session.get(StudyBuddyNote, note_id)
        if note is None or note.pair_id != pair_id or note.author_user_id != actor_id:
            raise StudyBuddyError("NOTE_NOT_FOUND", "Note not found", status=404)
        await self.session.delete(note)
        await self.session.flush()

    async def revoke(self, actor_id: str, pair_id: str) -> None:
        pair = await self._require_participant(actor_id, pair_id, active_only=False)
        if pair.status == "revoked":
            return
        pair.status = "revoked"
        pair.revoked_at = self.clock()
        await self.session.flush()

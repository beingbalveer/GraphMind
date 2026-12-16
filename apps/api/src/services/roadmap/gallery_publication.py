"""Authenticated owner controls for publishing a roadmap into the public gallery."""

from collections.abc import Callable
from datetime import datetime
from typing import cast

from models.public_snapshot import PublicSnapshot, PublicSnapshotOrigin
from models.roadmap import Roadmap, utc_now
from models.user import User
from models.workspace import Workspace
from schemas.public import (
    PublicLevel,
    PublicSnapshotPublication,
    RoadmapPublicationRequest,
    RoadmapPublicationState,
)
from services.rbac import ROLE_ADMIN, get_workspace_role
from services.roadmap.public_snapshots import PublicSnapshotError, PublicSnapshotService
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession


class GalleryPublicationError(ValueError):
    def __init__(self, code: str, message: str, *, status: int = 400) -> None:
        self.code = code
        self.message = message
        self.status = status
        self.detail: list[str] = []
        super().__init__(message)


def author_safe_label(user: User | None) -> str:
    """Freeze a display label that can never reveal an email, user, or workspace ID."""
    raw = (user.full_name or "") if user is not None else ""
    cleaned = " ".join(raw.split()).strip()
    if not cleaned or "@" in cleaned or len(cleaned) < 2:
        return "GraphMind learner"
    return cleaned[:80]


class GalleryPublicationService:
    """Owns no commit: the request transaction publishes or unpublishes atomically."""

    def __init__(
        self, session: AsyncSession, *, clock: Callable[[], datetime] | None = None
    ) -> None:
        self.session = session
        self.clock = clock or utc_now

    async def _owned_workspace(self, actor_id: str, workspace_id: str) -> Workspace:
        workspace = await self.session.get(Workspace, workspace_id)
        if workspace is None:
            raise GalleryPublicationError(
                "WORKSPACE_NOT_FOUND", "Workspace not found", status=404
            )
        if await get_workspace_role(self.session, workspace, actor_id) != ROLE_ADMIN:
            raise GalleryPublicationError(
                "PUBLICATION_FORBIDDEN",
                "Only a workspace owner or admin can publish it to the gallery",
                status=403,
            )
        return workspace

    async def _latest_snapshot(self, workspace_id: str) -> PublicSnapshot | None:
        return cast(
            PublicSnapshot | None,
            await self.session.scalar(
                select(PublicSnapshot)
                .join(
                    PublicSnapshotOrigin,
                    PublicSnapshotOrigin.snapshot_id == PublicSnapshot.id,
                )
                .where(PublicSnapshotOrigin.source_workspace_id == workspace_id)
                .order_by(PublicSnapshot.published_at.desc(), PublicSnapshot.id.desc())
                .limit(1)
            ),
        )

    def _state(self, snapshot: PublicSnapshot | None) -> RoadmapPublicationState:
        if snapshot is None:
            return RoadmapPublicationState(published=False)
        return RoadmapPublicationState(
            published=snapshot.status == "published",
            template_id=snapshot.template_id,
            slug=snapshot.slug,
            snapshot_version=snapshot.snapshot_version,
            author_label=snapshot.author_label,
            title=snapshot.title,
            summary=snapshot.summary,
            category=snapshot.category,
            level=cast(PublicLevel, snapshot.level),
            tags=list(snapshot.tags),
            topic_count=snapshot.topic_count,
            published_at=snapshot.published_at,
            unpublished_at=snapshot.unpublished_at,
        )

    async def current_state(self, actor_id: str, workspace_id: str) -> RoadmapPublicationState:
        await self._owned_workspace(actor_id, workspace_id)
        return self._state(await self._latest_snapshot(workspace_id))

    async def publish(
        self, actor_id: str, workspace_id: str, request: RoadmapPublicationRequest
    ) -> RoadmapPublicationState:
        workspace = await self._owned_workspace(actor_id, workspace_id)
        roadmap = await self.session.scalar(
            select(Roadmap).where(Roadmap.workspace_id == workspace.id)
        )
        if roadmap is None or not roadmap.current_revision_id:
            raise GalleryPublicationError(
                "ROADMAP_NOT_FOUND", "This workspace has no roadmap to publish", status=404
            )

        # A public slug belongs to one source workspace: another workspace may never
        # reuse it to overwrite or hijack its public listing/provenance.
        foreign = await self.session.scalar(
            select(PublicSnapshotOrigin.snapshot_id)
            .join(PublicSnapshot, PublicSnapshot.id == PublicSnapshotOrigin.snapshot_id)
            .where(
                PublicSnapshot.template_id == request.slug,
                or_(
                    PublicSnapshotOrigin.source_workspace_id.is_(None),
                    PublicSnapshotOrigin.source_workspace_id != workspace.id,
                ),
            )
            .limit(1)
        )
        if foreign is not None:
            raise GalleryPublicationError(
                "SNAPSHOT_SLUG_CONFLICT",
                "Another workspace already owns this public slug",
                status=409,
            )

        revision_id = roadmap.current_revision_id
        snapshot_version = request.snapshot_version or f"rev-{revision_id[:20]}"
        actor = await self.session.get(User, actor_id)
        label = author_safe_label(actor)
        publication = PublicSnapshotPublication(
            template_id=request.slug,
            snapshot_version=snapshot_version,
            slug=request.slug,
            category=request.category,
            summary=request.summary,
            tags=list(request.tags),
            level=request.level,
        )
        try:
            await PublicSnapshotService(self.session, clock=self.clock).publish_revision(
                actor_id,
                publication=publication,
                workspace_id=workspace.id,
                revision_id=revision_id,
                author_label=label,
            )
        except PublicSnapshotError as error:
            status = {
                "PUBLICATION_FORBIDDEN": 403,
                "ROADMAP_NOT_FOUND": 404,
                "REVISION_NOT_FOUND": 404,
            }.get(error.code, 409)
            raise GalleryPublicationError(error.code, str(error), status=status) from None
        return self._state(await self._latest_snapshot(workspace.id))

    async def unpublish(self, actor_id: str, workspace_id: str) -> RoadmapPublicationState:
        workspace = await self._owned_workspace(actor_id, workspace_id)
        snapshots = (
            await self.session.scalars(
                select(PublicSnapshot)
                .join(
                    PublicSnapshotOrigin,
                    PublicSnapshotOrigin.snapshot_id == PublicSnapshot.id,
                )
                .where(PublicSnapshotOrigin.source_workspace_id == workspace.id)
                .order_by(PublicSnapshot.published_at.desc(), PublicSnapshot.id.desc())
            )
        ).all()
        service = PublicSnapshotService(self.session, clock=self.clock)
        for snapshot in snapshots:
            if snapshot.status == "published":
                try:
                    await service.unpublish(
                        actor_id,
                        template_id=snapshot.template_id,
                        snapshot_version=snapshot.snapshot_version,
                    )
                except PublicSnapshotError as error:
                    raise GalleryPublicationError(
                        error.code, str(error), status=403
                    ) from None
        return self._state(await self._latest_snapshot(workspace.id))

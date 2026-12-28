import uuid
from datetime import datetime, timezone

from database import Base
from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WorkspaceBranchRole(Base):
    """Optional per-branch role override for an existing workspace member.

    A branch override only adjusts ``content.contribute`` / ``content.edit``
    inside the subtree rooted at ``branch_node_id``. It can never grant
    ``workspace.admin`` and never widens workspace membership/read access.
    """

    __tablename__ = "workspace_branch_roles"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "branch_node_id",
            "user_id",
            name="uq_workspace_branch_role_user",
        ),
        Index("idx_branch_roles_workspace_user", "workspace_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"wsbr_{uuid.uuid4().hex[:12]}",
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_node_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="viewer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

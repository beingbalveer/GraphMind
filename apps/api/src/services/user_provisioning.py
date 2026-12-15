from typing import Optional

from models.user import WorkspaceMember
from models.workspace import NodeModel, Workspace
from sqlalchemy.ext.asyncio import AsyncSession


async def provision_user_default_workspace(
    session: AsyncSession, user_id: str, full_name: Optional[str] = None
) -> Workspace:
    """
    Seed a personal workspace and initial welcome graph node for a new account.
    Shared by email/password, Google and SSO JIT provisioning.
    """
    title = f"{full_name}'s Workspace" if full_name else "Personal Knowledge Space"
    ws = Workspace(
        name=title,
        description="Welcome to your interactive knowledge graph canvas.",
        owner_id=user_id,
    )
    session.add(ws)
    await session.flush()

    member = WorkspaceMember(workspace_id=ws.id, user_id=user_id, role="owner")
    session.add(member)

    root_node = NodeModel(
        workspace_id=ws.id,
        role="assistant",
        content=(
            "# Welcome to GraphMind!\n\n"
            "This is your personal knowledge workspace. You can ask questions, "
            "highlight text to branch deeper, upload documents for grounded RAG, "
            "and navigate ideas on the 2D canvas.\n\n"
            "Try asking your first question below!"
        ),
        position_x=0.0,
        position_y=0.0,
    )
    session.add(root_node)
    await session.flush()
    return ws

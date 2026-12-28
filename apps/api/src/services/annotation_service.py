from models.annotation import NodeAnnotationModel
from models.workspace import NodeModel
from schemas.annotation import (
    CONTENT_REQUIRED_TYPES,
    AnnotationCreate,
    AnnotationResponse,
    AnnotationUpdate,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class AnnotationError(Exception):
    pass


class AnnotationNotFoundError(AnnotationError):
    pass


class InvalidAnnotationError(AnnotationError):
    pass


class AnnotationService:
    @staticmethod
    async def _ensure_node(
        db: AsyncSession, workspace_id: str, node_id: str
    ) -> NodeModel:
        stmt = select(NodeModel).where(
            NodeModel.id == node_id,
            NodeModel.workspace_id == workspace_id,
        )
        result = await db.execute(stmt)
        node = result.scalar_one_or_none()
        if not node:
            raise AnnotationNotFoundError(
                f"Node '{node_id}' not found in workspace '{workspace_id}'"
            )
        return node

    @staticmethod
    def _validate_state(annotation_type: str, content: str) -> None:
        if annotation_type in CONTENT_REQUIRED_TYPES and not content.strip():
            raise InvalidAnnotationError(
                "Note and insight annotations require non-empty content"
            )

    @classmethod
    async def list_workspace_annotations(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
    ) -> list[AnnotationResponse]:
        stmt = (
            select(NodeAnnotationModel)
            .where(
                NodeAnnotationModel.workspace_id == workspace_id,
                NodeAnnotationModel.user_id == user_id,
            )
            .order_by(NodeAnnotationModel.created_at.asc(), NodeAnnotationModel.id.asc())
        )
        result = await db.execute(stmt)
        annotations = result.scalars().all()
        return [AnnotationResponse.model_validate(annotation) for annotation in annotations]

    @classmethod
    async def list_for_node(
        cls,
        db: AsyncSession,
        workspace_id: str,
        node_id: str,
        user_id: str,
    ) -> list[AnnotationResponse]:
        await cls._ensure_node(db, workspace_id, node_id)
        stmt = (
            select(NodeAnnotationModel)
            .where(
                NodeAnnotationModel.workspace_id == workspace_id,
                NodeAnnotationModel.node_id == node_id,
                NodeAnnotationModel.user_id == user_id,
            )
            .order_by(NodeAnnotationModel.created_at.asc(), NodeAnnotationModel.id.asc())
        )
        result = await db.execute(stmt)
        annotations = result.scalars().all()
        return [AnnotationResponse.model_validate(annotation) for annotation in annotations]

    @classmethod
    async def create_annotation(
        cls,
        db: AsyncSession,
        workspace_id: str,
        node_id: str,
        user_id: str,
        data: AnnotationCreate,
    ) -> AnnotationResponse:
        await cls._ensure_node(db, workspace_id, node_id)
        cls._validate_state(data.type, data.content)

        annotation = NodeAnnotationModel(
            workspace_id=workspace_id,
            node_id=node_id,
            user_id=user_id,
            type=data.type,
            content=data.content.strip(),
        )
        db.add(annotation)
        await db.flush()
        await db.refresh(annotation)
        return AnnotationResponse.model_validate(annotation)

    @classmethod
    async def update_annotation(
        cls,
        db: AsyncSession,
        workspace_id: str,
        node_id: str,
        annotation_id: str,
        user_id: str,
        data: AnnotationUpdate,
    ) -> AnnotationResponse:
        stmt = select(NodeAnnotationModel).where(
            NodeAnnotationModel.id == annotation_id,
            NodeAnnotationModel.workspace_id == workspace_id,
            NodeAnnotationModel.node_id == node_id,
            NodeAnnotationModel.user_id == user_id,
        )
        result = await db.execute(stmt)
        annotation = result.scalar_one_or_none()
        if not annotation:
            raise AnnotationNotFoundError(f"Annotation '{annotation_id}' not found")

        next_type = data.type if data.type is not None else annotation.type
        next_content = (
            data.content.strip() if data.content is not None else annotation.content
        )
        cls._validate_state(next_type, next_content)

        annotation.type = next_type
        annotation.content = next_content
        await db.flush()
        await db.refresh(annotation)
        return AnnotationResponse.model_validate(annotation)

    @classmethod
    async def delete_annotation(
        cls,
        db: AsyncSession,
        workspace_id: str,
        node_id: str,
        annotation_id: str,
        user_id: str,
    ) -> None:
        stmt = select(NodeAnnotationModel).where(
            NodeAnnotationModel.id == annotation_id,
            NodeAnnotationModel.workspace_id == workspace_id,
            NodeAnnotationModel.node_id == node_id,
            NodeAnnotationModel.user_id == user_id,
        )
        result = await db.execute(stmt)
        annotation = result.scalar_one_or_none()
        if not annotation:
            raise AnnotationNotFoundError(f"Annotation '{annotation_id}' not found")
        await db.delete(annotation)
        await db.flush()

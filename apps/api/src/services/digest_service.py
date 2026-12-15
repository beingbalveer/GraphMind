"""Deterministic daily revision digest plus a DB-only mock email outbox.

A digest is created idempotently per (user, workspace, UTC day). Its payload is
built only from persisted workspace learning state and the generated email
payload is queued through :class:`DigestOutbox`; no network or email provider is
ever contacted.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, datetime, timezone
from typing import Any, Optional

import structlog
from models.flashcard import FlashcardModel
from models.study_planner import DailyRevisionDigest, DigestOutboxMessage
from models.workspace import ConceptModel
from services.preferences_service import PreferencesService
from services.study_planner_service import (
    AccessibleNode,
    compute_default_daily_minutes,
    concept_review_reason,
    load_accessible_flashcards,
    load_accessible_nodes,
    load_concept_node_map,
    load_due_concepts,
    utc_now,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

DIGEST_TEMPLATE_NAME = "daily_revision_digest_v1"
DIGEST_DELIVERY_MODE = "queued_mock_only"


class DigestOutbox(ABC):
    """Delivery abstraction for email-ready digest payloads.

    Implementations used in this codebase only persist a deterministic queued
    row. No SMTP/HTTP delivery is performed.
    """

    @abstractmethod
    async def enqueue(
        self, db: AsyncSession, digest: DailyRevisionDigest
    ) -> DigestOutboxMessage:
        raise NotImplementedError


def build_digest_email(digest: DailyRevisionDigest) -> dict[str, Any]:
    """Deterministic, template-ready email payload for a digest."""
    sections = digest.payload if isinstance(digest.payload, dict) else {}
    return {
        "subject": f"Your GraphMind daily revision digest — {digest.digest_date.isoformat()}",
        "payload": {
            "template": DIGEST_TEMPLATE_NAME,
            "digestDate": digest.digest_date.isoformat(),
            "workspaceId": digest.workspace_id,
            "recipientUserId": digest.user_id,
            "dailyMinutes": digest.daily_minutes,
            "sections": sections,
            "delivery": DIGEST_DELIVERY_MODE,
        },
    }


class QueuedDigestOutbox(DigestOutbox):
    """Mock/DB implementation that stores a single queued outbox message."""

    async def enqueue(
        self, db: AsyncSession, digest: DailyRevisionDigest
    ) -> DigestOutboxMessage:
        existing = (
            await db.execute(
                select(DigestOutboxMessage).where(DigestOutboxMessage.digest_id == digest.id)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        email = build_digest_email(digest)
        message = DigestOutboxMessage(
            digest_id=digest.id,
            workspace_id=digest.workspace_id,
            user_id=digest.user_id,
            template_name=DIGEST_TEMPLATE_NAME,
            subject=email["subject"],
            payload=email["payload"],
            status="queued",
        )
        db.add(message)
        await db.flush()
        logger.info(
            "digest_outbox_queued",
            digest_id=digest.id,
            workspace_id=digest.workspace_id,
            template=DIGEST_TEMPLATE_NAME,
        )
        return message


MockDigestOutbox = QueuedDigestOutbox


def _concept_target(
    workspace_id: str,
    concept_id: str,
    concept_nodes: dict[str, list[str]],
    node_by_id: dict[str, AccessibleNode],
) -> dict[str, Any]:
    target: dict[str, Any] = {"workspaceId": workspace_id, "conceptId": concept_id}
    linked = concept_nodes.get(concept_id, [])
    if linked and linked[0] in node_by_id:
        node = node_by_id[linked[0]]
        target["nodeId"] = node.id
        target["chatId"] = node.chat_id
    return target


def _node_target(workspace_id: str, node: AccessibleNode) -> dict[str, Any]:
    return {"workspaceId": workspace_id, "nodeId": node.id, "chatId": node.chat_id}


def _flashcard_target(workspace_id: str, card: FlashcardModel, node: AccessibleNode) -> dict[str, Any]:
    return {
        "workspaceId": workspace_id,
        "flashcardId": card.id,
        "sourceNodeId": card.source_node_id,
        "nodeId": card.source_node_id,
        "chatId": node.chat_id,
    }


def _recent_first(items: list[Any]) -> list[Any]:
    by_id = sorted(items, key=lambda item: item.id)
    return sorted(by_id, key=lambda item: item.updated_at, reverse=True)


def _build_quiz(
    workspace_id: str,
    flashcards: list[FlashcardModel],
    concepts: list[ConceptModel],
    node_by_id: dict[str, AccessibleNode],
    concept_nodes: dict[str, list[str]],
) -> Optional[dict[str, Any]]:
    ordered_cards = [card for card in _recent_first(flashcards) if card.question.strip() and card.answer.strip()]
    if ordered_cards:
        card = ordered_cards[0]
        node = node_by_id.get(card.source_node_id)
        if node is not None:
            correct = card.answer.strip()
            normalized_correct = correct.casefold()
            distractors: list[str] = []
            seen = {normalized_correct}
            for other in ordered_cards[1:]:
                text = other.answer.strip()
                key = text.casefold()
                if key in seen:
                    continue
                seen.add(key)
                distractors.append(text)
                if len(distractors) >= 3:
                    break
            target = _flashcard_target(workspace_id, card, node)
            if distractors:
                texts = sorted(
                    [correct, *distractors], key=lambda text: (text.casefold(), text)
                )
                options = [
                    {
                        "id": chr(ord("A") + index),
                        "text": text,
                        "isCorrect": text == correct,
                    }
                    for index, text in enumerate(texts)
                ]
                return {
                    "sourceKind": "flashcard",
                    "question": card.question.strip(),
                    "answer": correct,
                    "mode": "choices",
                    "options": options,
                    "targetRef": target,
                }
            return {
                "sourceKind": "flashcard",
                "question": card.question.strip(),
                "answer": correct,
                "mode": "reveal",
                "options": [],
                "targetRef": target,
            }

    ordered_concepts = _recent_first(concepts)
    if ordered_concepts:
        described = [c for c in ordered_concepts if (c.description or "").strip()]
        if described:
            concept = described[0]
            others = sorted(
                [
                    other.name.strip()
                    for other in concepts
                    if other.id != concept.id and other.name.strip()
                ],
                key=lambda name: (name.casefold(), name),
            )
            target = _concept_target(workspace_id, concept.id, concept_nodes, node_by_id)
            description = concept.description.strip() if concept.description else ""
            if others:
                names = sorted(
                    [concept.name.strip(), *others[:3]],
                    key=lambda name: (name.casefold(), name),
                )
                return {
                    "sourceKind": "concept",
                    "question": f"Which concept matches this description: “{description}”?",
                    "answer": concept.name.strip(),
                    "mode": "choices",
                    "options": [
                        {
                            "id": chr(ord("A") + index),
                            "text": name,
                            "isCorrect": name == concept.name.strip(),
                        }
                        for index, name in enumerate(names)
                    ],
                    "targetRef": target,
                }
            return {
                "sourceKind": "concept",
                "question": f"Which concept matches this description: “{description}”?",
                "answer": concept.name.strip(),
                "mode": "reveal",
                "options": [],
                "targetRef": target,
            }
        concept = ordered_concepts[0]
        target = _concept_target(workspace_id, concept.id, concept_nodes, node_by_id)
        return {
            "sourceKind": "concept",
            "question": f"What do you remember about “{concept.name.strip()}”?",
            "answer": f"Open “{concept.name.strip()}” in your workspace to review it.",
            "mode": "reveal",
            "options": [],
            "targetRef": target,
        }
    return None


def _build_insight(
    workspace_id: str,
    concepts: list[ConceptModel],
    concept_nodes: dict[str, list[str]],
    node_by_id: dict[str, AccessibleNode],
) -> Optional[dict[str, Any]]:
    if len(concepts) < 2:
        return None
    mastery_rank = {
        "mastered": 0,
        "quizzed": 1,
        "explored": 2,
        "unexplored": 3,
        "stale": 4,
    }
    ordered = sorted(
        concepts,
        key=lambda concept: (
            mastery_rank.get(concept.mastery_level, 5),
            concept.name.casefold(),
            concept.id,
        ),
    )
    first, second = ordered[0], ordered[1]
    shared_node: Optional[AccessibleNode] = None
    second_nodes = set(concept_nodes.get(second.id, []))
    for node_id in concept_nodes.get(first.id, []):
        if node_id in second_nodes and node_id in node_by_id:
            shared_node = node_by_id[node_id]
            break
    first_name = first.name.strip()
    second_name = second.name.strip()
    if shared_node is not None:
        body = (
            f"Both “{first_name}” and “{second_name}” appear in your notes on "
            f"“{shared_node.title}”. Try explaining how one shapes the other in your own words."
        )
        target = _node_target(workspace_id, shared_node)
    else:
        body = (
            f"You have been exploring “{first_name}” and “{second_name}”. Write one "
            "sentence connecting how they relate — linking ideas turns them into durable knowledge."
        )
        target = {"workspaceId": workspace_id}
    return {
        "title": f"Connect {first_name} and {second_name}",
        "body": body,
        "conceptIds": [first.id, second.id],
        "targetRef": target,
    }


class DigestService:
    @classmethod
    async def _find(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        digest_date: date,
    ) -> Optional[DailyRevisionDigest]:
        return (
            await db.execute(
                select(DailyRevisionDigest).where(
                    DailyRevisionDigest.user_id == user_id,
                    DailyRevisionDigest.workspace_id == workspace_id,
                    DailyRevisionDigest.digest_date == digest_date,
                )
            )
        ).scalar_one_or_none()

    @classmethod
    async def _build_payload(
        cls, db: AsyncSession, workspace_id: str, user_id: str
    ) -> tuple[dict[str, Any], int]:
        now = utc_now()
        prefs = await PreferencesService.get_or_create(db, user_id)
        daily_minutes = compute_default_daily_minutes(prefs.default_study_hours)

        accessible_nodes = await load_accessible_nodes(db, workspace_id, user_id)
        node_by_id = {node.id: node for node in accessible_nodes}
        flashcards = await load_accessible_flashcards(db, workspace_id, accessible_nodes)
        concept_nodes = await load_concept_node_map(db, accessible_nodes)
        due_concepts = await load_due_concepts(db, workspace_id, now=now)
        all_concepts = (
            (
                await db.execute(
                    select(ConceptModel)
                    .where(ConceptModel.workspace_id == workspace_id)
                    .order_by(ConceptModel.name.asc(), ConceptModel.id.asc())
                )
            )
            .scalars()
            .all()
        )

        review_concepts = [
            {
                "conceptId": concept.id,
                "name": concept.name,
                "description": concept.description,
                "masteryLevel": concept.mastery_level,
                "reason": concept_review_reason(concept, now),
                "targetRef": _concept_target(
                    workspace_id, concept.id, concept_nodes, node_by_id
                ),
            }
            for concept in due_concepts[:3]
        ]
        quiz = _build_quiz(
            workspace_id,
            flashcards,
            list(all_concepts),
            node_by_id,
            concept_nodes,
        )
        insight = _build_insight(
            workspace_id, list(all_concepts), concept_nodes, node_by_id
        )
        payload: dict[str, Any] = {
            "concepts": review_concepts,
            "quiz": quiz,
            "insight": insight,
        }
        return payload, daily_minutes

    @classmethod
    async def get_or_create_today(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        *,
        today: Optional[date] = None,
        outbox: Optional[DigestOutbox] = None,
    ) -> DailyRevisionDigest:
        digest_date = today or datetime.now(timezone.utc).date()
        delivery = outbox or QueuedDigestOutbox()
        existing = await cls._find(db, workspace_id, user_id, digest_date)
        if existing is not None:
            await delivery.enqueue(db, existing)
            return existing

        payload, daily_minutes = await cls._build_payload(db, workspace_id, user_id)
        digest = DailyRevisionDigest(
            workspace_id=workspace_id,
            user_id=user_id,
            digest_date=digest_date,
            payload=payload,
            daily_minutes=daily_minutes,
        )
        try:
            async with db.begin_nested():
                db.add(digest)
                await db.flush()
                await delivery.enqueue(db, digest)
        except IntegrityError:
            existing = await cls._find(db, workspace_id, user_id, digest_date)
            if existing is None:
                raise
            await delivery.enqueue(db, existing)
            return existing
        logger.info(
            "daily_digest_created",
            digest_id=digest.id,
            workspace_id=workspace_id,
            user_id=user_id,
            digest_date=digest_date.isoformat(),
        )
        return digest

    @classmethod
    async def dismiss_today(
        cls, db: AsyncSession, workspace_id: str, user_id: str
    ) -> DailyRevisionDigest:
        digest = await cls.get_or_create_today(db, workspace_id, user_id)
        if digest.dismissed_at is None:
            digest.dismissed_at = utc_now()
            await db.flush()
            await db.refresh(digest)
        return digest

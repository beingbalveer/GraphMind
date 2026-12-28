"""Server-side tutoring mode resolution (Socratic dialogue, tutor styles).

Precedence:
1. An explicit ``socratic_mode: true`` request field enables Socratic mode.
2. A leading ``/socratic`` prefix on the latest user prompt enables Socratic mode.
3. An explicit ``socratic_mode: false`` disables Socratic mode for this request
   (overriding a persisted ``socratic`` preference); non-socratic explicit
   ``tutor_style`` values are honored.
4. An explicit ``tutor_style`` request field selects that style.
5. Otherwise the authenticated user's persisted ``tutor_style`` preference is used.
"""

import re
from dataclasses import dataclass
from typing import Optional

from models.user import UserPreferences
from schemas.preferences import TutorStyle
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

SOCRATIC_PREFIX_PATTERN = re.compile(r"^\s*/socratic(?:\s+|$)", re.IGNORECASE)

SOCRATIC_DIRECTIVE = (
    "SOCRATIC DIALOGUE MODE IS ACTIVE: Respond with guided questions instead of direct answers. "
    "First ask what the learner already knows or how they would approach the problem, then ask one "
    "focused, progressively deeper question at a time and wait for their response before continuing. "
    "Do not reveal the full answer or a complete solution immediately; give only the smallest hint "
    "needed to unblock the next step, and correct misconceptions with a follow-up question."
)

CONCISE_DIRECTIVE = (
    "TUTOR STYLE — CONCISE: Keep the response brief and direct. Lead with the key answer in a few "
    "sentences, include at most one compact example, and avoid unnecessary elaboration."
)

DETAILED_DIRECTIVE = (
    "TUTOR STYLE — DETAILED: Give a thorough, layered explanation with concrete examples, "
    "trade-offs, and edge cases, while staying focused on the learner's request."
)

STYLE_DIRECTIVES: dict[str, str] = {
    "socratic": SOCRATIC_DIRECTIVE,
    "concise": CONCISE_DIRECTIVE,
    "detailed": DETAILED_DIRECTIVE,
}


@dataclass
class ResolvedTutoringMode:
    style: Optional[str]
    prefix_detected: bool
    directive: str


def has_socratic_prefix(text: Optional[str]) -> bool:
    return bool(text and SOCRATIC_PREFIX_PATTERN.match(text))


def strip_socratic_prefix(text: str) -> str:
    """Remove a leading ``/socratic`` command from a user prompt."""
    match = SOCRATIC_PREFIX_PATTERN.match(text)
    if not match:
        return text
    return text[match.end() :].lstrip()


def strip_prefix_from_messages(messages: Optional[list]) -> bool:
    """Strip `/socratic` from the latest user message content in place; returns detection."""
    if not messages:
        return False
    for message in reversed(messages):
        role = getattr(message, "role", None)
        role_value = getattr(role, "value", role)
        if role_value == "user":
            content = getattr(message, "content", "")
            if isinstance(content, str) and has_socratic_prefix(content):
                message.content = strip_socratic_prefix(content)
                return True
            return False
    return False


def resolve_style(
    *,
    socratic_mode: Optional[bool],
    tutor_style: Optional[TutorStyle],
    prefix_detected: bool,
    persisted_style: Optional[str],
) -> ResolvedTutoringMode:
    style: Optional[str] = None
    if socratic_mode is True or prefix_detected:
        style = "socratic"
    elif socratic_mode is False:
        if tutor_style in ("concise", "detailed"):
            style = tutor_style
        else:
            style = None
    elif tutor_style is not None:
        style = tutor_style
    elif persisted_style in ("socratic", "concise", "detailed"):
        style = persisted_style

    directive = STYLE_DIRECTIVES.get(style or "", "")
    return ResolvedTutoringMode(style=style, prefix_detected=prefix_detected, directive=directive)


async def load_persisted_tutor_style(
    db: AsyncSession, user_id: Optional[str]
) -> Optional[str]:
    if not user_id:
        return None
    stmt = select(UserPreferences).where(UserPreferences.user_id == user_id)
    prefs = (await db.execute(stmt)).scalar_one_or_none()
    return prefs.tutor_style if prefs else None

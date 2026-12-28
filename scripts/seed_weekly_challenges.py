#!/usr/bin/env python3
"""Seed weekly learning challenges from a JSON definitions file.

Usage:
    python scripts/seed_weekly_challenges.py path/to/challenges.json

Each definition matches ``schemas.weekly_challenges.WeeklyChallengeSeed``:
weekKey/title/summary/starterTemplateId/starterSnapshotVersion/targetCompletions/
startsAt/endsAt. Seeding is idempotent per ``week_key`` and validates that the
starter public snapshot is currently published.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from database import get_session_factory  # noqa: E402
from schemas.weekly_challenges import WeeklyChallengeSeed  # noqa: E402
from services.weekly_challenges import seed_weekly_challenges  # noqa: E402


async def run(seeds: list[WeeklyChallengeSeed]) -> None:
    async with get_session_factory()() as session:
        challenges = await seed_weekly_challenges(session, seeds)
        await session.commit()
    for challenge in challenges:
        print(f"{challenge.week_key}\t{challenge.id}\t{challenge.title}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("definitions", type=Path, help="JSON array of challenge definitions")
    args = parser.parse_args()
    raw = json.loads(args.definitions.read_text(encoding="utf-8"))
    seeds = [WeeklyChallengeSeed.model_validate(item) for item in raw]
    asyncio.run(run(seeds))


if __name__ == "__main__":
    main()

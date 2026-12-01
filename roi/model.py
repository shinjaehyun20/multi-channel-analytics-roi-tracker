"""Shared, validated content snapshots and their latest observations."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Snapshot:
    channel: str
    content_id: str
    title: str
    published: date
    observed: date
    tags: tuple[str, ...]
    format: str
    metrics: dict[str, int | float]
    search_terms: tuple[str, ...] = ()
    hours: float | None = None
    referrals: dict[str, int] = field(default_factory=dict)


def latest_snapshots(snapshots: Iterable[Snapshot]) -> dict[tuple[str, str], Snapshot]:
    latest = {}
    for snapshot in snapshots:
        key = (snapshot.channel, snapshot.content_id)
        if key not in latest or snapshot.observed > latest[key].observed:
            latest[key] = snapshot
    return latest

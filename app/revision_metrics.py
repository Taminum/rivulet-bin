from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import LargeBinary, cast, func, select
from sqlalchemy.orm import Session

from app.models import Paste, PasteRevision


@dataclass(frozen=True)
class RevisionMetrics:
    total_revisions: int
    total_content_bytes: int
    average_content_bytes: float
    max_content_bytes: int
    by_event: dict[str, int]
    top_pastes: list[dict[str, object]]
    growth_by_day: list[dict[str, object]]

    def to_dict(self) -> dict[str, object]:
        return {
            "total_revisions": self.total_revisions,
            "total_content_bytes": self.total_content_bytes,
            "average_content_bytes": self.average_content_bytes,
            "max_content_bytes": self.max_content_bytes,
            "by_event": dict(self.by_event),
            "top_pastes": list(self.top_pastes),
            "growth_by_day": list(self.growth_by_day),
        }


def _serialize_day(value: object) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _content_byte_length(session: Session):
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        return func.octet_length(PasteRevision.content)
    return func.length(cast(PasteRevision.content, LargeBinary))


def collect_revision_metrics(session: Session, *, top_limit: int = 10) -> RevisionMetrics:
    content_length = _content_byte_length(session)
    total_revisions, total_bytes, max_bytes = session.execute(
        select(
            func.count(PasteRevision.id),
            func.coalesce(func.sum(content_length), 0),
            func.coalesce(func.max(content_length), 0),
        )
    ).one()
    total_revisions = int(total_revisions or 0)
    total_bytes = int(total_bytes or 0)
    max_bytes = int(max_bytes or 0)

    by_event = {
        str(event or "unknown"): int(count)
        for event, count in session.execute(
            select(PasteRevision.event, func.count(PasteRevision.id)).group_by(PasteRevision.event)
        ).all()
    }

    top_pastes = [
        {
            "slug": slug,
            "revisions": int(revision_count),
            "content_bytes": int(content_bytes or 0),
        }
        for slug, revision_count, content_bytes in session.execute(
            select(
                Paste.slug,
                func.count(PasteRevision.id),
                func.coalesce(func.sum(content_length), 0),
            )
            .join(PasteRevision, PasteRevision.paste_id == Paste.id)
            .group_by(Paste.id, Paste.slug)
            .order_by(func.coalesce(func.sum(content_length), 0).desc())
            .limit(top_limit)
        ).all()
    ]

    day_expression = func.date(PasteRevision.created_at)
    growth_by_day = [
        {
            "day": _serialize_day(day),
            "revisions": int(revision_count),
            "content_bytes": int(content_bytes or 0),
        }
        for day, revision_count, content_bytes in session.execute(
            select(
                day_expression,
                func.count(PasteRevision.id),
                func.coalesce(func.sum(content_length), 0),
            )
            .group_by(day_expression)
            .order_by(day_expression)
        ).all()
    ]

    return RevisionMetrics(
        total_revisions=total_revisions,
        total_content_bytes=total_bytes,
        average_content_bytes=(total_bytes / total_revisions) if total_revisions else 0.0,
        max_content_bytes=max_bytes,
        by_event=by_event,
        top_pastes=top_pastes,
        growth_by_day=growth_by_day,
    )

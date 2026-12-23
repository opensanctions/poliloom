"""Clean up the Wikidata cache and pending proposals after a completed import."""

from collections import defaultdict
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import (
    Action,
    Country,
    Language,
    Location,
    Politician,
    Position,
    Statement,
    WikidataEntity,
    WikidataRelation,
    WikipediaLink,
    WikipediaProject,
)
from ..proposals import is_applicable


def _retire_stale_actions(session: Session) -> int:
    pending = Action.is_accepted.is_(None)
    query = (
        select(Action)
        .where(pending)
        .order_by(Action.subject_id)
        .execution_options(yield_per=500)
    )
    retired = 0
    for actions in session.scalars(query).partitions():
        subjects = {action.subject_id for action in actions}
        by_subject = defaultdict(dict)
        for stmt in session.scalars(
            select(Statement).where(Statement.subject_id.in_(subjects))
        ):
            by_subject[stmt.subject_id][stmt.wikidata_statement_id] = stmt

        stale = [
            action.id
            for action in actions
            if not is_applicable(action, by_subject[action.subject_id])
        ]
        if stale:
            # A reviewer may have decided an action since the batch was read.
            retired += session.execute(
                delete(Action).where(pending, Action.id.in_(stale))
            ).rowcount
    return retired


def delete_stale_records(session: Session, cutoff: datetime) -> dict[str, int]:
    """Delete stale records, then check pending work against the surviving cache.

    Import upserts refresh updated_at even for unchanged data. Using the previous
    dump protects live writes made while the latest snapshot was being published.
    """

    def retire(model):
        return session.execute(delete(model).where(model.updated_at <= cutoff)).rowcount

    return {
        "entities": retire(WikidataEntity),
        "positions": retire(Position),
        "locations": retire(Location),
        "countries": retire(Country),
        "languages": retire(Language),
        "Wikipedia projects": retire(WikipediaProject),
        "politicians": retire(Politician),
        "statements": retire(Statement),
        "relations": retire(WikidataRelation),
        "Wikipedia links": retire(WikipediaLink),
        "pending actions": _retire_stale_actions(session),
    }

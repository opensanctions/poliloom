"""Run the editor on accumulated evidence and store distinct review actions."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from .editor import edit
from .models import Action, ActionEvidence, Passage, Politician
from .proposals import action_key, validate_proposal


def store_actions(db: Session, politician: Politician, actions: list[Action]) -> int:
    """Keep a change with different evidence separate, even after a decision."""
    count = 0
    for action in actions:
        if action.politician_id != politician.id or any(
            p.politician_id != politician.id for p in action.passages
        ):
            raise ValueError("Action and evidence must belong to this politician")
        validate_proposal(action, politician.wikidata_id)
        passage_ids = {p.id for p in action.passages}
        if not passage_ids or None in passage_ids:
            raise ValueError("An editor action must cite at least one stored passage")
        key = action_key(action, passage_ids)
        action_id = db.scalar(
            insert(Action)
            .values(
                politician_id=politician.id,
                action_key=key,
                target_wikidata_statement_id=action.target_wikidata_statement_id,
                before=action.before,
                after=action.after,
                references_to_add=action.references_to_add,
            )
            .on_conflict_do_nothing(index_elements=[Action.action_key])
            .returning(Action.id)
        )
        if action_id is None:
            continue
        db.execute(
            insert(ActionEvidence),
            [{"action_id": action_id, "passage_id": pid} for pid in passage_ids],
        )
        count += 1
    return count


async def enrich_politician(db: Session, politician_id: UUID) -> int:
    politician = db.get_one(Politician, politician_id)
    passages = list(
        db.scalars(
            select(Passage)
            .where(Passage.politician_id == politician_id)
            .order_by(Passage.created_at, Passage.id)
            .options(joinedload(Passage.source))
        )
    )
    actions = await edit(db, politician, passages)
    return store_actions(db, politician, actions)

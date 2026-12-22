"""Run the editor on accumulated evidence and store distinct review actions."""

from collections import defaultdict
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from .editor import edit
from .models import Action, ActionEvidence, Passage, Politician, Statement
from .proposals import action_group_key, action_key, is_applicable, validate_proposal


def store_actions(db: Session, politician: Politician, actions: list[Action]) -> None:
    """Store distinct proposals, requiring new evidence after rejection."""
    if not actions:
        return
    # The editor validated against the snapshot from before the model call.
    statements = {
        stmt.wikidata_statement_id: stmt
        for stmt in db.scalars(
            select(Statement)
            .where(Statement.subject_id == politician.wikidata_id)
            .execution_options(populate_existing=True)
        )
    }
    rejected_passages: dict[str, set[UUID]] = defaultdict(set)
    for rejected, cited_ids in db.execute(
        select(Action, func.array_agg(ActionEvidence.passage_id))
        .join(ActionEvidence)
        .where(
            Action.subject_id == politician.wikidata_id, Action.is_accepted.is_(False)
        )
        .group_by(Action.id)
    ):
        rejected_passages[action_group_key(rejected)].update(cited_ids)

    for action in actions:
        if action.subject_id != politician.wikidata_id or any(
            p.subject_id != politician.wikidata_id for p in action.passages
        ):
            raise ValueError("Action and evidence must belong to this politician")
        validate_proposal(action)
        passage_ids = {p.id for p in action.passages}
        if not passage_ids or None in passage_ids:
            raise ValueError("An editor action must cite at least one stored passage")
        if not is_applicable(action, statements):
            continue
        if passage_ids <= rejected_passages[action_group_key(action)]:
            continue
        key = action_key(action, passage_ids)
        action_id = db.scalar(
            insert(Action)
            .values(
                subject_id=politician.wikidata_id,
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


async def enrich_politician(db: Session, subject_id: str) -> None:
    politician = db.get_one(Politician, subject_id)
    passages = list(
        db.scalars(
            select(Passage)
            .where(Passage.subject_id == subject_id)
            .order_by(Passage.created_at, Passage.id)
            .options(joinedload(Passage.source))
        )
    )
    actions = await edit(db, politician, passages)
    # Do not publish new work if membership disappeared during the model call.
    db.get_one(Politician, subject_id, with_for_update={"of": Politician, "read": True})
    store_actions(db, politician, actions)

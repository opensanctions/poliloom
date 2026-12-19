"""Multilingual Wikidata context for the extractor, editor and search tools."""

from collections import defaultdict
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Language, SourceLanguage, WikidataEntity, WikidataRelation


def prompt_languages(db: Session, source_ids: set[UUID]) -> set[str]:
    codes = db.scalars(
        select(
            func.coalesce(
                Language.wikimedia_code,
                Language.iso_639_1,
                Language.iso_639_3,
                Language.iso_639_2,
            )
        )
        .join(SourceLanguage, SourceLanguage.language_id == Language.wikidata_id)
        .where(SourceLanguage.source_id.in_(source_ids))
    )
    return {"mul", "en"} | {code for code in codes if code}


def _terms(terms: dict[str, str | list[str]], languages: set[str]) -> set[str]:
    """Use all distinct terms for this field when none match the evidence languages."""
    selected = {lang for lang in languages if terms.get(lang)}
    result = set()
    for lang in selected or terms:
        values = terms[lang]
        result.update([values] if isinstance(values, str) else values)
    return result


def entity_context(db: Session, ids: set[str], languages: set[str]) -> dict:
    """Describe the requested items and their immediate relations, once per QID."""
    if not ids:
        return {}
    relations = defaultdict(lambda: defaultdict(list))
    related = set()
    for child, kind, parent in db.execute(
        select(
            WikidataRelation.child_entity_id,
            WikidataRelation.relation_type,
            WikidataRelation.parent_entity_id,
        )
        .where(WikidataRelation.child_entity_id.in_(ids))
        .distinct()
        .order_by(WikidataRelation.parent_entity_id)
    ):
        relations[child][kind.name.lower().replace("_", " ")].append(parent)
        related.add(parent)

    entities = {}
    for entity in db.scalars(
        select(WikidataEntity)
        .where(WikidataEntity.wikidata_id.in_(ids | related))
        .order_by(WikidataEntity.wikidata_id)
    ):
        qid = entity.wikidata_id
        labels = _terms(entity.labels, languages)
        item = {"labels": sorted(labels)}
        if aliases := _terms(entity.aliases, languages) - labels:
            item["aliases"] = sorted(aliases)
        if descriptions := _terms(entity.descriptions, languages):
            item["descriptions"] = sorted(descriptions)
        if qid in relations:
            item["relations"] = relations[qid]
        entities[qid] = item
    return entities

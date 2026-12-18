"""Wikidata politician importing functions."""

import logging
from collections.abc import Iterator
from functools import partial
from itertools import batched

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_engine
from ..dump_reader import parallel_scan
from ..models import (
    Country,
    Location,
    Politician,
    Position,
    PropertyType,
    Statement,
    WikidataEntity,
    WikipediaLink,
    WikipediaProject,
)
from ..wikidata.entity_processor import WikidataEntityProcessor
from ..wikidata.rest import action_api_statement_to_rest
from . import worker_engine

logger = logging.getLogger(__name__)

DEPENDENT_UPSERT_CHUNK_SIZE = 5000


def _is_politician(
    entity: WikidataEntityProcessor, relevant_position_qids: frozenset[str]
) -> bool:
    """Check if entity is a politician based on occupation or positions held in our database."""
    # Must be human first
    instance_ids = entity.get_instance_of_ids()
    if "Q5" not in instance_ids:
        return False

    # Check occupation for politician
    occupation_claims = entity.get_truthy_claims("P106")
    for claim in occupation_claims:
        try:
            occupation_id = claim["mainsnak"]["datavalue"]["value"]["id"]
            if occupation_id == "Q82955":  # politician
                return True
        except (KeyError, TypeError):
            continue

    # Check if they have any position held that exists in our database
    position_claims = entity.get_truthy_claims(PropertyType.POSITION.value)
    for claim in position_claims:
        try:
            position_id = claim["mainsnak"]["datavalue"]["value"]["id"]
            if position_id in relevant_position_qids:
                return True
        except (KeyError, TypeError):
            continue
    return False


def _should_import_politician(entity: WikidataEntityProcessor) -> bool:
    """Check if politician should be imported based on death/birth date filtering."""
    # Check if politician is deceased (has death date P570)
    death_claims = entity.get_truthy_claims(PropertyType.DEATH_DATE.value)
    if len(death_claims) > 0:
        for claim in death_claims:
            death_info = entity.extract_date_from_claim(claim)
            if death_info and death_info.is_over_years_ago(5):
                return False
    else:
        # No death date - check if born over 120 years ago
        birth_claims = entity.get_truthy_claims(PropertyType.BIRTH_DATE.value)
        for claim in birth_claims:
            birth_info = entity.extract_date_from_claim(claim)
            if birth_info and birth_info.is_over_years_ago(120):
                return False

    return True


def _insert_politicians_batch(politicians: list[dict], session: Session) -> None:
    """Insert a batch of politicians into the database.

    Search indexing is handled separately by the index-rebuild command.
    """
    if not politicians:
        return

    # First, ensure WikidataEntity records exist for all politicians
    wikidata_data = [
        {
            "wikidata_id": p["wikidata_id"],
            **p["terms"],
        }
        for p in politicians
    ]
    WikidataEntity.upsert_batch(session, wikidata_data)

    # Upsert politicians, then map QIDs to politician IDs. Existing rows are
    # not updated (their terms live on wikidata_entities), so RETURNING would
    # skip them on re-import.
    politician_data = [
        {
            "wikidata_id": p["wikidata_id"],
            "wikidata_id_numeric": p.get("wikidata_id_numeric"),
        }
        for p in politicians
    ]
    Politician.upsert_batch(session, politician_data)

    ids_by_qid = {
        wikidata_id: politician_id
        for politician_id, wikidata_id in session.execute(
            select(Politician.id, Politician.wikidata_id).where(
                Politician.wikidata_id.in_([p["wikidata_id"] for p in politicians])
            )
        ).all()
    }

    # Collect dependent rows for bounded batch upserts
    statement_batch = []
    wikipedia_batch = []
    for politician_data in politicians:
        politician_id = ids_by_qid[politician_data["wikidata_id"]]
        # Store canonical REST statement documents for tracked claims
        # (birth/death dates, positions, citizenships, birthplaces)
        statement_batch.extend(
            {"politician_id": politician_id, "document": document}
            for document in politician_data.get("statements", [])
        )

        wikipedia_batch.extend(
            {
                "politician_id": politician_id,
                "url": wiki_link["url"],
                "wikipedia_project_id": wiki_link["wikipedia_project_id"],
            }
            for wiki_link in politician_data.get("wikipedia_links", [])
        )

    for chunk in batched(statement_batch, DEPENDENT_UPSERT_CHUNK_SIZE):
        Statement.upsert_batch(session, list(chunk))
    for chunk in batched(wikipedia_batch, DEPENDENT_UPSERT_CHUNK_SIZE):
        WikipediaLink.upsert_batch(session, list(chunk))

    session.commit()

    logger.debug(f"Processed {len(politicians)} politicians (upserted)")


def _process_politicians_chunk(
    entities: Iterator[WikidataEntityProcessor],
    *,
    position_qids: frozenset[str],
    location_qids: frozenset[str],
    country_qids: frozenset[str],
    wikipedia_projects: dict[str, str],
    batch_size: int,
) -> int:
    politicians = []
    politician_count = 0
    for entity in entities:
        entity_id = entity.get_wikidata_id()
        if not entity_id:
            continue

        # Check if it's a politician and should be imported
        if _is_politician(entity, position_qids) and _should_import_politician(entity):
            # Build complete politician dict with all relationships
            wikidata_id = entity.get_wikidata_id()
            # Extract numeric ID from QID (strip 'Q' prefix)
            wikidata_id_numeric = None
            if wikidata_id and wikidata_id.startswith("Q"):
                try:
                    wikidata_id_numeric = int(wikidata_id[1:])
                except ValueError:
                    pass

            politician_data = {
                "wikidata_id": wikidata_id,
                "wikidata_id_numeric": wikidata_id_numeric,
                "terms": entity.get_terms(),
                "statements": [],
                "wikipedia_links": [],
            }

            # Extract statements (birth date, death date, etc.) as canonical
            # REST statement documents; the dump is trusted, so a malformed
            # tracked claim fails the import
            birth_claims = entity.get_truthy_claims(PropertyType.BIRTH_DATE.value)
            for claim in birth_claims:
                if entity.extract_date_from_claim(claim):
                    politician_data["statements"].append(
                        action_api_statement_to_rest(claim)
                    )

            death_claims = entity.get_truthy_claims(PropertyType.DEATH_DATE.value)
            for claim in death_claims:
                if entity.extract_date_from_claim(claim):
                    politician_data["statements"].append(
                        action_api_statement_to_rest(claim)
                    )

            # Extract positions held - only include positions that exist in our database
            position_claims = entity.get_truthy_claims(PropertyType.POSITION.value)

            for claim in position_claims:
                if "mainsnak" in claim and "datavalue" in claim["mainsnak"]:
                    position_id = claim["mainsnak"]["datavalue"]["value"]["id"]

                    # Only include positions that are in our database
                    if position_qids and position_id not in position_qids:
                        continue

                    politician_data["statements"].append(
                        action_api_statement_to_rest(claim)
                    )

            # Extract citizenships - only include countries that exist in our database
            citizenship_claims = entity.get_truthy_claims(
                PropertyType.CITIZENSHIP.value
            )
            for claim in citizenship_claims:
                if "mainsnak" in claim and "datavalue" in claim["mainsnak"]:
                    citizenship_id = claim["mainsnak"]["datavalue"]["value"]["id"]
                    # Only include countries that are in our database
                    if country_qids and citizenship_id in country_qids:
                        politician_data["statements"].append(
                            action_api_statement_to_rest(claim)
                        )

            # Extract birthplaces - include all locations that exist in our database
            birthplace_claims = entity.get_truthy_claims(PropertyType.BIRTHPLACE.value)
            for claim in birthplace_claims:
                if "mainsnak" in claim and "datavalue" in claim["mainsnak"]:
                    birthplace_id = claim["mainsnak"]["datavalue"]["value"]["id"]
                    # Only include locations that are in our database
                    if location_qids and birthplace_id in location_qids:
                        politician_data["statements"].append(
                            action_api_statement_to_rest(claim)
                        )

            # Extract Wikipedia links from sitelinks
            if entity.sitelinks:
                for site_key, sitelink in entity.sitelinks.items():
                    if site_key.endswith("wiki") and site_key not in (
                        "commonswiki",
                        "simplewiki",
                    ):  # Wikipedia sites, exclude commons and simple
                        language = site_key.replace("wiki", "")
                        url = f"https://{language}.wikipedia.org/wiki/{sitelink['title'].replace(' ', '_')}"

                        # Match URL to wikipedia project
                        url_prefix = f"https://{language}.wikipedia.org"
                        wikipedia_project_id = wikipedia_projects.get(url_prefix)

                        # Only add if we have a matching wikipedia project
                        if wikipedia_project_id:
                            politician_data["wikipedia_links"].append(
                                {
                                    "url": url,
                                    "wikipedia_project_id": wikipedia_project_id,
                                }
                            )

            politicians.append(politician_data)
            politician_count += 1

        # Process batches when they reach the batch size
        if len(politicians) >= batch_size:
            with Session(worker_engine()) as session:
                _insert_politicians_batch(politicians, session)
            politicians = []

    if politicians:
        with Session(worker_engine()) as session:
            _insert_politicians_batch(politicians, session)
    return politician_count


def import_politicians(
    dump_file_path: str,
    batch_size: int = 1000,
) -> None:
    """
    Import politicians from the Wikidata dump using parallel processing.

    Args:
        dump_file_path: Path to the Wikidata JSON dump file
        batch_size: Number of entities to process in each database batch
    """
    # Load existing entity QIDs from database for filtering
    with Session(get_engine()) as session:
        position_qids = frozenset(
            session.scalars(
                select(Position.wikidata_id).where(Position.wikidata_id.isnot(None))
            )
        )
        location_qids = frozenset(
            session.scalars(
                select(Location.wikidata_id).where(Location.wikidata_id.isnot(None))
            )
        )
        country_qids = frozenset(
            session.scalars(
                select(Country.wikidata_id).where(Country.wikidata_id.isnot(None))
            )
        )

        # Load wikipedia projects to map URLs to project IDs
        wikipedia_project_rows = session.query(
            WikipediaProject.wikidata_id, WikipediaProject.official_website
        ).all()

        # Create mapping from URL prefix to wikidata_id
        # e.g., "https://en.wikipedia.org" -> "Q328"
        wikipedia_projects = {}
        for wikidata_id, official_website in wikipedia_project_rows:
            if official_website and "wikipedia.org" in official_website:
                # Extract base URL without path (e.g., https://en.wikipedia.org)
                url_parts = official_website.split("/")
                if len(url_parts) >= 3:
                    url_prefix = f"{url_parts[0]}//{url_parts[2]}"
                    wikipedia_projects[url_prefix] = wikidata_id

        logger.info(f"Filtering for {len(position_qids)} positions")
        logger.info(f"Filtering for {len(location_qids)} locations")
        logger.info(f"Filtering for {len(country_qids)} countries")
        logger.info(f"Loaded {len(wikipedia_projects)} wikipedia projects")

    process = partial(
        _process_politicians_chunk,
        position_qids=position_qids,
        location_qids=location_qids,
        country_qids=country_qids,
        wikipedia_projects=wikipedia_projects,
        batch_size=batch_size,
    )
    total_politicians = sum(parallel_scan(dump_file_path, process))
    logger.info("Extracted %d politicians", total_politicians)

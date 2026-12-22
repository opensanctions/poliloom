"""Test configuration and fixtures for PoliLoom tests."""

import json
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from unittest.mock import Mock as SyncMock

import pytest
from alembic.config import Config
from pravda import Snapshot
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel
from sqlalchemy.orm import Session

from alembic import command
from poliloom.archiving import archive_storage
from poliloom.database import get_engine
from poliloom.models import (
    Country,
    Language,
    Location,
    Passage,
    Politician,
    Position,
    Source,
    SourceLanguage,
    Statement,
    WikidataEntity,
    WikidataEntityMixin,
    WikipediaLink,
)


def make_passage(*, quotation: str, node: int = 0, **kwargs) -> Passage:
    """A test quotation occupying one text node in the source."""
    return Passage(
        quotation=quotation,
        start_node=node,
        start_offset=0,
        end_node=node,
        end_offset=len(quotation.encode("utf-16-le")) // 2,
        **kwargs,
    )


def make_terms(name: str | None = None, aliases: list[str] | None = None) -> dict:
    """Build term maps shaped like the importer's get_terms() output."""
    return {
        "labels": {"en": name} if name else {},
        "descriptions": {},
        "aliases": {"en": aliases} if aliases else {},
    }


def create_with_entity(entity_cls, session, wikidata_id: str, terms: dict):
    """Create an entity with its associated WikidataEntity.

    Other properties can be set on the returned entity after creation.
    """
    wikidata_entity = WikidataEntity(wikidata_id=wikidata_id, **terms)
    session.add(wikidata_entity)

    entity = entity_cls(wikidata_id=wikidata_id)
    session.add(entity)

    return entity


@pytest.fixture
def mock_find_similar(db_session, monkeypatch):
    """Use database labels and aliases instead of Meilisearch in search tests."""

    @classmethod
    def find_similar(cls, query, limit=100):
        query = query.lower()
        matches = []
        for entity in db_session.query(cls):
            terms = entity.wikidata_entity
            values = list(terms.labels.values())
            for aliases in terms.aliases.values():
                values.extend(aliases)
            if any(query in value.lower() for value in values):
                matches.append(entity.wikidata_id)
        return matches[:limit]

    monkeypatch.setattr(WikidataEntityMixin, "find_similar", find_similar)


async def captured_page(
    url: str,
    html: str | None = None,
    *,
    status: int | None = 200,
    error: str | None = None,
) -> Snapshot:
    """Provide recorded evidence instead of visiting a live site in tests."""
    storage = archive_storage()
    return Snapshot(
        id=uuid.uuid4(),
        url=url,
        final_url=url,
        captured_at=datetime.now(UTC),
        http_status=status,
        error=error,
        rendered_html=await storage.put_artifact(html.encode(), "html", url)
        if html is not None
        else None,
        http_archive=await storage.put_artifact(b'{"log":{"entries":[]}}', "har", url)
        if status is not None
        else None,
    )


def structured_responses(fields):
    """Answer concurrent enrichment calls by the field in each native output schema."""

    async def respond(messages, info):
        output = info.model_request_parameters.output_object
        (field,) = output.json_schema["properties"]
        value = fields[field]
        if isinstance(value, Exception):
            raise value
        return ModelResponse(parts=[TextPart(json.dumps({field: value}))])

    return FunctionModel(respond)


@pytest.fixture(scope="session", autouse=True)
def disable_model_requests():
    with override_allow_model_requests(False):
        yield


@pytest.fixture(autouse=True)
def mock_search():
    """Fail on unexpected Meilisearch access instead of contacting a live index."""
    with patch(
        "poliloom.search.get_client",
        side_effect=AssertionError("Unexpected Meilisearch access"),
    ):
        yield


@pytest.fixture(scope="session")
def setup_test_database():
    """Run the real migrations once, in the test search_path set by pytest."""
    engine = get_engine()
    config = Config()
    config.set_main_option("script_location", "alembic")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE SCHEMA poliloom_tests")
    try:
        command.upgrade(config, "head")
        yield engine
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP SCHEMA poliloom_tests CASCADE")


@pytest.fixture
def db_session(setup_test_database):
    """Provide a database session for tests with transaction rollback.

    Each test runs in a transaction that is rolled back after the test completes.
    This ensures test isolation without needing to recreate the database schema.
    """
    with setup_test_database.connect() as connection:
        transaction = connection.begin()
        try:
            # Session commits and rollbacks must not end the test's transaction.
            with Session(
                bind=connection, join_transaction_mode="create_savepoint"
            ) as session:
                yield session
        finally:
            transaction.rollback()


# Entity fixtures - created and committed to database
@pytest.fixture
def sample_politician(db_session):
    """Return a created politician entity."""
    politician = create_with_entity(
        Politician,
        db_session,
        "Q123456",
        make_terms("Test Politician", aliases=["John Doe", "Test Person"]),
    )
    db_session.flush()
    return politician


@pytest.fixture
def sample_position(db_session):
    """Return a created position entity."""
    position = create_with_entity(
        Position, db_session, "Q30185", make_terms("Test Position")
    )
    db_session.flush()
    return position


@pytest.fixture
def sample_location(db_session):
    """Return a created location entity with aliases for fuzzy search."""
    location = create_with_entity(
        Location,
        db_session,
        "Q28513",
        make_terms("Test Location", aliases=["Test Loc"]),
    )
    db_session.flush()
    return location


@pytest.fixture
def sample_country(db_session):
    """Return a created country entity."""
    country = create_with_entity(
        Country, db_session, "Q30", make_terms("United States")
    )
    country.iso_code = "US"
    db_session.flush()
    return country


@pytest.fixture
def sample_germany_country(db_session):
    """Return a created Germany country entity."""
    country = create_with_entity(Country, db_session, "Q183", make_terms("Germany"))
    country.iso_code = "DE"
    db_session.flush()
    return country


@pytest.fixture
def sample_france_country(db_session):
    """Return a created France country entity."""
    country = create_with_entity(Country, db_session, "Q142", make_terms("France"))
    country.iso_code = "FR"
    db_session.flush()
    return country


@pytest.fixture
def sample_argentina_country(db_session):
    """Return a created Argentina country entity."""
    country = create_with_entity(Country, db_session, "Q414", make_terms("Argentina"))
    country.iso_code = "AR"
    db_session.flush()
    return country


@pytest.fixture
def sample_spain_country(db_session):
    """Return a created Spain country entity."""
    country = create_with_entity(Country, db_session, "Q29", make_terms("Spain"))
    country.iso_code = "ES"
    db_session.flush()
    return country


@pytest.fixture
def sample_language(db_session):
    """Return a created language entity."""
    language = create_with_entity(Language, db_session, "Q1860", make_terms("English"))
    language.iso_639_1 = "en"
    language.iso_639_2 = "eng"
    db_session.flush()
    return language


@pytest.fixture
def sample_german_language(db_session):
    """Return a created German language entity."""
    language = create_with_entity(Language, db_session, "Q188", make_terms("German"))
    language.iso_639_1 = "de"
    language.iso_639_2 = "deu"
    db_session.flush()
    return language


@pytest.fixture
def sample_french_language(db_session):
    """Return a created French language entity."""
    language = create_with_entity(Language, db_session, "Q150", make_terms("French"))
    language.iso_639_1 = "fr"
    language.iso_639_2 = "fra"
    db_session.flush()
    return language


@pytest.fixture
def sample_source(db_session):
    """Return a created source entity."""
    source = Source(
        url="https://en.wikipedia.org/wiki/Test_Page",
        fetch_timestamp=datetime.now(UTC),
    )
    db_session.add(source)
    db_session.flush()
    return source


@pytest.fixture
def create_source(db_session):
    """Factory fixture to create sources with language links.

    Returns a function that creates a Source with optional language associations.
    """

    def _create_source(url, languages=None):
        """Create a source with optional language links.

        Args:
            url: Page URL
            languages: Optional list of Language entities to link to this source

        Returns:
            Created Source instance
        """
        source = Source(
            url=url,
            fetch_timestamp=datetime.now(UTC),
        )
        db_session.add(source)
        db_session.flush()

        # Create language links if provided
        if languages:
            for language in languages:
                lang_link = SourceLanguage(
                    source_id=source.id, language_id=language.wikidata_id
                )
                db_session.add(lang_link)
            db_session.flush()

        return source

    return _create_source


@pytest.fixture
def sample_wikipedia_project(db_session, sample_language):
    """Return a created English Wikipedia project entity with LANGUAGE_OF_WORK relation."""
    from poliloom.models import RelationType, WikidataRelation, WikipediaProject

    wp = create_with_entity(
        WikipediaProject, db_session, "Q328", make_terms("English Wikipedia")
    )
    wp.official_website = "https://en.wikipedia.org"

    # Create LANGUAGE_OF_WORK relation
    relation = WikidataRelation(
        parent_entity_id=sample_language.wikidata_id,
        child_entity_id=wp.wikidata_id,
        relation_type=RelationType.LANGUAGE_OF_WORK,
        statement_id="test_en_wp_lang",
    )
    db_session.add(relation)
    db_session.flush()
    return wp


@pytest.fixture
def sample_german_wikipedia_project(db_session, sample_german_language):
    """Return a created German Wikipedia project entity with LANGUAGE_OF_WORK relation."""
    from poliloom.models import RelationType, WikidataRelation, WikipediaProject

    wp = create_with_entity(
        WikipediaProject, db_session, "Q48183", make_terms("German Wikipedia")
    )
    wp.official_website = "https://de.wikipedia.org"

    # Create LANGUAGE_OF_WORK relation
    relation = WikidataRelation(
        parent_entity_id=sample_german_language.wikidata_id,
        child_entity_id=wp.wikidata_id,
        relation_type=RelationType.LANGUAGE_OF_WORK,
        statement_id="test_de_wp_lang",
    )
    db_session.add(relation)
    db_session.flush()
    return wp


@pytest.fixture
def sample_french_wikipedia_project(db_session, sample_french_language):
    """Return a created French Wikipedia project entity with LANGUAGE_OF_WORK relation."""
    from poliloom.models import RelationType, WikidataRelation, WikipediaProject

    wp = create_with_entity(
        WikipediaProject, db_session, "Q8447", make_terms("French Wikipedia")
    )
    wp.official_website = "https://fr.wikipedia.org"

    # Create LANGUAGE_OF_WORK relation
    relation = WikidataRelation(
        parent_entity_id=sample_french_language.wikidata_id,
        child_entity_id=wp.wikidata_id,
        relation_type=RelationType.LANGUAGE_OF_WORK,
        statement_id="test_fr_wp_lang",
    )
    db_session.add(relation)
    db_session.flush()
    return wp


@pytest.fixture
def sample_spanish_language(db_session):
    """Return a created Spanish language entity."""
    language = create_with_entity(Language, db_session, "Q1321", make_terms("Spanish"))
    language.iso_639_1 = "es"
    language.iso_639_2 = "spa"
    db_session.flush()
    return language


@pytest.fixture
def sample_spanish_wikipedia_project(db_session, sample_spanish_language):
    """Return a created Spanish Wikipedia project entity with LANGUAGE_OF_WORK relation."""
    from poliloom.models import RelationType, WikidataRelation, WikipediaProject

    wp = create_with_entity(
        WikipediaProject, db_session, "Q8449", make_terms("Spanish Wikipedia")
    )
    wp.official_website = "https://es.wikipedia.org"

    # Create LANGUAGE_OF_WORK relation
    relation = WikidataRelation(
        parent_entity_id=sample_spanish_language.wikidata_id,
        child_entity_id=wp.wikidata_id,
        relation_type=RelationType.LANGUAGE_OF_WORK,
        statement_id="test_es_wp_lang",
    )
    db_session.add(relation)
    db_session.flush()
    return wp


@pytest.fixture
def create_wikipedia_link(db_session):
    """Factory fixture to create Wikipedia links easily.

    Returns a function that creates a WikipediaLink given a politician and Wikipedia project.
    """

    def _create_link(politician, wikipedia_project):
        url = f"{wikipedia_project.official_website}/wiki/{politician.wikidata_id}"

        link = WikipediaLink(
            subject_id=politician.wikidata_id,
            url=url,
            wikipedia_project_id=wikipedia_project.wikidata_id,
        )
        db_session.add(link)
        return link

    return _create_link


@pytest.fixture
def sample_wikipedia_link(db_session, sample_politician, sample_wikipedia_project):
    """Return a created Wikipedia link entity."""
    wikipedia_link = WikipediaLink(
        subject_id=sample_politician.wikidata_id,
        url="https://en.wikipedia.org/wiki/Test_Politician",
        wikipedia_project_id=sample_wikipedia_project.wikidata_id,
    )
    db_session.add(wikipedia_link)
    db_session.flush()
    return wikipedia_link


@pytest.fixture
def create_citizenship(db_session):
    """Factory to create live P27 citizenship statements."""

    def _create_citizenship(politician, country):
        """Create a citizenship statement for a politician.

        Args:
            politician: Politician instance
            country: Country instance

        Returns:
            Created Statement instance
        """
        statement = Statement(
            subject_id=politician.wikidata_id,
            document={
                "id": f"{politician.wikidata_id}$p27-{uuid.uuid4()}",
                "rank": "normal",
                "property": {"id": "P27", "data_type": "wikibase-item"},
                "value": {"type": "value", "content": country.wikidata_id},
            },
        )
        db_session.add(statement)
        db_session.flush()
        return statement

    return _create_citizenship


# API Test Fixtures


@pytest.fixture
def client(db_session):
    """Create a FastAPI test client with overridden database session.

    Uses dependency_overrides to inject the transaction-based test session
    into all API endpoints, ensuring test isolation.
    """
    from fastapi.testclient import TestClient

    from poliloom.api import app
    from poliloom.database import get_db_session

    def override_get_db():
        """Override database session to use the test transaction."""
        yield db_session

    # Override the dependencies
    app.dependency_overrides[get_db_session] = override_get_db

    yield TestClient(app)

    # Clean up the override after the test
    app.dependency_overrides.clear()


@pytest.fixture
def mock_auth():
    """Mock authentication for API tests.

    Returns authorization headers dict and mocks the OAuth handler
    to return a user with a JWT token.
    """
    from poliloom.api.auth import User

    with patch("poliloom.api.auth.get_oauth_handler") as mock_get_oauth_handler:
        mock_user = User(user_id=12345, jwt_token="mock_jwt_token_for_testing")
        mock_oauth_handler = SyncMock()
        mock_oauth_handler.verify_jwt_token = AsyncMock(return_value=mock_user)
        mock_get_oauth_handler.return_value = mock_oauth_handler
        yield {"Authorization": "Bearer valid_jwt_token"}

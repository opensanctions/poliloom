"""Supporting entity models: Country, Language, Location, Position."""

from typing import Any, ClassVar

from sqlalchemy import Column, String
from sqlalchemy.orm import relationship

from .base import (
    Base,
    LanguageCodeMixin,
    TimestampMixin,
    UpsertMixin,
)
from .wikidata import HierarchyRule, WikidataEntityMixin


class Country(
    Base,
    TimestampMixin,
    UpsertMixin,
    WikidataEntityMixin,
):
    """Country entity for storing country information."""

    __tablename__ = "countries"

    _search_indexed = True

    # UpsertMixin configuration
    _upsert_update_columns: ClassVar[list[str]] = ["iso_code"]

    # Hierarchy configuration for import filtering
    _hierarchy: ClassVar[dict[HierarchyRule, list[str]]] = {
        HierarchyRule.WEAK_INCLUDE: [
            "Q6256",  # country
            "Q3624078",  # sovereign state
            "Q20181813",  # disputed territory
            "Q1520223",  # constituent country
            "Q1489259",  # dependent territory
            "Q1048835",  # political territorial entity
        ]
    }

    iso_code = Column(String, index=True)  # ISO 3166-1 alpha-2 code

    @classmethod
    def should_import(
        cls, entity, instance_ids: set, subclass_ids: set
    ) -> dict[str, Any] | None:
        """Determine if this country entity should be imported.

        Args:
            entity: WikidataEntityProcessor instance
            instance_ids: Set of P31 (instance of) QIDs
            subclass_ids: Set of P279 (subclass of) QIDs

        Returns:
            Dict with additional fields to add, or None if should not import
        """
        # Extract ISO 3166-1 alpha-2 code for countries (P297)
        iso_claims = entity.get_truthy_claims("P297")
        for claim in iso_claims:
            try:
                iso_code = claim["mainsnak"]["datavalue"]["value"]
                return {"iso_code": iso_code}
            except (KeyError, TypeError):
                continue

        # Only import countries that have an ISO code
        return None


class Language(
    Base,
    TimestampMixin,
    LanguageCodeMixin,
    UpsertMixin,
    WikidataEntityMixin,
):
    """Language entity for storing language information."""

    __tablename__ = "languages"

    # UpsertMixin configuration
    _upsert_update_columns: ClassVar[list[str]] = [
        "iso_639_1",
        "iso_639_2",
        "iso_639_3",
        "wikimedia_code",
    ]

    # Hierarchy configuration for import filtering
    _hierarchy: ClassVar[dict[HierarchyRule, list[str]]] = {
        HierarchyRule.WEAK_INCLUDE: ["Q34770"],  # language
    }

    @classmethod
    def should_import(
        cls, entity, instance_ids: set, subclass_ids: set
    ) -> dict[str, Any] | None:
        """Determine if this language entity should be imported.

        Args:
            entity: WikidataEntityProcessor instance
            instance_ids: Set of P31 (instance of) QIDs
            subclass_ids: Set of P279 (subclass of) QIDs

        Returns:
            Dict with additional fields to add, or None if should not import
        """
        # Extract ISO 639-1 code (P218)
        iso_639_1 = None
        iso_639_1_claims = entity.get_truthy_claims("P218")
        for claim in iso_639_1_claims:
            try:
                iso_639_1 = claim["mainsnak"]["datavalue"]["value"]
                break
            except (KeyError, TypeError):
                continue

        # Extract ISO 639-2 code (P219)
        iso_639_2 = None
        iso_639_2_claims = entity.get_truthy_claims("P219")
        for claim in iso_639_2_claims:
            try:
                iso_639_2 = claim["mainsnak"]["datavalue"]["value"]
                break
            except (KeyError, TypeError):
                continue

        # Extract ISO 639-3 code (P220)
        iso_639_3 = None
        iso_639_3_claims = entity.get_truthy_claims("P220")
        for claim in iso_639_3_claims:
            try:
                iso_639_3 = claim["mainsnak"]["datavalue"]["value"]
                break
            except (KeyError, TypeError):
                continue

        # Extract Wikimedia language code (P424)
        wikimedia_code = None
        wikimedia_claims = entity.get_truthy_claims("P424")
        for claim in wikimedia_claims:
            try:
                wikimedia_code = claim["mainsnak"]["datavalue"]["value"]
                break
            except (KeyError, TypeError):
                continue

        # Import all languages (ISO codes optional)
        return {
            "iso_639_1": iso_639_1,
            "iso_639_2": iso_639_2,
            "iso_639_3": iso_639_3,
            "wikimedia_code": wikimedia_code,
        }


class WikipediaProject(
    Base,
    TimestampMixin,
    UpsertMixin,
    WikidataEntityMixin,
):
    """Wikipedia project entity for storing Wikipedia language editions."""

    __tablename__ = "wikipedia_projects"

    # UpsertMixin configuration
    _upsert_update_columns: ClassVar[list[str]] = ["official_website"]

    official_website = Column(String, nullable=True)  # P856 official website URL

    # Relationships
    wikipedia_links = relationship("WikipediaLink", back_populates="wikipedia_project")

    @classmethod
    def should_import(
        cls, entity, instance_ids: set, subclass_ids: set
    ) -> dict[str, Any] | None:
        """Determine if this Wikipedia project entity should be imported.

        Filtering criteria:
        - Must have P856 (official website)
        - P856 must contain 'wikipedia.org'
        - Must not be umbrella entity (P31 = Q210588)
        - When multiple P856 values exist, use preferred rank

        Args:
            entity: WikidataEntityProcessor instance
            instance_ids: Set of P31 (instance of) QIDs
            subclass_ids: Set of P279 (subclass of) QIDs

        Returns:
            Dict with additional fields to add, or None if should not import
        """
        # Filter out umbrella entities (Q210588)
        if "Q210588" in instance_ids:
            return None

        # Extract P856 (official website) using truthy filtering
        # This automatically handles preferred rank selection when multiple P856 exist
        official_website = None
        p856_claims = entity.get_truthy_claims("P856")

        # Get the first P856 value (truthy filtering already selected preferred if exists)
        if p856_claims:
            try:
                official_website = p856_claims[0]["mainsnak"]["datavalue"]["value"]
            except (KeyError, TypeError):
                pass

        # Only import Wikipedia projects that have a wikipedia.org URL
        if official_website and "wikipedia.org" in official_website:
            return {"official_website": official_website}

        return None


class Location(
    Base,
    TimestampMixin,
    UpsertMixin,
    WikidataEntityMixin,
):
    """Location entity for geographic locations."""

    __tablename__ = "locations"

    _search_indexed = True

    # Hierarchy configuration for import filtering
    _hierarchy: ClassVar[dict[HierarchyRule, list[str]]] = {
        HierarchyRule.WEAK_INCLUDE: [
            "Q486972",  # human settlement
            "Q56061",  # administrative territorial entity
        ]
    }

    @classmethod
    def should_import(
        cls, entity, instance_ids: set, subclass_ids: set
    ) -> dict[str, Any] | None:
        """Determine if this location entity should be imported.

        Args:
            entity: WikidataEntityProcessor instance
            instance_ids: Set of P31 (instance of) QIDs
            subclass_ids: Set of P279 (subclass of) QIDs

        Returns:
            Empty dict (no additional fields), or None if should not import
        """
        # Locations have no special filtering - import all that match hierarchy
        return {}


class Position(
    Base,
    TimestampMixin,
    UpsertMixin,
    WikidataEntityMixin,
):
    """Position entity for political positions."""

    __tablename__ = "positions"

    _search_indexed = True

    # Collect offices that could confer political exposure. Whether a holder
    # qualifies as a PEP in a given jurisdiction is a downstream decision.
    _hierarchy: ClassVar[dict[HierarchyRule, list[str]]] = {
        HierarchyRule.STRONG_EXCLUDE: [
            "Q193622",  # order
            "Q60754876",  # grade of an order
            "Q618779",  # award
            "Q4240305",  # cross
            "Q120560",  # minor basilica
            "Q2977",  # cathedral
        ],
        HierarchyRule.STRONG_INCLUDE: [
            "Q29645880",  # ambassador of a country
            "Q29645886",  # ambassador to a country
            "Q248577",  # President of the Republic
            "Q683337",  # Co-Prince of Andorra (including the episcopal office)
            "Q30185",  # mayor
            "Q21814449",  # district executive committee chairman
            "Q98556185",  # regional executive committee chairman
            "Q64821998",  # president of a comarcal council
            "Q486839",  # member of parliament
            "Q1758037",  # speaker
            "Q112584475",  # Swedish parliamentary committee chair
            "Q136544428",  # US House committee chair
            "Q708492",  # council member
            "Q1553195",  # party leader
            "Q2746259",  # party chair
            "Q16474031",  # court president, including chief justice
            # Generic chief of staff also covers private organizations.
            "Q5089507",  # chef de cabinet
            "Q786242",  # White House Chief of Staff
            "Q2962008",  # Canadian Prime Minister's Chief of Staff
            "Q16733409",  # Ghanaian President's Chief of Staff
            "Q5097037",  # Philippine Presidential Chief of Staff
            "Q124735518",  # French Prime Minister's Chief of Staff
            "Q124735445",  # French Minister of Agriculture's Chief of Staff
            # Some commands are modelled as ranks rather than offices.
            "Q707492",  # military chief of staff
            "Q20462450",  # Malaysian Chief of Defence Forces
            "Q89856397",  # Argentine Chief of the Army General Staff
            "Q5097033",  # Pakistani Chief of Naval Staff
            "Q896878",  # Inspector General of the Bundeswehr
            "Q2691311",  # Inspector-General of the Dutch Armed Forces
            "Q3984931",  # Third Sea Lord
            "Q1373217",  # US Vice Chief of Naval Operations
            "Q17481007",  # US Chief of Naval Research
            "Q5097032",  # US Chief of Naval Personnel
            "Q97958740",  # Commanding General of US Army Reserve Command
            "Q337785",  # Sergeant Major of the US Army
            "Q448477",  # Sergeant Major of the US Marine Corps
            "Q23641159",  # Command Chief Petty Officer of the Royal Canadian Navy
            "Q56360403",  # Commander-in-Chief of the Iranian Revolutionary Guard
            "Q73864327",  # Saudi Commander of the Joint Forces
            "Q20792297",  # chair of the CCP Central Military Commission
            "Q20792347",  # chair of the PRC Central Military Commission
            # Police commissioner also denotes ordinary ranks in some countries.
            "Q58333",  # elected Police and Crime Commissioner
            "Q2855502",  # chief of police
            "Q3242291",  # Chief Constable
            "Q122766464",  # Australian Federal Police Commissioner
            "Q20751425",  # Chief Commissioner of Victoria Police
            "Q141344330",  # Queensland Police Commissioner
            "Q10636152",  # Finnish National Police Commissioner
            "Q20711500",  # Garda Commissioner
            "Q114772726",  # Bermuda Commissioner of Police
            "Q12406751",  # Israeli Police Commissioner
            "Q5280523",  # Indian Director General of Police
            "Q5152841",  # Hong Kong Commissioner of Police
            "Q5152825",  # Commissioner of New Zealand Police
            "Q5152826",  # Singapore Commissioner of Police
            "Q139394316",  # Macao Commissioner-General of the Unitary Police Service
            "Q139394354",  # Macao Commissioner of the Public Security Police Force
        ],
        HierarchyRule.WEAK_EXCLUDE: [
            "Q114962596",  # historical position (former MPs etc. still qualify)
            "Q12737077",  # occupation
            "Q56019",  # military rank
            "Q19476593",  # police rank
            "Q26696044",  # candidate status
            "Q11574537",  # student government president
            "Q1744598",  # class president
            "Q50995749",  # sportsperson, including sports officials
            "Q1420140",  # software maintainer
            "Q137944590",  # wiki editor
            "Q212948",  # partisan
            "Q18759100",  # baronetcy
            "Q10444029",  # shrine rank
            "Q3315492",  # clergyman
            "Q63187345",  # religious occupation
            "Q4504549",  # religious role
            "Q29982545",  # function in the Evangelical Church of Czech Brethren
        ],
        HierarchyRule.WEAK_INCLUDE: ["Q4164871"],  # position
    }

    @classmethod
    def should_import(
        cls, entity, instance_ids: set, subclass_ids: set
    ) -> dict[str, Any] | None:
        """Determine if this position entity should be imported.

        Args:
            entity: WikidataEntityProcessor instance
            instance_ids: Set of P31 (instance of) QIDs
            subclass_ids: Set of P279 (subclass of) QIDs

        Returns:
            Empty dict (no additional fields), or None if should not import
        """
        # Positions have no special filtering - import all that match hierarchy
        return {}

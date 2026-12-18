"""The editor's native output schema, using only IDs visible during this run."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt


class EditorAction(BaseModel, extra="forbid"):
    type: str
    evidence: list[StrictInt] = Field(
        min_length=1,
        description="Passage IDs supporting this action, including any needed context.",
    )


class TargetedAction(EditorAction):
    statement: str = Field(description="Local ID of the existing statement, e.g. S1.")


class AddBirthDate(EditorAction):
    """Add a documented date of birth not already represented by a statement."""

    type: Literal["add_birth_date"]
    date: str = Field(
        description="Birth date at the precision supported by the evidence."
    )


class AddDeathDate(EditorAction):
    """Add a documented date of death not already represented by a statement."""

    type: Literal["add_death_date"]
    date: str = Field(
        description="Death date at the precision supported by the evidence."
    )


class AddBirthplace(EditorAction):
    """Add a documented place of birth."""

    type: Literal["add_birthplace"]
    location: str = Field(
        description="Location QID from a birthplace statement or search_locations."
    )


class AddCitizenship(EditorAction):
    """Add a citizenship. Do not infer it from residence, office or birthplace."""

    type: Literal["add_citizenship"]
    country: str = Field(
        description="Country QID from a citizenship statement or search_countries."
    )


class AddPosition(EditorAction):
    """Add a distinct term of office. Prefer the specific office in its jurisdiction.

    Do not duplicate an existing office under a generic title or merge consecutive terms.
    """

    type: Literal["add_position"]
    position: str = Field(
        description="Position QID from a position statement or search_positions."
    )
    start_date: str | None = Field(
        description="When the politician assumed office, or null if unknown."
    )
    end_date: str | None = Field(
        description="When the politician left office, or null if unknown."
    )


class SetBirthDate(TargetedAction):
    """Refine an unknown or less precise birth date without contradicting it."""

    type: Literal["set_birth_date"]
    date: str = Field(description="More precise date of birth.")


class SetDeathDate(TargetedAction):
    """Refine an unknown or less precise death date without contradicting it."""

    type: Literal["set_death_date"]
    date: str = Field(description="More precise date of death.")


class SetPositionStart(TargetedAction):
    """Add or refine the start of this specific term of office."""

    type: Literal["set_position_start"]
    date: str = Field(
        description="When the politician assumed office, not election or nomination."
    )


class SetPositionEnd(TargetedAction):
    """Add or refine the end of this specific term of office.

    Do not assume the term ended just because a source stopped mentioning it.
    """

    type: Literal["set_position_end"]
    date: str = Field(description="When the politician left office.")


class AddReference(TargetedAction):
    """Cite a new non-Wikipedia source supporting this statement without changing it."""

    type: Literal["add_reference"]


type Edit = Annotated[
    AddBirthDate
    | AddDeathDate
    | AddBirthplace
    | AddCitizenship
    | AddPosition
    | SetBirthDate
    | SetDeathDate
    | SetPositionStart
    | SetPositionEnd
    | AddReference,
    Field(discriminator="type"),
]


class EditorOutput(BaseModel, extra="forbid"):
    """Wikidata changes supported by the supplied passages."""

    actions: list[Edit] = Field(
        description="All supported changes, or an empty list if none are warranted."
    )

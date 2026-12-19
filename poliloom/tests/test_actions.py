"""Identity of passage-backed actions."""

from uuid import uuid4

from poliloom.models import Action
from poliloom.proposals import action_group_key, action_key
from poliloom.wikidata.date import WikidataDate


def time_value(date):
    return {
        "type": "value",
        "content": WikidataDate.from_date_string(date).to_rest_time_content(),
    }


def date_fact(date, prop="P569"):
    return {"property": {"id": prop}, "value": time_value(date), "qualifiers": []}


def test_exact_action_identity_includes_passage_set_but_not_review_decision():
    first, second, third = uuid4(), uuid4(), uuid4()
    subject_id = "Q123"
    rejected = Action(subject_id=subject_id, after=date_fact("1962"), is_accepted=False)
    pending = Action(subject_id=subject_id, after=date_fact("1962"))
    precise = Action(subject_id=subject_id, after=date_fact("1962-04-15"))

    other = Action(subject_id="Q456", after=date_fact("1962"))
    key = action_key(rejected, [first, second])
    assert key != action_key(other, [first, second])
    assert key == action_key(pending, [second, first, first])
    assert key != action_key(pending, [first, second, third])
    assert key != action_key(precise, [first, second])
    assert action_group_key(rejected) == action_group_key(pending)

"""The compiler's artifact writing: the file changes only when its content does."""

import json
from pathlib import Path

import pytest

from content_model import CurriculumMeta
from scripts.compile_curriculum import (
    ContentError,
    planned_phases_in_order,
    write_artifact,
)

PHASES = [{"slug": "phase1", "name": "Foundations"}]


def test_first_build_writes_the_file(tmp_path: Path):
    output = tmp_path / "curriculum.json"
    assert write_artifact(output, 1, PHASES) is True
    assert json.loads(output.read_text(encoding="utf-8")) == {
        "version": 1,
        "phases": PHASES,
        "planned_phases": [],
    }


def test_rebuilding_unchanged_content_leaves_the_file_alone(tmp_path: Path):
    output = tmp_path / "curriculum.json"
    write_artifact(output, 1, PHASES)
    before = output.stat().st_mtime_ns

    assert write_artifact(output, 1, PHASES) is False
    assert output.stat().st_mtime_ns == before  # not even rewritten with the same bytes


def test_changed_content_rewrites_the_file(tmp_path: Path):
    output = tmp_path / "curriculum.json"
    write_artifact(output, 1, PHASES)

    changed = [{"slug": "phase1", "name": "Foundations, revised"}]
    assert write_artifact(output, 1, changed) is True
    assert json.loads(output.read_text(encoding="utf-8"))["phases"] == changed


def test_a_version_bump_alone_counts_as_a_change(tmp_path: Path):
    output = tmp_path / "curriculum.json"
    write_artifact(output, 1, PHASES)

    assert write_artifact(output, 2, PHASES) is True
    assert json.loads(output.read_text(encoding="utf-8"))["version"] == 2


def test_an_unreadable_existing_file_is_simply_rewritten(tmp_path: Path):
    output = tmp_path / "curriculum.json"
    output.write_text("not json", encoding="utf-8")

    assert write_artifact(output, 1, PHASES) is True
    assert json.loads(output.read_text(encoding="utf-8"))["version"] == 1


WRITTEN = [{"order": 1, "slug": "phase1"}]


def test_planned_phases_come_out_in_order():
    planned = [{"order": 3, "name": "Three"}, {"order": 2, "name": "Two"}]
    result = planned_phases_in_order(WRITTEN, planned)
    assert [p["order"] for p in result] == [2, 3]


def test_a_phase_both_written_and_planned_is_refused():
    with pytest.raises(ContentError, match=r"Phase\(s\) \[1\]"):
        planned_phases_in_order(WRITTEN, [{"order": 1, "name": "Also one"}])


def test_planned_phases_are_written_into_the_artifact(tmp_path: Path):
    output = tmp_path / "curriculum.json"
    write_artifact(output, 2, PHASES, [{"order": 2, "name": "Two"}])
    assert json.loads(output.read_text(encoding="utf-8"))["planned_phases"] == [
        {"order": 2, "name": "Two"}
    ]


def test_the_meta_file_refuses_a_repeated_order():
    with pytest.raises(ValueError, match="same order twice"):
        CurriculumMeta.model_validate(
            {
                "curriculum_version": 1,
                "planned_phases": [
                    {"order": 2, "name": "Two"},
                    {"order": 2, "name": "Also two"},
                ],
            }
        )


def test_the_meta_file_refuses_unknown_fields():
    # Only a place and a name: no descriptions or topics creep in here.
    with pytest.raises(ValueError):
        CurriculumMeta.model_validate(
            {
                "curriculum_version": 1,
                "planned_phases": [{"order": 2, "name": "Two", "topics": []}],
            }
        )


def _phase_fields(**overrides) -> dict:
    fields = {
        "uuid": "605911ce-e296-43a3-ae04-0e97a75dbd19",
        "slug": "phase1",
        "name": "A Phase",
        "short_description": "One line.",
        "description": "A paragraph.",
        "outcomes": ["Do one thing"],
        "order": 1,
        "topics": ["a-topic"],
    }
    fields.update(overrides)
    return fields


def test_a_phase_with_outcomes_is_accepted():
    from content_model import Phase

    assert Phase.model_validate(_phase_fields()).outcomes == ["Do one thing"]


@pytest.mark.parametrize(
    "outcomes",
    [None, [], [""]],
    ids=["missing", "empty list", "blank line"],
)
def test_a_phase_needs_at_least_one_outcome(outcomes):
    from pydantic import ValidationError

    from content_model import Phase

    fields = _phase_fields()
    if outcomes is None:
        del fields["outcomes"]
    else:
        fields["outcomes"] = outcomes
    with pytest.raises(ValidationError):
        Phase.model_validate(fields)

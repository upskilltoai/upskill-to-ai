"""The compiler's artifact writing: the file changes only when its content does."""

import json
from pathlib import Path

from scripts.compile_curriculum import write_artifact

PHASES = [{"slug": "phase1", "name": "Foundations"}]


def test_first_build_writes_the_file(tmp_path: Path):
    output = tmp_path / "curriculum.json"
    assert write_artifact(output, 1, PHASES) is True
    assert json.loads(output.read_text(encoding="utf-8")) == {
        "version": 1,
        "phases": PHASES,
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

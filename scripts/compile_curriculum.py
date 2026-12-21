"""Validate authored YAML and compile it into a single versioned artifact.

The application never reads YAML. It reads `content/curriculum.json`, produced
here, so that a malformed edit fails at build time rather than in front of a
learner.

    uv run python scripts/compile_curriculum.py

Validation against a single document (required fields, patterns, formats,
uniqueness within a list, the `variants`/`variant_dimension` pairing) is the
Pydantic models in `content_model.py` — the source of truth for the content
shape, which `content/schemas/*.json` are generated from (see
`scripts/generate_schemas.py`) purely so editors can autocomplete/validate
while authoring. This script re-validates through the models directly rather
than the generated schema files, since a couple of the models' own rules
(list-uniqueness, the variants pairing) don't translate into JSON Schema
keywords a generated file could carry — going through the models is what
actually enforces them.

Structural checks beyond that, spanning more than one document:

* every topic slug listed by a phase has a matching file, and vice versa
* the last topic of every phase is marked `is_capstone`
* a step does not mix shared `resources` with `variants`
* every uuid in the curriculum is unique
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
OUTPUT = CONTENT / "curriculum.json"

# content_model.py lives at the repo root, not inside scripts/ — running this
# file directly (`python scripts/compile_curriculum.py`) only puts scripts/
# itself on the import path, not ROOT, so the plain import would fail.
sys.path.insert(0, str(ROOT))

from content_model import CurriculumMeta, Phase, Topic  # noqa: E402


class ContentError(Exception):
    """A problem an author needs to fix."""


def load_yaml(path: Path):
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def validate(model_cls: type[BaseModel], data, path: Path) -> dict:
    """Validate `data` against `model_cls`, returning it as a plain dict.

    Converting back to a dict (rather than handing back the model instance)
    is deliberate: every function below this one already works in terms of
    dicts (`topic["slug"]`, `collect_uuids` walking dicts/lists, the final
    `json.dumps`), and keeping that unchanged means the only thing this
    function actually swaps out is *how* validation happens, not the shape
    of everything built on top of it.
    """
    try:
        instance = model_cls.model_validate(data)
    except ValidationError as error:
        lines = [f"{path.relative_to(ROOT)} failed validation:"]
        for err in error.errors():
            location = " → ".join(str(part) for part in err["loc"]) or "(root)"
            lines.append(f"  at {location}: {err['msg']}")
        raise ContentError("\n".join(lines)) from error
    # exclude_none, not the default (include everything): fields left unset
    # in the YAML (duration_minutes, resources, variants, ...) should stay
    # absent from curriculum.json, matching how the artifact already looked
    # before this artifact-shape wasn't touched by this change on purpose.
    return instance.model_dump(mode="json", exclude_none=True)


def check_steps(topic: dict, path: Path) -> None:
    for step in topic["steps"]:
        has_resources = bool(step.get("resources"))
        has_variants = bool(step.get("variants"))
        if has_resources and has_variants:
            raise ContentError(
                f"{path.relative_to(ROOT)}: step {step['order']} "
                f"({step['title']!r}) declares both `resources` and `variants`. "
                "Use `resources` for links everyone sees, `variants` for a "
                "learner choice — not both."
            )


def collect_uuids(node, seen: dict[str, str], where: str) -> None:
    if isinstance(node, dict):
        if "uuid" in node:
            label = node.get("title") or node.get("name") or node.get("text", "")
            key = node["uuid"]
            if key in seen:
                raise ContentError(
                    f"Duplicate uuid {key}\n  first:  {seen[key]}\n  second: {where} — {label}"
                )
            seen[key] = f"{where} — {label}"
        for value in node.values():
            collect_uuids(value, seen, where)
    elif isinstance(node, list):
        for item in node:
            collect_uuids(item, seen, where)


def build_phase(phase_dir: Path) -> dict:
    phase_path = phase_dir / "_phase.yaml"
    if not phase_path.exists():
        raise ContentError(f"{phase_dir.relative_to(ROOT)} has no _phase.yaml")

    phase = load_yaml(phase_path)
    phase = validate(Phase, phase, phase_path)

    listed = list(phase["topics"])
    on_disk = {p.stem for p in phase_dir.glob("*.yaml") if p.name != "_phase.yaml"}

    missing = [slug for slug in listed if slug not in on_disk]
    if missing:
        raise ContentError(
            f"{phase_path.relative_to(ROOT)} lists topics with no file: {', '.join(missing)}"
        )

    orphans = sorted(on_disk - set(listed))
    if orphans:
        raise ContentError(
            f"{phase_dir.relative_to(ROOT)} contains topic files not listed in "
            f"_phase.yaml: {', '.join(orphans)}. Order lives in the phase file, "
            "so an unlisted topic would never be shown."
        )

    topics = []
    for slug in listed:
        path = phase_dir / f"{slug}.yaml"
        topic = load_yaml(path)
        topic = validate(Topic, topic, path)
        if topic["slug"] != slug:
            raise ContentError(
                f"{path.relative_to(ROOT)}: slug is {topic['slug']!r} but the "
                f"filename says {slug!r}"
            )
        check_steps(topic, path)
        topics.append(topic)

    if not topics[-1].get("is_capstone"):
        raise ContentError(
            f"{phase_path.relative_to(ROOT)}: the last topic ({topics[-1]['slug']}) "
            "must set `is_capstone: true` — every phase ends in a capstone."
        )
    for topic in topics[:-1]:
        if topic.get("is_capstone"):
            raise ContentError(
                f"{phase_dir.relative_to(ROOT)}/{topic['slug']}.yaml is marked "
                "`is_capstone` but is not the final topic of the phase."
            )

    phase["topics"] = topics
    phase["estimated_minutes"] = sum(t["estimated_minutes"] for t in topics)
    return phase


def planned_phases_in_order(phases: list[dict], planned: list[dict]) -> list[dict]:
    """The planned phases, sorted, refusing any that's also written.

    A phase is either written (content/phases/) or planned (the meta file),
    never both: when its content lands it must leave the planned list, or the
    site would show it twice.
    """
    written = {p["order"] for p in phases}
    both = sorted(p["order"] for p in planned if p["order"] in written)
    if both:
        raise ContentError(
            f"Phase(s) {both} have content in content/phases/ and are still in "
            "`planned_phases` in curriculum.meta.yaml. Remove them from that list."
        )
    return sorted(planned, key=lambda p: p["order"])


def write_artifact(
    output: Path,
    version: int,
    phases: list[dict],
    planned_phases: list[dict] | None = None,
) -> bool:
    """Write the artifact, unless it would be identical to the file on disk.

    The artifact holds only what the content determines (no build timestamp),
    so unchanged YAML renders byte-identical text. Writing only on a real
    difference keeps `make check` from touching the file, and keeps its diff
    meaningful: when `curriculum.json` changes, learners will see the change.
    Returns whether the file was written.
    """
    rendered = (
        json.dumps(
            {
                "version": version,
                "phases": phases,
                "planned_phases": planned_phases or [],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    if output.exists() and output.read_text(encoding="utf-8") == rendered:
        return False
    output.write_text(rendered, encoding="utf-8")
    return True


def main() -> int:
    try:
        meta_path = CONTENT / "curriculum.meta.yaml"
        meta = validate(CurriculumMeta, load_yaml(meta_path), meta_path)
        version = meta["curriculum_version"]

        phase_dirs = sorted((CONTENT / "phases").glob("phase*"))
        if not phase_dirs:
            raise ContentError("No phases found under content/phases")

        phases = [build_phase(d) for d in phase_dirs]
        phases.sort(key=lambda p: p["order"])

        seen: dict[str, str] = {}
        for phase in phases:
            collect_uuids(phase, seen, phase["slug"])

        planned = planned_phases_in_order(phases, meta["planned_phases"])

        written = write_artifact(OUTPUT, version, phases, planned)

    except ContentError as error:
        print(f"\n✗ {error}\n", file=sys.stderr)
        return 1

    steps = sum(len(t["steps"]) for p in phases for t in p["topics"])
    objectives = sum(len(t["objectives"]) for p in phases for t in p["topics"])
    topics = sum(len(p["topics"]) for p in phases)
    hours = sum(p["estimated_minutes"] for p in phases) / 60

    status = "" if written else " (unchanged)"
    print(f"✓ {OUTPUT.relative_to(ROOT)} v{version}{status}")
    print(
        f"  {len(phases)} phase(s), {topics} topic(s), {objectives} objective(s), {steps} step(s)"
    )
    print(f"  {len(seen)} unique uuid(s), ~{hours:.0f}h of core content")
    print(f"  {len(planned)} planned phase(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

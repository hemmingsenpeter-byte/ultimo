"""Export public canonical framework data as an unpublished CASE 1.1 package.

This file exporter does not publish or operate a CASE service. Only explicitly
selected public fields are projected; learner data is never an input.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit, urlunsplit
import uuid

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_URL = "https://github.com/hemmingsenpeter-byte/ultimo"
ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, REPOSITORY_URL)
MAX_SOURCE_BYTES = 8 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value, label):
    require(isinstance(value, str) and bool(value.strip()), "Missing or invalid " + label)
    return value


def normalise_publisher_base(value):
    """Normalise an explicit proposed URI base without contacting its host."""
    text(value, "publisher base")
    require(not any(c.isspace() or ord(c) < 32 for c in value) and "\\" not in value,
            "Publisher base cannot contain whitespace or backslashes")
    try:
        parsed = urlsplit(value)
        require(parsed.scheme.lower() in ("http", "https") and bool(parsed.hostname),
                "Publisher base must be an absolute HTTP(S) URL")
        require(parsed.username is None and parsed.password is None and not parsed.query and not parsed.fragment,
                "Publisher base cannot contain credentials, query or fragment")
        _ = parsed.port
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid publisher base: " + str(exc)) from exc
    require(not any(part in (".", "..") for part in parsed.path.split("/")),
            "Publisher base cannot contain dot path segments")
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", ""))


def timestamp(value):
    text(value, "last-changed timestamp")
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", value),
            "Last-changed must be an explicit RFC 3339 timestamp with timezone")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Invalid last-changed timestamp") from exc
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def checked_path(root, relative):
    """Check every path component before reading any selected public source."""
    relative = Path(relative)
    require(not relative.is_absolute() and ".." not in relative.parts,
            "Source path must stay inside canonical root")
    candidate = root / relative
    for part in [*reversed(candidate.parents), candidate]:
        require(not part.is_symlink(), "Symlink source path is not allowed: " + str(part))
    require(candidate.is_file(), "Missing canonical source: " + str(relative))
    require(candidate.stat().st_size <= MAX_SOURCE_BYTES, "Canonical source is too large: " + str(relative))
    return candidate


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key: " + key)
        result[key] = value
    return result


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Cannot read canonical JSON: " + str(path)) from exc


def index(rows, label, pattern):
    require(isinstance(rows, list), label + " must be an array")
    result = {}
    for row in rows:
        require(isinstance(row, dict), "Invalid " + label + " record")
        key = text(row.get("id"), label + " ID")
        require(re.fullmatch(pattern, key), "Invalid " + label + " ID: " + key)
        require(key not in result, "Duplicate " + label + " ID: " + key)
        text(row.get("title"), label + " title")
        result[key] = row
    return result


def string_list(value, label):
    require(isinstance(value, list) and all(isinstance(x, str) and x for x in value), "Invalid " + label)
    require(len(set(value)) == len(value), "Duplicate " + label)
    return value


def load_public_sources(root):
    root = Path(os.path.abspath(root))
    paths = {name: checked_path(root, "framework/" + name + ".json")
             for name in ("faculties", "catalogue", "competencies", "levels")}
    license_path = checked_path(root, "LICENSE")
    faculties = index(read_json(paths["faculties"]), "faculty", r"[A-Z]{3}")
    courses = index(read_json(paths["catalogue"]), "course", r"[A-Z]{3}-\d{3}")
    competencies = index(read_json(paths["competencies"]), "competency", r"(?:[A-Z]{3}-\d{3}\.L\d{2}|INT\.learning)")
    # A catalogue-provided path is checked, never followed as an arbitrary path.
    syllabuses = {}
    for cid, course in courses.items():
        expected = "curriculum/" + cid + "/syllabus.json"
        require(course.get("syllabus") == expected, "Noncanonical syllabus path: " + cid)
        syllabuses[cid] = checked_path(root, expected)
    # Complete preflight of selected paths precedes loading syllabus data.
    syllabuses = {cid: read_json(path) for cid, path in syllabuses.items()}
    levels = read_json(paths["levels"])
    require(isinstance(levels, list) and len(levels) == 7, "Seven framework levels are required")
    require(all(isinstance(level, dict) and type(level.get("level")) is int for level in levels), "Invalid framework levels")
    require(sorted(level["level"] for level in levels) == list(range(7)), "Framework levels must cover 0 through 6")
    level_titles = {level["level"]: text(level.get("title"), "level title") for level in levels}
    lesson_by_comp = {}
    for fid, faculty in faculties.items():
        text(faculty.get("mission"), "faculty mission: " + fid)
        text(faculty.get("status"), "faculty status: " + fid)
    for cid, course in courses.items():
        require(course.get("faculty") in faculties, "Unknown course faculty: " + cid)
        text(course.get("status"), "course status: " + cid)
        syllabus = syllabuses[cid]
        require(isinstance(syllabus, dict) and syllabus.get("id") == cid and syllabus.get("faculty") == course["faculty"],
                "Syllabus identity mismatch: " + cid)
        require(set(string_list(syllabus.get("prerequisites"), "course prerequisites: " + cid)) <= courses.keys(),
                "Unknown course prerequisite: " + cid)
        lessons = syllabus.get("lessons")
        require(isinstance(lessons, list) and bool(lessons), "Missing syllabus lessons: " + cid)
        lesson_ids = set()
        for lesson in lessons:
            require(isinstance(lesson, dict), "Invalid lesson: " + cid)
            lid = text(lesson.get("id"), "lesson ID")
            require(re.fullmatch(r"L\d{2}", lid) and lid not in lesson_ids, "Invalid/duplicate lesson ID: " + cid)
            lesson_ids.add(lid)
            comp_id = cid + "." + lid
            require(lesson.get("competency") == comp_id and comp_id in competencies and comp_id not in lesson_by_comp,
                    "Invalid competency mapping: " + comp_id)
            comp = competencies[comp_id]
            require(comp.get("course") == cid and comp.get("lesson") == lid and comp.get("faculty") == course["faculty"],
                    "Competency identity mismatch: " + comp_id)
            for key in ("outcome", "evidence_criterion", "content_status"):
                text(lesson.get(key), key + ": " + comp_id)
            require(type(lesson.get("sequence")) is int and lesson["sequence"] > 0, "Invalid lesson sequence: " + comp_id)
            lesson_by_comp[comp_id] = lesson
        require(len({lesson["sequence"] for lesson in lessons}) == len(lessons), "Duplicate lesson sequence: " + cid)
        for lesson in lessons:
            prereqs = string_list(lesson.get("prerequisite_lessons"), "lesson prerequisites: " + cid)
            require(set(prereqs) <= lesson_ids and lesson["id"] not in prereqs, "Unknown/self lesson prerequisite: " + cid)
    require(set(competencies) == set(lesson_by_comp) | {"INT.learning"}, "Unmapped competency records")
    require(competencies["INT.learning"].get("faculty") in faculties, "Unknown legacy competency faculty")
    for key, comp in competencies.items():
        require(isinstance(comp.get("levels"), list) and len(comp["levels"]) == 7
                and all(isinstance(value, str) and value.strip() for value in comp["levels"]),
                "Seven nonempty competency levels required: " + key)
    license_text = license_path.read_text(encoding="utf-8")
    require(license_text.startswith("MIT License\n") and "Copyright (c) 2026 Peter Hemmingsen" in license_text,
            "Expected preserved repository MIT licence")
    return faculties, courses, competencies, syllabuses, lesson_by_comp, level_titles, license_text


def build_package(root=ROOT, *, publisher_base, last_changed, source_revision=None):
    """Return a deterministic source snapshot; explicit base URIs are unverified."""
    base = normalise_publisher_base(publisher_base)
    changed = timestamp(last_changed)
    if source_revision is not None:
        require(isinstance(source_revision, str) and re.fullmatch(r"[0-9a-fA-F]{7,64}", source_revision),
                "Source revision must be a hexadecimal Git revision")
        source_revision = source_revision.lower()
    faculties, courses, comps, syllabuses, lessons, level_titles, license_text = load_public_sources(root)

    def entity(kind, source_id, collection):
        identifier = str(uuid.uuid5(ID_NAMESPACE, kind + ":" + source_id))
        return {"identifier": identifier, "uri": base + "/" + collection + "/" + identifier,
                "lastChangeDateTime": changed}

    def link(row):
        return {"identifier": row["identifier"], "uri": row["uri"],
                "title": row.get("abbreviatedStatement", row.get("title", row.get("fullStatement", "")))}

    document = {**entity("document", "ultimo", "CFDocuments"), "creator": "Peter Hemmingsen",
                "title": "Ultimo public competency framework", "caseVersion": "1.1", "language": "en-NZ",
                "adoptionStatus": "Draft", "officialSourceURL": REPOSITORY_URL,
                "description": "Public draft faculties, courses, competencies and qualitative rubrics. Framework coverage is not academic approval.",
                "notes": "Unpublished file export. Entity URIs are proposed identifiers; resolution has not been checked. No CASE service, certification, learner records or competency awards.",
                "extensions": {"ultimo": {"export_status": "offline_unpublished", "uri_resolution": "unchecked",
                    "source_repository": REPOSITORY_URL, "publisher_base": base,
                    "source_timestamp_semantics": "explicit_snapshot_timestamp"}}}
    if source_revision:
        document["extensions"]["ultimo"]["source_revision"] = source_revision
        document["version"] = source_revision
    license_row = {**entity("license", "MIT", "CFLicenses"), "title": "MIT License", "licenseText": license_text}
    document["licenseURI"] = link(license_row)
    item_types = []
    for code, title, description in (("1", "Faculty", "A public curriculum faculty and its mission."),
                                     ("2", "Course", "A canonical course framework; content may be blueprint-only."),
                                     ("3", "Competency", "A canonical learning outcome with a seven-level qualitative rubric.")):
        item_types.append({**entity("item-type", title, "CFItemTypes"), "title": title,
                           "description": description, "hierarchyCode": code, "typeCode": title.lower()})
    types = {row["title"]: row for row in item_types}
    items = {}

    def add_item(source_id, title, statement, kind, source_path, content_status, **metadata):
        item_type = kind.title()
        row = {**entity("item", source_id, "CFItems"), "humanCodingScheme": source_id,
               "abbreviatedStatement": title, "fullStatement": statement, "CFItemType": item_type,
               "CFItemTypeURI": link(types[item_type]), "language": "en-NZ", "licenseURI": link(license_row),
               "extensions": {"ultimo": {"kind": kind, "source_id": source_id, "source_path": source_path,
                                           "content_status": content_status, **metadata}}}
        items[source_id] = row

    for fid, faculty in sorted(faculties.items()):
        add_item(fid, faculty["title"], faculty["mission"], "faculty", "framework/faculties.json", faculty["status"])
    for cid, course in sorted(courses.items()):
        add_item(cid, course["title"], course["title"], "course", "framework/catalogue.json", course["status"])
    for comp_id, comp in sorted(comps.items()):
        lesson = lessons.get(comp_id)
        add_item(comp_id, comp["title"], lesson["outcome"] if lesson else comp["title"], "competency",
                 "framework/competencies.json", lesson["content_status"] if lesson else "legacy_framework",
                 **({"legacy_umbrella": True} if lesson is None else {}))
        if lesson is None:
            items[comp_id]["notes"] = "Original legacy umbrella competency; not a separate authored lesson or verified achievement."

    associations = []

    def associate(relation, origin_id, destination_id, sequence=None, note=None):
        origin = items[origin_id]
        destination = document if destination_id == "@document" else items[destination_id]
        row = {**entity("association", relation + ":" + origin_id + ":" + destination_id, "CFAssociations"),
               "associationType": relation, "originNodeURI": link(origin), "destinationNodeURI": link(destination)}
        if sequence is not None:
            row["sequenceNumber"] = sequence
        if note:
            row["notes"] = note
        associations.append(row)

    for position, fid in enumerate(sorted(faculties), 1):
        associate("isChildOf", fid, "@document", position)
    for fid in sorted(faculties):
        for position, cid in enumerate(sorted(cid for cid, c in courses.items() if c["faculty"] == fid), 1):
            associate("isChildOf", cid, fid, position)
    for comp_id, comp in sorted(comps.items()):
        associate("isChildOf", comp_id, comp.get("course", comp["faculty"]), lessons[comp_id]["sequence"] if comp_id in lessons else 0)
    for cid, syllabus in sorted(syllabuses.items()):
        for prerequisite in sorted(syllabus["prerequisites"]):
            associate("precedes", prerequisite, cid, note="Declared recommended course prerequisite; not evidence of learner readiness or verified competence.")
        for lesson in sorted(syllabus["lessons"], key=lambda row: row["id"]):
            for prerequisite in sorted(lesson["prerequisite_lessons"]):
                associate("precedes", cid + "." + prerequisite, lesson["competency"],
                          note="Declared lesson prerequisite from the canonical syllabus; sequence alone does not create this association.")
    rubrics = []
    for comp_id, comp in sorted(comps.items()):
        rubric = {**entity("rubric", comp_id, "CFRubrics"), "title": comp_id + " — " + comp["title"],
                  "description": "Draft qualitative framework descriptions. Independent evidence and appropriate human review remain required; no score or competency is awarded."}
        criterion = {**entity("criterion", comp_id, "CFRubricCriteria"), "CFItemURI": link(items[comp_id]),
                     "description": lessons[comp_id]["evidence_criterion"] if comp_id in lessons else comp["title"],
                     "position": 0, "rubricId": rubric["identifier"]}
        criterion["CFRubricCriterionLevels"] = [
            {**entity("level", comp_id + ":" + str(level), "CFRubricCriterionLevels"), "position": level,
             "quality": level_titles[level], "description": description, "rubricCriterionId": criterion["identifier"]}
            for level, description in enumerate(comp["levels"])]
        rubric["CFRubricCriteria"] = [criterion]
        rubrics.append(rubric)
    package = {"CFDocument": document, "CFItems": [items[key] for key in sorted(items)],
               "CFAssociations": sorted(associations, key=lambda row: (row["associationType"], row["originNodeURI"]["identifier"], row["destinationNodeURI"]["identifier"])),
               "CFDefinitions": {"CFItemTypes": item_types, "CFLicenses": [license_row]}, "CFRubrics": rubrics}
    # The public source projection also has a structural/semantic release check.
    try:
        from tools.validate_case import validate_package
    except ModuleNotFoundError:
        from validate_case import validate_package
    validate_package(package)
    return package


def write_package(package, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(package, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, prefix=".case-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
        os.replace(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publisher-base", required=True, help="Explicit proposed HTTP(S) URI base; no host is contacted")
    parser.add_argument("--last-changed", required=True, help="Explicit source snapshot RFC 3339 timestamp")
    parser.add_argument("--source-revision", help="Optional hexadecimal source Git revision")
    parser.add_argument("--root", type=Path, default=ROOT, help="Canonical source tree")
    parser.add_argument("--output", type=Path, required=True, help="Destination JSON package")
    args = parser.parse_args()
    try:
        package = build_package(args.root, publisher_base=args.publisher_base, last_changed=args.last_changed, source_revision=args.source_revision)
        write_package(package, args.output)
    except (ValueError, OSError) as exc:
        parser.exit(1, "CASE export failed: " + str(exc) + "\n")
    print(f"Unpublished CASE 1.1 file: {len(package['CFItems'])} items, {len(package['CFRubrics'])} rubrics -> {args.output}")


if __name__ == "__main__":
    main()

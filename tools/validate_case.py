"""Validate Ultimo's public CASE file export; this does not certify a CASE service.

The default checks use the Python standard library and inspect the export's public
profile and internal references.  The optional official-schema check uses
``jsonschema`` and an unmodified, SHA-256-pinned 1EdTech schema.  Network access is
only used when the caller explicitly requests ``--fetch-schema``.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen


SCHEMA_URL = "https://purl.imsglobal.org/spec/case/v1p1/schema/json/case_v1p1_cfpackage-jsonschema1.json"
SCHEMA_SHA256 = "7930082b7ed54e76e45ecbc86f8dd467c9e1635e9ce818371599bca25f942fe5"
SCHEMA_FILENAME = "case_v1p1_cfpackage-jsonschema1.json"
SOURCE_REPOSITORY = "https://github.com/hemmingsenpeter-byte/ultimo"
MAX_SCHEMA_BYTES = 2 * 1024 * 1024

_BASE = {"identifier", "uri", "lastChangeDateTime"}
# This is the public producer profile, rather than a second copy of the full
# CASE schema. Other CASE constructs need an explicit mapping before use here.
_FIELDS = {
    "document": _BASE | {"caseVersion", "creator", "title", "officialSourceURL", "description", "language", "version", "adoptionStatus", "licenseURI", "notes", "extensions"},
    "item": _BASE | {"fullStatement", "CFItemType", "humanCodingScheme", "abbreviatedStatement", "notes", "language", "CFItemTypeURI", "licenseURI", "extensions"},
    "association": _BASE | {"associationType", "sequenceNumber", "originNodeURI", "destinationNodeURI", "notes"},
    "type": _BASE | {"title", "description", "hierarchyCode", "typeCode"},
    "license": _BASE | {"title", "licenseText"},
    "rubric": _BASE | {"title", "description", "CFRubricCriteria"},
    "criterion": _BASE | {"description", "CFItemURI", "position", "rubricId", "CFRubricCriterionLevels"},
    "level": _BASE | {"description", "quality", "position", "rubricCriterionId"},
}
_DOC_EXTENSION_FIELDS = {
    "export_status", "uri_resolution", "publisher_base", "source_repository",
    "source_timestamp_semantics", "source_revision",
}
_ITEM_EXTENSION_FIELDS = {
    "kind", "source_id", "source_path", "content_status", "legacy_umbrella",
}
_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)\Z")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _object(value, label):
    _require(type(value) is dict, f"{label} must be an object")
    return value


def _array(value, label):
    _require(type(value) is list, f"{label} must be an array")
    return value


def _text(value, label):
    _require(isinstance(value, str) and bool(value.strip()), f"{label} must be non-empty text")
    return value


def _timestamp(value):
    _require(isinstance(value, str) and _DATETIME.fullmatch(value), "Invalid lastChangeDateTime")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        _require(parsed.utcoffset() is not None, "lastChangeDateTime needs a timezone")
    except ValueError as exc:
        raise ValueError("Invalid lastChangeDateTime") from exc
    return value


def _publisher_base(value):
    _text(value, "publisher_base")
    try:
        parsed = urlsplit(value)
        _require(parsed.scheme in {"https", "http"} and bool(parsed.hostname), "publisher_base must be an absolute HTTP(S) URL")
        _require(parsed.username is None and parsed.password is None, "publisher_base must not contain credentials")
        _require(not parsed.query and not parsed.fragment, "publisher_base must not contain query or fragment")
        _require(parsed.port is None or 1 <= parsed.port <= 65535, "Invalid publisher_base port")
    except ValueError as exc:
        raise ValueError("Invalid publisher_base") from exc
    _require(not any(character.isspace() or ord(character) < 32 for character in value) and "\\" not in value, "Invalid publisher_base whitespace/backslash")
    _require(not any(part in {".", ".."} for part in parsed.path.split("/")), "Invalid publisher_base dot segment")
    _require(not value.endswith("/"), "publisher_base must be normalised without a trailing slash")
    return value


def _ultimo_extension(row, allowed, required, label):
    extension = _object(row.get("extensions"), f"{label}.extensions")
    _require(set(extension) == {"ultimo"}, f"Unexpected {label} extension namespace")
    metadata = _object(extension["ultimo"], f"{label}.extensions.ultimo")
    _require(set(metadata) <= allowed and required <= set(metadata), f"Unexpected or missing {label} extension fields")
    return metadata


def _dag(nodes, edges, label):
    """Kahn's algorithm avoids recursion limits on imported hierarchies."""
    adjacency = {node: [] for node in nodes}
    indegree = {node: 0 for node in nodes}
    for origin, destination in edges:
        adjacency[origin].append(destination)
        indegree[destination] += 1
    ready = [node for node, degree in indegree.items() if degree == 0]
    visited = 0
    while ready:
        node = ready.pop()
        visited += 1
        for destination in adjacency[node]:
            indegree[destination] -= 1
            if indegree[destination] == 0:
                ready.append(destination)
    _require(visited == len(nodes), f"{label} contains a cycle")


def validate_package(package):
    """Check the current Ultimo export profile and return its public counts.

    This is intentionally narrower than CASE: it validates the package produced
    by ``export_case.py``.  It neither checks URL resolution nor establishes
    academic review, privacy of arbitrary source text, or CASE certification.
    """
    package = _object(package, "CFPackage")
    _require(set(package) == {"CFDocument", "CFItems", "CFAssociations", "CFDefinitions", "CFRubrics"}, "Unexpected or missing CFPackage fields")
    document = _object(package["CFDocument"], "CFDocument")
    metadata = _ultimo_extension(document, _DOC_EXTENSION_FIELDS, _DOC_EXTENSION_FIELDS - {"source_revision"}, "document")
    _require(metadata["export_status"] == "offline_unpublished" and metadata["uri_resolution"] == "unchecked", "Export publication and URI-resolution status must remain explicit")
    _require(metadata["source_repository"] == SOURCE_REPOSITORY, "Unexpected source repository")
    _require(metadata["source_timestamp_semantics"] == "explicit_snapshot_timestamp", "Missing snapshot timestamp semantics")
    if "source_revision" in metadata:
        _require(isinstance(metadata["source_revision"], str) and re.fullmatch(r"[0-9a-fA-F]{7,64}", metadata["source_revision"]), "Invalid source_revision")
        _require(document.get("version") == metadata["source_revision"], "Document version must match its source revision")
    else:
        _require("version" not in document, "Document version requires an explicit source revision")
    publisher_base = _publisher_base(metadata["publisher_base"])
    timestamp = _timestamp(document.get("lastChangeDateTime"))
    _require(document.get("caseVersion") == "1.1" and document.get("adoptionStatus") == "Draft", "Expected CASE 1.1 Draft document")
    _text(document.get("creator"), "CFDocument.creator")
    _text(document.get("title"), "CFDocument.title")

    entities = {}
    uris = set()

    def register(row, kind):
        row = _object(row, kind)
        _require(_BASE <= set(row) and set(row) <= _FIELDS[kind], f"Unexpected or missing {kind} fields")
        identifier = row["identifier"]
        try:
            parsed = uuid.UUID(identifier) if isinstance(identifier, str) else None
            _require(parsed is not None and parsed.version == 5 and str(parsed) == identifier, f"{kind} identifier must be a canonical UUIDv5")
        except (ValueError, AttributeError) as exc:
            raise ValueError(f"{kind} identifier must be a canonical UUIDv5") from exc
        _require(identifier not in entities, f"Duplicate entity UUID: {identifier}")
        uri = _text(row["uri"], f"{kind}.uri")
        _require(uri.startswith(publisher_base + "/") and uri not in uris, f"Duplicate or out-of-base {kind} URI")
        parsed_uri = urlsplit(uri)
        _require(not parsed_uri.query and not parsed_uri.fragment, f"Unexpected {kind} URI query/fragment")
        _require(_timestamp(row["lastChangeDateTime"]) == timestamp, "Entity timestamp differs from explicit source snapshot")
        entities[identifier] = (kind, row)
        uris.add(uri)
        return identifier

    document_id = register(document, "document")
    items = _array(package["CFItems"], "CFItems")
    item_index = {}
    kinds = {"faculty": [], "course": [], "competency": []}
    source_ids = set()
    for row in items:
        identifier = register(row, "item")
        info = _ultimo_extension(row, _ITEM_EXTENSION_FIELDS, _ITEM_EXTENSION_FIELDS - {"legacy_umbrella"}, "item")
        kind = info["kind"]
        _require(isinstance(kind, str) and kind in kinds, "Unknown public item kind")
        code = _text(row.get("humanCodingScheme"), "humanCodingScheme")
        _require(info["source_id"] == code and code not in source_ids, "Duplicate or mismatched canonical source ID")
        patterns = {"faculty": r"[A-Z]{3}", "course": r"[A-Z]{3}-\d{3}", "competency": r"(?:[A-Z]{3}-\d{3}\.L\d{2}|INT\.learning)"}
        _require(re.fullmatch(patterns[kind], code), "Unexpected canonical source ID for item kind")
        _text(info["content_status"], "content_status")
        source_path = _text(info["source_path"], "source_path")
        expected_path = {"faculty": "framework/faculties.json", "course": "framework/catalogue.json", "competency": "framework/competencies.json"}[kind]
        _require(source_path == expected_path, "Unexpected canonical source path")
        _require(row.get("CFItemType") == kind.title(), "CFItemType disagrees with public item kind")
        _text(row.get("fullStatement"), "fullStatement")
        _text(row.get("abbreviatedStatement"), "abbreviatedStatement")
        if "legacy_umbrella" in info:
            _require(info["legacy_umbrella"] is True and code == "INT.learning" and kind == "competency", "Unexpected legacy umbrella marker")
        if code == "INT.learning":
            _require(info.get("legacy_umbrella") is True, "Legacy umbrella needs an explicit marker")
        item_index[identifier] = row
        kinds[kind].append(identifier)
        source_ids.add(code)

    definitions = _object(package["CFDefinitions"], "CFDefinitions")
    _require(set(definitions) == {"CFItemTypes", "CFLicenses"}, "Unexpected public definition fields")
    types = _array(definitions["CFItemTypes"], "CFItemTypes")
    licenses = _array(definitions["CFLicenses"], "CFLicenses")
    type_index = {}
    for row in types:
        identifier = register(row, "type")
        title = _text(row.get("title"), "CFItemType.title")
        _require(title in {"Faculty", "Course", "Competency"} and title not in type_index, "Unexpected or duplicate CFItemType")
        _text(row.get("description"), "CFItemType.description")
        _text(row.get("hierarchyCode"), "CFItemType.hierarchyCode")
        type_index[title] = identifier
    _require(set(type_index) == {"Faculty", "Course", "Competency"}, "Expected three public item types")
    _require(len(licenses) == 1, "Expected one unchanged MIT licence definition")
    license_id = register(licenses[0], "license")
    _require(licenses[0].get("title") == "MIT License", "Expected MIT licence")
    _text(licenses[0].get("licenseText"), "licenseText")

    def link(link_value, allowed_ids, label):
        value = _object(link_value, label)
        _require(set(value) == {"title", "identifier", "uri"}, f"Invalid {label} link fields")
        identifier = value["identifier"]
        _require(isinstance(identifier, str) and identifier in allowed_ids and identifier in entities, f"Unresolved {label} UUID")
        kind, target = entities[identifier]
        title = target.get("abbreviatedStatement") if kind == "item" else target.get("title")
        _require(value["uri"] == target["uri"] and value["title"] == title, f"Mismatched {label} URI/title")
        return identifier

    link(document.get("licenseURI"), {license_id}, "document license")
    for identifier, row in item_index.items():
        type_id = link(row.get("CFItemTypeURI"), set(type_index.values()), "item type")
        _require(type_id == type_index[row["CFItemType"]], "Item type reference disagrees with type name")
        link(row.get("licenseURI"), {license_id}, "item license")

    associations = _array(package["CFAssociations"], "CFAssociations")
    public_nodes = set(item_index) | {document_id}
    parent = {}
    hierarchy = []
    precedes = []
    relationships = set()
    sibling_order = set()
    for row in associations:
        register(row, "association")
        origin = link(row.get("originNodeURI"), public_nodes, "association origin")
        destination = link(row.get("destinationNodeURI"), public_nodes, "association destination")
        relation = row.get("associationType")
        _require(isinstance(relation, str) and relation in {"isChildOf", "precedes"}, "Unexpected association vocabulary in current public profile")
        _require(origin != destination, "Self association")
        key = (relation, origin, destination)
        _require(key not in relationships, "Duplicate relationship")
        relationships.add(key)
        if relation == "isChildOf":
            _require(origin in item_index and origin not in parent, "Each item must have exactly one parent")
            _require(type(row.get("sequenceNumber")) is int and row["sequenceNumber"] >= 0, "Child association needs a non-negative integer display order")
            order = (destination, row["sequenceNumber"])
            _require(order not in sibling_order, "Sibling sequenceNumber must be unique")
            sibling_order.add(order)
            parent[origin] = destination
            hierarchy.append((origin, destination))
        else:
            _require(origin in item_index and destination in item_index, "Prerequisites must reference public items")
            origin_kind = item_index[origin]["extensions"]["ultimo"]["kind"]
            destination_kind = item_index[destination]["extensions"]["ultimo"]["kind"]
            _require(origin_kind == destination_kind and origin_kind in {"course", "competency"}, "Prerequisite must connect courses or lesson competencies")
            if origin_kind == "competency":
                origin_code = item_index[origin]["humanCodingScheme"]
                destination_code = item_index[destination]["humanCodingScheme"]
                _require("." in origin_code and "." in destination_code and origin_code.split(".")[0] == destination_code.split(".")[0] and "INT.learning" not in {origin_code, destination_code}, "Lesson prerequisites must stay inside their canonical course")
            precedes.append((origin, destination))
    _require(set(parent) == set(item_index), "Public hierarchy does not cover every item")
    for identifier, row in item_index.items():
        info = row["extensions"]["ultimo"]
        destination = parent[identifier]
        parent_kind = "document" if destination == document_id else item_index[destination]["extensions"]["ultimo"]["kind"]
        expected = {"faculty": {"document"}, "course": {"faculty"}, "competency": {"course"}}
        if info.get("legacy_umbrella"):
            expected["competency"] = {"faculty"}
        _require(parent_kind in expected[info["kind"]], "Hierarchy parent kind disagrees with item kind")
        code = row["humanCodingScheme"]
        if info["kind"] == "course":
            _require(item_index[destination]["humanCodingScheme"] == code.split("-")[0], "Course is linked to the wrong faculty")
        elif info["kind"] == "competency":
            expected_code = "INT" if info.get("legacy_umbrella") else code.split(".")[0]
            _require(item_index[destination]["humanCodingScheme"] == expected_code, "Competency is linked to the wrong canonical parent")
    _dag(public_nodes, hierarchy, "Hierarchy")
    _dag(set(item_index), precedes, "Prerequisites")

    rubrics = _array(package["CFRubrics"], "CFRubrics")
    rubric_targets = set()
    for rubric in rubrics:
        rubric_id = register(rubric, "rubric")
        _text(rubric.get("title"), "rubric.title")
        criteria = _array(rubric.get("CFRubricCriteria"), "CFRubricCriteria")
        _require(len(criteria) == 1, "Expected one criterion per competency rubric")
        criterion = criteria[0]
        criterion_id = register(criterion, "criterion")
        _require("weight" not in criterion, "Unvalidated rubric weights must not be exported")
        target = link(criterion.get("CFItemURI"), set(kinds["competency"]), "rubric competency")
        _require(target not in rubric_targets, "Duplicate competency rubric")
        rubric_targets.add(target)
        _require(criterion.get("rubricId") == rubric_id, "Criterion rubricId disagrees with its parent")
        _require(type(criterion.get("position")) is int and criterion["position"] == 0, "Criterion must have position 0")
        _text(criterion.get("description"), "criterion.description")
        levels = _array(criterion.get("CFRubricCriterionLevels"), "CFRubricCriterionLevels")
        _require(len(levels) == 7 and all(type(row) is dict and type(row.get("position")) is int for row in levels) and [row["position"] for row in levels] == list(range(7)), "Expected seven ordered rubric levels 0–6")
        for level in levels:
            register(level, "level")
            _require("score" not in level, "Unvalidated rubric scores must not be exported")
            _require(level.get("rubricCriterionId") == criterion_id, "Level rubricCriterionId disagrees with its parent")
            _text(level.get("description"), "level.description")
            _text(level.get("quality"), "level.quality")
    _require(rubric_targets == set(kinds["competency"]), "Rubrics must cover every competency exactly once")
    return {
        "faculties": len(kinds["faculty"]), "courses": len(kinds["course"]),
        "competencies": len(kinds["competency"]), "items": len(items),
        "associations": len(associations), "rubrics": len(rubrics),
    }


def _pinned_schema_bytes(path):
    path = Path(path)
    try:
        _require(path.stat().st_size <= MAX_SCHEMA_BYTES, "Official schema exceeds the size limit")
        content = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"Cannot read official schema: {exc}") from exc
    _require(hashlib.sha256(content).hexdigest() == SCHEMA_SHA256, "Official schema SHA-256 does not match the pinned 1EdTech release")
    return content


def validate_official_schema(package, schema_file):
    """Use the exact official CASE 1.1 package schema, with format checking."""
    schema = json.loads(_pinned_schema_bytes(schema_file))
    try:
        from jsonschema import Draft201909Validator, FormatChecker
    except ImportError as exc:
        raise ValueError("Official schema validation needs jsonschema; install the development dependency with: python -m pip install jsonschema") from exc
    validator = Draft201909Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(package), key=lambda error: tuple(str(part) for part in error.absolute_path))
    if errors:
        error = errors[0]
        location = "/" + "/".join(str(part) for part in error.absolute_path)
        raise ValueError(f"Official CASE schema: {location}: {error.message}")


def fetch_official_schema(cache_path):
    """Fetch and cache unmodified official bytes only when explicitly called."""
    cache_path = Path(cache_path)
    _require(not cache_path.is_symlink(), "Schema cache path must not be a symlink")
    if cache_path.exists():
        _pinned_schema_bytes(cache_path)
        return cache_path
    try:
        with urlopen(SCHEMA_URL, timeout=20) as response:
            _require(urlsplit(response.geturl()).scheme == "https", "Official schema download left HTTPS")
            content = response.read(MAX_SCHEMA_BYTES + 1)
        _require(len(content) <= MAX_SCHEMA_BYTES, "Official schema exceeds the size limit")
        _require(hashlib.sha256(content).hexdigest() == SCHEMA_SHA256, "Downloaded official schema SHA-256 does not match the pinned release")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=cache_path.parent, prefix=".case-schema-", delete=False) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(content)
            os.replace(temporary_path, cache_path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
    except OSError as exc:
        raise ValueError(f"Cannot fetch official CASE schema: {exc}") from exc
    return cache_path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="Public JSON package generated by tools/export_case.py")
    schema = parser.add_mutually_exclusive_group()
    schema.add_argument("--schema-file", type=Path, help="Unmodified official CASE 1.1 package schema; SHA-256 checked")
    schema.add_argument("--fetch-schema", action="store_true", help="Explicitly download/cache the pinned official schema")
    parser.add_argument("--cache-dir", type=Path, default=Path.home() / ".cache" / "ultimo" / "case", help="Official schema cache directory (used only with --fetch-schema)")
    args = parser.parse_args(argv)
    try:
        package = json.loads(args.package.read_text(encoding="utf-8"))
        counts = validate_package(package)
        schema_file = fetch_official_schema(args.cache_dir / SCHEMA_FILENAME) if args.fetch_schema else args.schema_file
        if schema_file is not None:
            validate_official_schema(package, schema_file)
        print("CASE public export: " + ", ".join(f"{value} {key}" for key, value in counts.items()) + ".")
        print("Official pinned schema: " + ("passed." if schema_file is not None else "not requested (semantic checks only)."))
        print("Publication: offline/unpublished; URI resolution unchecked; no CASE service certification claimed.")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"CASE validation failed: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

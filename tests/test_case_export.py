"""Public CASE export coverage, identities, relationships and privacy boundaries."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from tools.export_case import ROOT, build_package
from tools.validate_case import SCHEMA_URL, fetch_official_schema, validate_official_schema, validate_package


BASE = "https://reserved.invalid/ultimo/case"
CHANGED = "2026-11-29T00:00:00Z"


def entities(package):
    """Enumerate entity declarations, excluding the repeated link references."""
    yield package["CFDocument"]
    yield from package["CFItems"]
    yield from package["CFAssociations"]
    for definitions in package.get("CFDefinitions", {}).values():
        if isinstance(definitions, list):
            yield from definitions
    for rubric in package["CFRubrics"]:
        yield rubric
        for criterion in rubric["CFRubricCriteria"]:
            yield criterion
            yield from criterion["CFRubricCriterionLevels"]


class CaseExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package = build_package(ROOT, publisher_base=BASE, last_changed=CHANGED)
        cls.items = {item["humanCodingScheme"]: item for item in cls.package["CFItems"]}
        cls.faculties = json.loads((ROOT / "framework/faculties.json").read_text(encoding="utf-8"))
        cls.courses = json.loads((ROOT / "framework/catalogue.json").read_text(encoding="utf-8"))
        cls.competencies = json.loads((ROOT / "framework/competencies.json").read_text(encoding="utf-8"))
        cls.syllabuses = {
            course["id"]: json.loads((ROOT / course["syllabus"]).read_text(encoding="utf-8"))
            for course in cls.courses
        }

    def copy_sources(self, destination):
        """Copy only files that this public exporter is allowed to consume."""
        for name in ("faculties.json", "catalogue.json", "competencies.json", "levels.json"):
            folder = destination / "framework"
            folder.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / "framework" / name, folder / name)
        for course in self.courses:
            source = ROOT / course["syllabus"]
            target = destination / course["syllabus"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        shutil.copyfile(ROOT / "LICENSE", destination / "LICENSE")

    def test_complete_public_framework_and_draft_offline_status(self):
        self.assertEqual(len(self.package["CFItems"]), 687)
        self.assertEqual(len(self.package["CFRubrics"]), 537)
        for item_type, records in (("Faculty", self.faculties), ("Course", self.courses), ("Competency", self.competencies)):
            selected = {item["humanCodingScheme"] for item in self.package["CFItems"] if item["CFItemType"] == item_type}
            self.assertEqual(selected, {record["id"] for record in records})
        self.assertEqual(self.package["CFDocument"]["caseVersion"], "1.1")
        self.assertEqual(self.package["CFDocument"]["adoptionStatus"], "Draft")
        self.assertEqual(self.package["CFDefinitions"]["CFLicenses"][0]["licenseText"], (ROOT / "LICENSE").read_text(encoding="utf-8"))
        metadata = self.package["CFDocument"]["extensions"]["ultimo"]
        self.assertEqual(metadata["export_status"], "offline_unpublished")
        self.assertEqual(metadata["uri_resolution"], "unchecked")
        validate_package(self.package)

    def test_entity_uuids_are_globally_unique_and_links_resolve_exactly(self):
        declared = list(entities(self.package))
        identifiers = [record["identifier"] for record in declared]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertTrue(all(UUID(identifier).version == 5 for identifier in identifiers))
        by_id = {record["identifier"]: record for record in declared}
        for association in self.package["CFAssociations"]:
            for field in ("originNodeURI", "destinationNodeURI"):
                link = association[field]
                self.assertIn(link["identifier"], by_id)
                self.assertEqual(link["uri"], by_id[link["identifier"]]["uri"])

    def test_full_hierarchy_points_child_to_parent(self):
        expected = {record["id"]: self.package["CFDocument"]["identifier"] for record in self.faculties}
        expected.update({record["id"]: self.items[record["faculty"]]["identifier"] for record in self.courses})
        expected.update({record["id"]: self.items[record.get("course", record["faculty"])]["identifier"] for record in self.competencies})
        parents = {}
        for association in self.package["CFAssociations"]:
            if association["associationType"] == "isChildOf":
                child = association["originNodeURI"]["identifier"]
                self.assertNotIn(child, parents)
                parents[child] = association["destinationNodeURI"]["identifier"]
        self.assertEqual(parents, {self.items[source_id]["identifier"]: parent for source_id, parent in expected.items()})
        for child in parents:
            seen = set()
            while child in parents:
                self.assertNotIn(child, seen)
                seen.add(child)
                child = parents[child]
            self.assertEqual(child, self.package["CFDocument"]["identifier"])

    def test_prerequisite_edges_match_declared_direction_without_inference(self):
        expected = set()
        for course_id, syllabus in self.syllabuses.items():
            expected.update((prerequisite, course_id) for prerequisite in syllabus["prerequisites"])
            for lesson in syllabus["lessons"]:
                expected.update((f"{course_id}.{prerequisite}", lesson["competency"]) for prerequisite in lesson["prerequisite_lessons"])
        code_by_uuid = {item["identifier"]: code for code, item in self.items.items()}
        actual = [
            (code_by_uuid[association["originNodeURI"]["identifier"]], code_by_uuid[association["destinationNodeURI"]["identifier"]])
            for association in self.package["CFAssociations"] if association["associationType"] == "precedes"
        ]
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))
        self.assertEqual({association["associationType"] for association in self.package["CFAssociations"]}, {"isChildOf", "precedes"})

    def test_rubric_preserves_each_competency_and_seven_observable_levels(self):
        expected = {self.items[record["id"]]["identifier"]: record for record in self.competencies}
        quality_by_level = {record["level"]: record["title"] for record in json.loads((ROOT / "framework/levels.json").read_text(encoding="utf-8"))}
        seen = set()
        for rubric in self.package["CFRubrics"]:
            self.assertEqual(len(rubric["CFRubricCriteria"]), 1)
            criterion = rubric["CFRubricCriteria"][0]
            competency_id = criterion["CFItemURI"]["identifier"]
            self.assertNotIn(competency_id, seen)
            seen.add(competency_id)
            self.assertNotIn("weight", criterion)
            levels = sorted(criterion["CFRubricCriterionLevels"], key=lambda level: level["position"])
            self.assertEqual([level["position"] for level in levels], list(range(7)))
            self.assertEqual([level["description"] for level in levels], expected[competency_id]["levels"])
            self.assertEqual([level["quality"] for level in levels], [quality_by_level[position] for position in range(7)])
            self.assertTrue(all("score" not in level for level in levels))
        self.assertEqual(seen, set(expected))

    def test_same_snapshot_is_deterministic_and_identity_survives_republication(self):
        repeated = build_package(ROOT, publisher_base=BASE, last_changed=CHANGED)
        self.assertEqual(self.package, repeated)
        moved = build_package(ROOT, publisher_base="https://example.org/new/publisher", last_changed="2027-01-01T01:00:00+01:00", source_revision="a9b4ef102d75bc89e643f202739eb462a457bddd")
        self.assertEqual([record["identifier"] for record in entities(self.package)], [record["identifier"] for record in entities(moved)])
        self.assertNotEqual(self.package["CFDocument"]["uri"], moved["CFDocument"]["uri"])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.copy_sources(root)
            path = root / "framework/competencies.json"
            records = json.loads(path.read_text(encoding="utf-8"))
            records[0]["title"] = "Reworded independent learning"
            records[0]["levels"][1] = "Revised public level description"
            path.write_text(json.dumps(records), encoding="utf-8")
            changed = build_package(root, publisher_base=BASE, last_changed=CHANGED)
            self.assertEqual([record["identifier"] for record in entities(self.package)], [record["identifier"] for record in entities(changed)])
            self.assertNotEqual(self.package, changed)

    def test_unknown_fields_and_unrelated_private_files_are_never_exported(self):
        canary = "PRIVATE_CASE_CANARY_8a7db2"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.copy_sources(root)
            for name in ("framework/faculties.json", "framework/catalogue.json", "framework/competencies.json", "framework/levels.json", "curriculum/INT-101/syllabus.json"):
                path = root / name
                data = json.loads(path.read_text(encoding="utf-8"))
                record = data[0] if isinstance(data, list) else data
                record["private_learner_note"] = canary
                path.write_text(json.dumps(data), encoding="utf-8")
            for name in (".env", "learner-data/records.json", "dist/curriculum.json", "curriculum/INT-101/private-notes.json"):
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(canary, encoding="utf-8")
            self.assertNotIn(canary, json.dumps(build_package(root, publisher_base=BASE, last_changed=CHANGED)))

    def test_redirected_inputs_and_parent_directories_are_rejected(self):
        for relative in ("framework/competencies.json", "framework", "curriculum/INT-101/syllabus.json", "curriculum/INT-101", "curriculum", "LICENSE"):
            with self.subTest(path=relative), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary) / "source"
                root.mkdir()
                self.copy_sources(root)
                source = root / relative
                moved = Path(temporary) / "redirected-input"
                source.rename(moved)
                source.symlink_to(moved, target_is_directory=moved.is_dir())
                with self.assertRaises(ValueError):
                    build_package(root, publisher_base=BASE, last_changed=CHANGED)

    def test_source_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.copy_sources(root)
            path = root / "framework/catalogue.json"
            records = json.loads(path.read_text(encoding="utf-8"))
            records[0]["syllabus"] = "../private-records.json"
            path.write_text(json.dumps(records), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_package(root, publisher_base=BASE, last_changed=CHANGED)

    def test_redirected_root_and_unknown_source_references_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "source"
            root.mkdir()
            self.copy_sources(root)
            redirected = Path(temporary) / "source-link"
            redirected.symlink_to(root, target_is_directory=True)
            with self.assertRaises(ValueError):
                build_package(redirected, publisher_base=BASE, last_changed=CHANGED)
            path = root / "curriculum/INT-101/syllabus.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["prerequisites"].append("PRIVATE-UNKNOWN-999")
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_package(root, publisher_base=BASE, last_changed=CHANGED)

    def test_invalid_publisher_and_implicit_or_invalid_timestamp_fail(self):
        for base in ("", "relative/path", "file:///tmp/case", "https://user:password@example.org/case", "https://example.org/case?token=private", "https://example.org/case#part"):
            with self.subTest(base=base), self.assertRaises(ValueError):
                build_package(ROOT, publisher_base=base, last_changed=CHANGED)
        for timestamp in ("", "now", "2026-11-29", "2026-11-29T00:00:00", "2026-02-30T00:00:00Z", "2026-11-29T00:00:00+01:60", "2026-11-29T00:00:00+00:99"):
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                build_package(ROOT, publisher_base=BASE, last_changed=timestamp)
        with self.assertRaises(TypeError):
            build_package(ROOT, publisher_base=BASE)

    def test_semantic_validator_rejects_broken_links_duplicate_ids_cycles_and_levels(self):
        def broken_link(package):
            package["CFAssociations"][0]["destinationNodeURI"]["uri"] = "https://example.org/wrong-resource"

        def duplicate_uuid(package):
            package["CFItems"][1]["identifier"] = package["CFItems"][0]["identifier"]

        def cycle(package):
            association = next(record for record in package["CFAssociations"] if record["associationType"] == "isChildOf")
            association["destinationNodeURI"] = copy.deepcopy(association["originNodeURI"])

        def missing_level(package):
            package["CFRubrics"][0]["CFRubricCriteria"][0]["CFRubricCriterionLevels"].pop()

        def invalid_timestamp(package):
            for record in entities(package):
                record["lastChangeDateTime"] = "2026-11-29T00:00:00+01:60"

        for mutation in (broken_link, duplicate_uuid, cycle, missing_level, invalid_timestamp):
            with self.subTest(mutation=mutation.__name__):
                package = copy.deepcopy(self.package)
                mutation(package)
                with self.assertRaises(ValueError):
                    validate_package(package)

    def test_semantic_validator_reports_malformed_rows_as_value_errors(self):
        for collection in ("CFItems", "CFAssociations", "CFRubrics"):
            with self.subTest(collection=collection):
                package = copy.deepcopy(self.package)
                package[collection][0] = "invalid entity"
                with self.assertRaises(ValueError):
                    validate_package(package)
        package = copy.deepcopy(self.package)
        package["CFRubrics"][0]["CFRubricCriteria"][0]["CFRubricCriterionLevels"][0] = None
        with self.assertRaises(ValueError):
            validate_package(package)

    def test_unmapped_optional_reference_fields_cannot_bypass_reference_closure(self):
        external = {
            "title": "Unmapped external reference",
            "identifier": "7b538c6f-3c88-576d-b093-4ff7529183d9",
            "uri": "https://example.org/unmapped-resource",
        }
        for collection, field in (("CFDocument", "subjectURI"), ("CFItems", "subjectURI"), ("CFItems", "conceptKeywordsURI"), ("CFAssociations", "CFAssociationGroupingURI")):
            with self.subTest(collection=collection, field=field):
                package = copy.deepcopy(self.package)
                row = package[collection] if collection == "CFDocument" else package[collection][0]
                row[field] = copy.deepcopy(external)
                with self.assertRaises(ValueError):
                    validate_package(package)

    def test_official_schema_is_hash_pinned_before_use_or_cache(self):
        with tempfile.TemporaryDirectory() as temporary:
            schema_file = Path(temporary) / "untrusted-schema.json"
            schema_file.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                validate_official_schema(self.package, schema_file)
            with patch("tools.validate_case.urlopen") as download:
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    fetch_official_schema(schema_file)
                download.assert_not_called()
            cache_file = Path(temporary) / "cache" / "schema.json"
            with patch("tools.validate_case.urlopen") as download:
                response = download.return_value.__enter__.return_value
                response.geturl.return_value = SCHEMA_URL
                response.read.return_value = b"{}"
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    fetch_official_schema(cache_file)
            self.assertFalse(cache_file.exists())

    def test_cli_requires_explicit_publication_inputs_and_writes_repeatable_bytes(self):
        script = ROOT / "tools/export_case.py"
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "case.json"
            missing = subprocess.run([sys.executable, str(script), "--output", str(output)], text=True, capture_output=True)
            self.assertNotEqual(missing.returncode, 0)
            self.assertFalse(output.exists())
            command = [sys.executable, str(script), "--publisher-base", BASE, "--last-changed", CHANGED, "--output", str(output)]
            first = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            first_bytes = output.read_bytes()
            second = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(first_bytes, output.read_bytes())
            self.assertEqual(json.loads(first_bytes), self.package)
            invalid = subprocess.run([sys.executable, str(script), "--publisher-base", BASE, "--last-changed", "invalid", "--output", str(output)], text=True, capture_output=True)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertEqual(output.read_bytes(), first_bytes)
            self.assertEqual(list(output.parent.glob(".case-*.tmp")), [])


if __name__ == "__main__":
    unittest.main()

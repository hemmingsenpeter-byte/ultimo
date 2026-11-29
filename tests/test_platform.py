import json
from copy import deepcopy
import tempfile
import unittest
from pathlib import Path
from tools.build import compile_data, build, compile_framework, extract_sections, evidence_rubric, ROOT

class PlatformTests(unittest.TestCase):
    def test_compiler_uses_canonical_curriculum(self):
        data = compile_data()
        self.assertEqual(len(data["faculties"]), 16)
        self.assertEqual(len(data["courses"]), 134)
        authored = [c for c in data["courses"] if c["authored"]]
        self.assertGreaterEqual(len(authored), 10)
        self.assertEqual(len(data["frameworks"]), sum(len(c["lessons"]) for c in authored))
        for c in authored:
            for l in c["lessons"]:
                self.assertTrue(l["sections"])
                self.assertTrue(l["assessment_record"]["questions"])
                self.assertTrue(l["source_record"]["claims"])
                self.assertRegex(l["evidence_rubric"]["version"], r"^sha256:[a-f0-9]{64}$")
                self.assertEqual(l["evidence_rubric"]["criterion"], l["evidence_criterion"])
                competency = next(item for item in data["competencies"] if item["id"] == l["competency"])
                self.assertEqual(l["evidence_rubric"], evidence_rubric(competency, l["evidence_criterion"]))
                self.assertFalse(any("<details>" in s["body"] for s in l["sections"]))
        for c in data["courses"]:
            if not c["authored"]:
                self.assertTrue(all("sections" not in l for l in c["lessons"]))

    def test_answers_not_in_reader_sections(self):
        sections = extract_sections("## Teaching\nContent\n<details><summary>Answers</summary>\nSecret answer\n</details>\n## Review\nNext")
        self.assertNotIn("Secret answer", str(sections))
        self.assertEqual([s["title"] for s in sections], ["Teaching", "Review"])

    def test_build_exports_only_public_curriculum(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            build(ROOT, out)
            self.assertEqual({p.name for p in out.iterdir()}, {"index.html","style.css","app.js","state.mjs","tutor.mjs","portfolio.mjs","progression.mjs","curriculum.json"})
            data = json.loads((out / "curriculum.json").read_text())
            self.assertEqual(data["version"], "0.5.0")
            self.assertNotIn("learner", data)

    def test_rubric_versions_track_assessment_content(self):
        competency = {"id": "INT-101.L01", "title": "A title", "levels": [str(i) for i in range(7)]}
        original = evidence_rubric(competency, "Explain and apply the idea.")
        self.assertEqual(original, evidence_rubric({**competency, "title": "Unrelated title"}, "Explain and apply the idea."))
        self.assertNotEqual(original["version"], evidence_rubric(competency, "Explain a different criterion.")["version"])
        self.assertNotEqual(original["version"], evidence_rubric({**competency, "id": "INT-101.L02"}, "Explain and apply the idea.")["version"])
        changed = {**competency, "levels": ["Changed level"] + competency["levels"][1:]}
        self.assertNotEqual(original["version"], evidence_rubric(changed, "Explain and apply the idea.")["version"])
        original["levels"][0] = "A caller's edit"
        self.assertEqual(competency["levels"][0], "0")

    def test_framework_records_preserve_ids_and_real_authored_content(self):
        data = compile_data()
        sources = {item["id"] for item in data["sources"]}
        models = {item["id"]: item for item in data["frameworks"]}
        expected_ids = {course["id"] + "." + lesson["id"] for course in data["courses"] if course["authored"] for lesson in course["lessons"]}
        self.assertEqual(set(models), expected_ids)
        self.assertEqual(len(models), len(data["frameworks"]))
        for course in data["courses"]:
            if not course["authored"]:
                continue
            for lesson in course["lessons"]:
                key = course["id"] + "." + lesson["id"]
                model = models[key]
                self.assertEqual((model["course"], model["title"], model["status"]), (course["id"], lesson["title"], "draft"))
                self.assertEqual(model["body"], next(s["body"].strip() for s in lesson["sections"] if s["title"] == "Framework"))
                self.assertEqual(model["competency_ids"], [lesson["competency"]])
                self.assertEqual(model["purpose"], lesson["outcome"])
                self.assertEqual(model["origin"], {"lesson_key": key, "source_path": f"curriculum/{course['id']}/{lesson['id']}.md", "source_status": lesson["source_record"]["status"]})
                mapped_ids = list(dict.fromkeys(sid for claim in lesson["source_record"]["claims"] for sid in claim["source_ids"]))
                self.assertEqual(model["source_ids"], mapped_ids)
                self.assertTrue(set(model["source_ids"]) <= sources)
                self.assertEqual(model["evidence_strength"], "draft_reference_mapping")
                self.assertIn(lesson["source_record"]["original_material"], model["assumptions"])
                self.assertTrue(model["steps"])
                self.assertTrue(all(part.strip() and part in model["body"] for part in model["steps"]))
                for field in ("when_to_use", "when_not_to_use", "worked_case", "counterexample", "practice", "transfer", "accessible_text"):
                    self.assertTrue(model[field].strip(), (key, field))
                self.assertEqual(model["when_to_use"], model["practice"])
                self.assertEqual(model["accessible_text"], model["body"])
                self.assertTrue(model["limitations"])
                self.assertRegex(model["version"], r"^sha256:[a-f0-9]{64}$")
                self.assertTrue(all((ROOT / path).is_file() for path in model["revision"]["source_paths"]))
                expected_locators = [{**locator, "claim": claim["claim"], "verification": claim["verification"], "status": lesson["source_record"]["status"], "access_date": lesson["source_record"]["access_date"]} for claim in lesson["source_record"]["claims"] for locator in claim["locators"]]
                self.assertEqual(model["source_locators"], expected_locators)

    def test_framework_preserves_nested_practice_and_separates_counterexample(self):
        models = {item["id"]: item for item in compile_data()["frameworks"]}
        model = models["MEN-102.L01"]
        self.assertIn("### Worked solution", model["practice"])
        self.assertGreater(len(model["practice"]), 200)
        self.assertNotIn("### Contrasting case", model["worked_case"])
        self.assertNotIn(model["counterexample"], model["worked_case"])
        self.assertNotIn("<details>", model["practice"])

    def test_framework_versions_follow_model_content_not_unrelated_metadata(self):
        data = compile_data()
        course = next(item for item in data["courses"] if item["id"] == "INT-101")
        lesson = course["lessons"][0]
        text = (ROOT / "curriculum/INT-101/L01.md").read_text(encoding="utf-8")
        sources = {item["id"] for item in data["sources"]}
        original = compile_framework(course["id"], lesson, text, sources)
        unrelated = {**lesson, "estimated_minutes": 999, "unrelated_ui_field": "new"}
        self.assertEqual(original, compile_framework(course["id"], unrelated, text, sources))
        changed = compile_framework(course["id"], {**lesson, "outcome": lesson["outcome"] + " Revised scope."}, text, sources)
        self.assertEqual(original["id"], changed["id"])
        self.assertNotEqual(original["version"], changed["version"])
        changed_text = text.replace(original["worked_case"], original["worked_case"] + "\n\nA revised fictional example.")
        self.assertNotEqual(original["version"], compile_framework(course["id"], lesson, changed_text, sources)["version"])
        changed_lesson = deepcopy(lesson)
        changed_lesson["source_record"]["claims"][0]["locators"][0]["locator"] += "; revised locator"
        self.assertNotEqual(original["version"], compile_framework(course["id"], changed_lesson, text, sources)["version"])
        self.assertEqual(original, compile_framework(course["id"], lesson, text, sources))

    def test_framework_fails_clearly_for_missing_teaching_or_unknown_sources(self):
        data = compile_data()
        course = next(item for item in data["courses"] if item["id"] == "INT-101")
        lesson = course["lessons"][0]
        text = (ROOT / "curriculum/INT-101/L01.md").read_text(encoding="utf-8")
        sources = {item["id"] for item in data["sources"]}
        with self.assertRaisesRegex(ValueError, "INT-101.L01.*Guided practice"):
            compile_framework(course["id"], lesson, text.replace("## Guided practice", "## Renamed exercise"), sources)
        with self.assertRaisesRegex(ValueError, "INT-101.L01.*unknown or missing mapped source"):
            compile_framework(course["id"], lesson, text, set())
        changed = deepcopy(lesson)
        changed["source_record"]["claims"][0]["locators"][0]["source_id"] = "unmapped-reference"
        with self.assertRaisesRegex(ValueError, "INT-101.L01.*locator source"):
            compile_framework(course["id"], changed, text, sources)

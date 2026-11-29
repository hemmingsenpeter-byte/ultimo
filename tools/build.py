"""Compile the canonical curriculum to a portable, dependency-free static site."""
import hashlib
import json
import re
import shutil
from pathlib import Path
if __package__:
    from .validate import ROOT, validate
    from .validate_framework import validate_framework
    from .validate_content import validate_content
else:
    from validate import ROOT, validate
    from validate_framework import validate_framework
    from validate_content import validate_content

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def evidence_rubric(competency, criterion):
    """Version the exact public criteria recorded with a learner's own attempt."""
    payload = {"competency": competency["id"], "criterion": criterion, "levels": competency["levels"]}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"version": "sha256:" + hashlib.sha256(encoded).hexdigest(),
            "criterion": criterion, "levels": list(competency["levels"])}

def extract_sections(text):
    """Split known Markdown headings, withholding inline answer key from lesson display."""
    text = re.sub(r"<details>.*?</details>", "", text, flags=re.S | re.I)
    sections = []
    current = {"title": "", "body": ""}
    for line in text.splitlines():
        if line.startswith("## ") or line.startswith("### "):
            if current["body"].strip() or current["title"]:
                sections.append(current)
            current = {"title": line.lstrip("# ").strip(), "body": ""}
        else:
            current["body"] += line + "\n"
    if current["body"].strip() or current["title"]:
        sections.append(current)
    return sections

def framework_section(text, title, lesson_key, include_children=False):
    """Read an authored heading without flattening its nested practice content."""
    text = re.sub(r"<details>.*?</details>", "", text, flags=re.S | re.I)
    headings = list(re.finditer(r"^(#{2,6})\s+(.+?)\s*$", text, flags=re.M))
    matches = [i for i, heading in enumerate(headings) if heading.group(2) == title]
    if len(matches) != 1:
        raise ValueError(f"Framework {lesson_key}: expected one {title!r} section")
    position = matches[0]
    heading = headings[position]
    end = len(text)
    for following in headings[position + 1:]:
        if not include_children or len(following.group(1)) <= len(heading.group(1)):
            end = following.start()
            break
    body = text[heading.end():end].strip()
    if not body:
        raise ValueError(f"Framework {lesson_key}: empty {title!r} section")
    return body

def compile_framework(course_id, lesson, text, known_sources):
    """Expose existing draft teaching as a reusable record, without new evidence claims."""
    key = course_id + "." + lesson["id"]
    source = lesson["source_record"]
    path = f"curriculum/{course_id}/{lesson['id']}.md"
    source_path = f"curriculum/{course_id}/{lesson['id']}.sources.json"

    def required(value, name):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Framework {key}: missing {name}")
        return value

    if not isinstance(source, dict):
        raise ValueError(f"Framework {key}: missing source map")
    source_status = required(source.get("status"), "source-map status")
    access_date = required(source.get("access_date"), "source-map access date")
    original = required(source.get("original_material"), "original-material context")
    if source.get("lesson") != key:
        raise ValueError(f"Framework {key}: source map belongs to another lesson")
    claims = source.get("claims")
    if not isinstance(claims, list) or not claims:
        raise ValueError(f"Framework {key}: missing source claims")
    source_ids, locators = [], []
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError(f"Framework {key}: malformed source claim")
        claim_text = required(claim.get("claim"), "claim text")
        verification = required(claim.get("verification"), "claim verification")
        references, mapped = claim.get("source_ids"), claim.get("locators")
        if not isinstance(references, list) or not references or any(not isinstance(sid, str) or sid not in known_sources for sid in references):
            raise ValueError(f"Framework {key}: unknown or missing mapped source")
        if not isinstance(mapped, list) or not mapped:
            raise ValueError(f"Framework {key}: missing source locators")
        located = set()
        for locator in mapped:
            if not isinstance(locator, dict):
                raise ValueError(f"Framework {key}: malformed source locator")
            sid = locator.get("source_id")
            if sid not in references:
                raise ValueError(f"Framework {key}: locator source is not mapped to its claim")
            located.add(sid)
            locators.append({"source_id": sid, "claim": claim_text,
                             "locator": required(locator.get("locator"), "source locator"),
                             "limitations": required(locator.get("limitations"), "source limitation"),
                             "verification": verification, "status": source_status, "access_date": access_date})
        if located != set(references):
            raise ValueError(f"Framework {key}: a mapped source has no locator")
        source_ids.extend(sid for sid in references if sid not in source_ids)

    body = framework_section(text, "Framework", key, include_children=True)
    practice = framework_section(text, "Guided practice", key, include_children=True)
    safety = framework_section(text, "Safety and accessibility", key, include_children=True)
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    caveats = [part for part in paragraphs if re.search(r"\b(not|limit\w*|boundar\w*|uncertain\w*|qualified|draft|heuristic\w*)\b", part, flags=re.I)]
    limits = ["These are lesson-level draft reference mappings, not independent validation of each framework step.",
              original, *caveats, *[item["limitations"] for item in locators],
              *[item["verification"] for item in locators], safety]
    record = {"id": key, "course": course_id, "title": required(lesson.get("title"), "title"),
              "body": body, "status": "draft", "competency_ids": [required(lesson.get("competency"), "competency ID")],
              "purpose": required(lesson.get("outcome"), "lesson outcome"),
              "origin": {"lesson_key": key, "source_path": path, "source_status": source_status},
              "source_ids": source_ids, "source_locators": locators, "evidence_strength": "draft_reference_mapping",
              "assumptions": [original, "This record is extracted from draft lesson text; it does not establish a validated intervention."],
              "when_to_use": practice, "when_not_to_use": safety, "steps": paragraphs,
              "worked_case": framework_section(text, "Worked example", key),
              "counterexample": framework_section(text, "Contrasting case", key),
              "practice": practice, "transfer": framework_section(text, "Independent transfer", key, include_children=True),
              "limitations": list(dict.fromkeys(limits)), "accessible_text": body,
              "revision": {"schema_version": "1.0.0", "method": "canonical-source-extraction",
                           "source_paths": [path, f"curriculum/{course_id}/syllabus.json", source_path],
                           "source_access_date": access_date}}
    encoded = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {**record, "version": "sha256:" + hashlib.sha256(encoded).hexdigest()}

def compile_data(root=ROOT):
    catalogue = read(root / "framework/catalogue.json")
    competencies = read(root / "framework/competencies.json")
    competency_map = {item["id"]: item for item in competencies}
    sources = read(root / "library/sources.json")
    known_sources = {item["id"] for item in sources}
    courses = []
    frameworks = []
    for entry in catalogue:
        folder = root / "curriculum" / entry["id"]
        syllabus = read(folder / "syllabus.json")
        authored = (folder / "course.json").is_file()
        course = {**syllabus, "authored": authored}
        if authored:
            course["overview"] = (folder / "README.md").read_text(encoding="utf-8")
            course["capstone"] = (folder / "assessment.md").read_text(encoding="utf-8")
            for lesson in course["lessons"]:
                lid = lesson["id"]
                lesson_text = (folder / (lid + ".md")).read_text(encoding="utf-8")
                lesson["sections"] = extract_sections(lesson_text)
                lesson["assessment_record"] = read(folder / (lid + ".assessment.json"))
                lesson["source_record"] = read(folder / (lid + ".sources.json"))
                lesson["evidence_rubric"] = evidence_rubric(competency_map[lesson["competency"]], lesson["evidence_criterion"])
                frameworks.append(compile_framework(entry["id"], lesson, lesson_text, known_sources))
        courses.append(course)
    return {"version": "0.5.0", "faculties": read(root / "framework/faculties.json"),
            "courses": courses, "sources": sources,
            "competencies": competencies,
            "levels": read(root / "framework/levels.json"), "frameworks": frameworks,
            "pathway": read(root / "pathways/five-year.json"),
            "semester": read(root / "pathways/semester-one.json")["courses"]}

def build(root=ROOT, out=None):
    validate(root)
    validate_framework(root)
    validate_content(root)
    out = Path(out) if out is not None else root / "dist"
    out.mkdir(parents=True, exist_ok=True)
    for filename in ("index.html", "style.css", "app.js", "state.mjs", "tutor.mjs", "portfolio.mjs", "progression.mjs"):
        shutil.copyfile(root / "platform" / filename, out / filename)
    data = compile_data(root)
    (out / "curriculum.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Built Ultimo {data['version']}: {len(data['courses'])} courses, {len(data['frameworks'])} draft frameworks.")
    return data

if __name__ == "__main__":
    build()

# Interoperability design

Canonical IDs: faculty IDs (PHY), stable course IDs (PHY-101), lesson IDs scoped by course (L01), global competency IDs (PHY-101.L01). Existing INT.learning remains a legacy umbrella competency. Prerequisite edges connect course IDs. Outcomes, evidence, rubric levels and assessment links are separately represented.

The [offline CASE 1.1 adapter](../docs/CASE_EXPORT.md) maps the public faculty/course/competency hierarchy to CFItems under one draft CFDocument. Child-to-parent isChildOf associations preserve hierarchy; prerequisite-to-dependent precedes associations preserve declared prerequisites. Each competency has its seven-level draft rubric without invented numeric scores. Stable UUIDv5 identities preserve canonical IDs in humanCodingScheme; changing text, timestamp or publisher URL does not change UUIDs.

Publisher URLs are explicit configuration and the generated package is labelled offline/unpublished with resolution unchecked. Official schema/internal-link checks do not establish a live CASE service, a target consumer import or certification. See [CASE 1.1](https://www.imsglobal.org/spec/case/v1p1/) for the standard. Existing MIT licensing is preserved; standards documents/schema retain their own terms.

Course delivery remains replaceable: Markdown/LiaScript, Astro or Moodle adapters may consume canonical syllabus records. Do not make LMS completion equivalent to mastery. Keep private learner data separate. No LMS adapter or CASE service is deployed. SCORM remains deferred until there is a concrete LMS requirement.

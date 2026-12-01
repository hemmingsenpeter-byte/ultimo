# Reusable framework library

The compiler derives 536 reusable framework records from the existing authored draft lessons. Canonical lesson Markdown, syllabuses and source maps remain the source of truth; this folder documents their generated representation rather than duplicating teaching material. The library extracts existing authored material; it does not establish independent source or subject approval.

Each record preserves its existing lesson-based `id`, `course`, `title`, `body` and `status`. Rich metadata adds purpose, competency links, source-map provenance, worked and contrasting cases, guided practice, transfer, safety boundaries and text access. See [SCHEMA.md](SCHEMA.md) for field types, extraction and version rules.

The lesson outcome supplies the purpose. Actual guided practice and safety text supply the use/context fields; these are not separately validated claims about when a model succeeds or fails. Model paragraphs are preserved as authored, including caveats. Worked examples and counterexamples remain fictional teaching cases. Nested practice tasks and worked solutions are retained; hidden knowledge-check answer keys are omitted.

`source_ids` contains references actually mapped to lesson claims, while `source_locators` preserves those exact claims, locators, limitations and pending-verification text. Additional syllabus reading candidates do not automatically become supporting citations. A lesson-level reference mapping does not independently validate a framework, every step or its practical effectiveness. All records retain `draft` status and `draft_reference_mapping` evidence strength.

The compiler fails with the lesson ID and missing section or reference problem if a required authored component is absent. It does not manufacture a case, procedure, provenance, source locator or review approval. Human source, subject, safety, cultural, accessibility and learner review remain required under the [review policy](../framework/review-policy.md).

Version hashes identify the generated record's actual content and provenance. They do not invent publication dates, named model authors or revision history. The existing lesson ID remains stable when that content changes. Future model entries should be authored within the existing lesson structure and follow the same evidence and review boundaries; blueprint-only courses do not produce framework records.

# Generated framework record — schema 1.0.0

`tools/build.py` emits one rich record for each authored lesson with a framework. Records live in the public `curriculum.json` `frameworks` array. There is no learner data in this export. Canonical curriculum files and their review statuses are unchanged.

| Field | Type and derivation |
|---|---|
| `id`, `course`, `title`, `body`, `status` | Existing fields. ID is the global lesson key, such as `INT-101.L01`; body is the authored Framework section and status remains `draft`. |
| `competency_ids` | Array containing the lesson's mapped stable competency ID. |
| `purpose` | Exact syllabus lesson outcome. |
| `origin` | `{lesson_key, source_path, source_status}`. The path identifies actual lesson Markdown; status comes from its source map. It does not assert a historical inventor or validated intervention. |
| `source_ids` | Unique mapped reference IDs in first-appearance order; every ID must exist in the public source registry. Additional reading candidates are not inferred as support. |
| `source_locators` | Array of `{source_id, claim, locator, limitations, verification, status, access_date}`. Claim, locator, limitations and verification are copied from the actual draft map; status/access date identify that map. |
| `evidence_strength` | `draft_reference_mapping`. Reference location and authored teaching are not independent verification. |
| `assumptions` | Array preserving the map's original-material disclaimer plus the compiler's explicit draft-extraction context. No unrecorded scientific assumptions are guessed. |
| `when_to_use` | The actual Guided practice subtree, preserving task headings and worked solutions. It describes the authored practice context, not a universal recommendation. |
| `when_not_to_use` | Actual Safety and accessibility text, preserving boundaries, opt-outs and equivalent demonstrations. No separate contraindications are invented. |
| `steps` | Array of verbatim Framework paragraphs in authored order, including model names, explanatory text and caveats. These are text blocks, not necessarily numbered procedural instructions or guarantees. |
| `worked_case` | Worked example body, excluding its nested Contrasting case. |
| `counterexample` | Actual Contrasting case body. |
| `practice`, `transfer` | Actual Guided practice subtree and Independent transfer text. |
| `limitations` | Deduplicated list of source limitations, pending-verification text, original-material context, model caveats and safety text, with an explicit lesson-mapping scope disclaimer. Source-specific attribution is retained in `source_locators`. |
| `accessible_text` | The complete authored textual model body, retaining equivalent textual explanation rather than requiring a diagram. Markdown is preserved for normal rendering. |
| `revision` | `{schema_version, method, source_paths, source_access_date}`. Version is `1.0.0`, method `canonical-source-extraction`; actual lesson/syllabus/map paths and the map's recorded access date identify provenance. The access date is not a model publication/review date. |
| `version` | `sha256:` followed by 64 lowercase hexadecimal characters; content-derived version of this generated record. |

## Extraction and validation

Each required heading must appear exactly once and contain actual text: Framework, Worked example, Contrasting case, Guided practice, Independent transfer, and Safety and accessibility. Practice retains lower-level headings until the next peer heading. Worked example and Contrasting case remain separate. Hidden `<details>` answer-key blocks are withheld using the existing reader convention.

Source maps must name the correct lesson and contain non-empty claims, mapped known references, matching locators, limitations, verification text, original-material context and access date. Missing components fail compilation with the lesson ID. Other curriculum validators continue to check competency linkage and canonical record consistency.

## Version and review semantics

The hash covers every generated record field except `version` itself. Serialisation uses UTF-8 JSON, sorted object keys, compact separators and unescaped Unicode. There is no build timestamp, filesystem-specific absolute path or random value. Changing purpose, model text, cases, practice, safety, mapped sources or their recorded provenance changes the version; unrelated lesson metadata does not. The lesson-based ID stays fixed.

This is content-addressed revision metadata, not a reconstructed revision log. The hash is not a signature or approval. Claim-level independent verification, qualified subject review and real learner/accessibility testing remain pending; generated records cannot promote curriculum review status.

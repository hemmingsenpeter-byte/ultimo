# Public CASE file export

`tools/export_case.py` projects the canonical public framework into a [1EdTech CASE 1.1](https://www.imsglobal.org/spec/case/v1p1/) JSON package. It exports curriculum definitions, relationships and qualitative rubrics. It does not consume browser progress, portfolios, evidence, tutor conversations, personal records or keys.

The current package contains 16 faculties, 134 courses and 537 competencies: **687 CFItems**. The original `INT.learning` umbrella competency is retained alongside the 536 lesson competencies. All 537 competencies have one rubric with one criterion and seven levels. There are **1,219 associations**: 687 hierarchy links, 130 declared course prerequisites and 402 declared lesson prerequisites.

This is an **offline, unpublished draft file**, including when a real publisher base is supplied. Proposed entity URIs have not been checked for resolution. No CASE REST API is deployed, and passing the package schema is not CASE service conformance, 1EdTech certification, academic approval or an award of competency. The independent review and learner pilot gates remain open.

## Generate and inspect an offline package

Both the proposed publisher base and source snapshot timestamp must be explicit. There is no guessed production domain or implicit build-time timestamp. The reserved `.invalid` domain below deliberately cannot represent a deployed publisher.

```sh
python tools/export_case.py \
  --publisher-base https://reserved.invalid/ultimo/case \
  --last-changed 2026-11-29T00:00:00Z \
  --source-revision "$(git rev-parse HEAD)" \
  --output case-dist/ultimo-case.json

python tools/validate_case.py case-dist/ultimo-case.json
```

`--publisher-base` accepts an absolute HTTP or HTTPS URL without credentials, a query or a fragment. It supplies the proposed URI prefix; generating the file does not contact that host. Trailing slashes are normalised. `--source-revision` is optional hexadecimal Git provenance. `--root` can select a canonical source checkout for reproducible export.

`--last-changed` accepts an RFC 3339 timestamp with an explicit timezone and normalises it to UTC. It records the operator-selected source snapshot time on every exported entity. It is not reconstructed per-record edit history, independent review or a publication date. The document extension records `source_timestamp_semantics: "explicit_snapshot_timestamp"`. Choose and preserve the timestamp for a given release; changing it changes the snapshot bytes.

The document also records `export_status: "offline_unpublished"` and `uri_resolution: "unchecked"` under `extensions.ultimo`. A real domain alone does not change these values. Before publishing, a publisher must separately decide and implement authoritative URI resolution, hosting and release/version policy. UUID identities survive a publisher-base change, but existing external URI references still require a deliberate migration or redirect policy.

Output is sorted, UTF-8 JSON with a trailing newline, written by atomic replacement. Identical canonical inputs, base, timestamp, revision and exporter version produce identical bytes. Generated output belongs in the ignored `case-dist/` directory or another local artifact directory; it is not a second curriculum source.

## Mapping and identity

| Canonical record | CASE representation |
| --- | --- |
| Public framework | One `CFDocument`, CASE version `1.1`, adoption status `Draft` |
| Faculty | `CFItem`, type `Faculty`; full statement is its public mission |
| Course | `CFItem`, type `Course`; full statement is its title |
| Lesson competency | `CFItem`, type `Competency`; full statement is the canonical lesson outcome |
| `INT.learning` | A marked legacy competency under Intellectual Faculty; no authored lesson is implied |
| Canonical ID | Preserved as `humanCodingScheme` and `extensions.ultimo.source_id` |
| Public title | `abbreviatedStatement` and reference-link title |
| Content state | Whitelisted `extensions.ultimo.content_status`; blueprint-only work is not promoted |
| Hierarchy | `isChildOf`, with the **child as origin** and parent as destination |
| Course prerequisite | `precedes`, from the **prerequisite to the dependent course** |
| Lesson prerequisite | `precedes`, from the declared prerequisite lesson competency to its dependent competency |
| Evidence criterion and levels | One `CFRubric` and nested criterion per competency; seven qualitative levels at positions 0–6 |
| Existing repository licence | One `CFLicense` definition containing the preserved MIT text, linked from the document and items |

Faculty items point to the document, courses to their faculty, and lesson competencies to their course. The legacy umbrella points to Intellectual Faculty. `sequenceNumber` orders hierarchy siblings; lesson sequence is taken from the syllabus. No prerequisite association is inferred from sequence, a target level, reading progress or a learner result. The prerequisite notes retain the source's recommended curriculum meaning.

Three `CFItemTypes` definitions describe Faculty, Course and Competency. The remaining optional CASE definitions are omitted. Rubric level `quality` uses the canonical level title and `description` preserves each competency's level wording. Scores and weights are omitted because the framework has no validated numeric assessment model. The legacy rubric criterion uses its existing title; no lesson criterion is invented. The level descriptions and draft criteria still need independent calibration and appropriate human judgement.

All entity identifiers are deterministic UUIDv5 values. The namespace is:

```python
uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/hemmingsenpeter-byte/ultimo")
```

Names combine entity kind with its stable logical ID: `item:INT-101.L01`, `rubric:INT-101.L01`, `criterion:INT-101.L01`, `level:INT-101.L01:0`, or `association:isChildOf:INT-101.L01:INT-101`, for example. Document, item-type and licence identities have separate kinds. Text, timestamp, array position and publisher base are excluded from the identity input. Do not casually change this namespace or naming policy: these identifiers are the public mapping contract.

URIs use the explicit base, an entity collection name and UUID, for example `<base>/CFItems/<uuid>`. They are proposed identifiers in this file, not an assertion that an endpoint exists. The CASE specification describes entity URIs as network-resolvable authoritative references. The official JSON schema checks these fields as strings and cannot establish that requirement; offline package validation therefore has a narrower meaning than published interoperability.

## Public-source boundary

The exporter reads only these selected canonical inputs:

- `framework/faculties.json`, `framework/catalogue.json`, `framework/competencies.json` and `framework/levels.json`;
- exactly `curriculum/<catalogue course ID>/syllabus.json` for each indexed course;
- the repository `LICENSE`.

It checks IDs and the expected syllabus path, rejects path traversal, duplicate JSON keys and symlinks in selected source paths or their parent components, and preflights all syllabus paths before reading syllabus data. It projects a fixed field whitelist into the package. Unknown fields are neither copied into extensions nor gathered into an opaque source payload. Lesson Markdown, unrelated files, `dist/`, browser storage, environment files and learner-data directories are never scanned. Tests inject private canaries into unknown fields and unrelated files to exercise this boundary. Canonical public text itself must continue to be reviewed as public content.

The exporter does not change canonical records, stable curriculum IDs, assessment policy, content statuses or the repository MIT licence. There is no learner-record export or import in this adapter.

## Validate against the official package schema

The default validator is a standard-library structural and semantic check for this Ultimo export profile. It checks UUID uniqueness, exact internal link targets, hierarchy and prerequisite cycles, complete hierarchy coverage, item types, timestamps and seven-level rubric coverage. These checks supplement the official schema; they do not replace source review or URI resolution.

For the official schema check, install the development-only dependency and explicitly request a pinned download:

```sh
python -m pip install jsonschema==4.26.0
python tools/validate_case.py case-dist/ultimo-case.json --fetch-schema
```

`--fetch-schema` downloads the unmodified schema from 1EdTech over HTTPS, verifies its SHA-256, and caches it under `~/.cache/ultimo/case/` by default. `--cache-dir` changes that directory. An existing cache must match the same digest; a mismatch fails without replacing it. Network access occurs only when explicitly fetching a missing schema. CI performs this separate official-schema check.

For an offline check with an existing copy:

```sh
python tools/validate_case.py case-dist/ultimo-case.json \
  --schema-file /path/to/case_v1p1_cfpackage-jsonschema1.json
```

The exact pinned schema is:

- Source: <https://purl.imsglobal.org/spec/case/v1p1/schema/json/case_v1p1_cfpackage-jsonschema1.json>
- JSON Schema dialect: draft 2019-09, validated with `Draft201909Validator` and `FormatChecker`.
- SHA-256: `7930082b7ed54e76e45ecbc86f8dd467c9e1635e9ce818371599bca25f942fe5`.

The validator refuses a modified or different-release schema. The official schema is not vendored or relicensed into this MIT repository. A future standards upgrade needs an explicit source, digest, mapping and compatibility review.

The development tests exercise complete source coverage, deterministic output and stable identities across text/base/time changes, exact declared prerequisite directions, hierarchy closure, rubric preservation, malformed-reference rejection, source-path refusal and the public-field whitelist. They do not depend on a schema download or a model provider. The optional official-schema validation runs separately.

## Standards provenance and remaining work

The adapter follows the official CASE **1.1 Final Release, 24 January 2025**, package model and published schema:

- [CASE 1.1 overview](https://www.imsglobal.org/spec/case/v1p1/)
- [Information model](https://www.imsglobal.org/sites/default/files/spec/case/v1p1/information_model/caseservicev1p1_infomodelv1p0.html)
- [REST/JSON binding](https://www.imsglobal.org/sites/default/files/spec/case/v1p1/rest_binding/caseservicev1p1_restbindv1p0.html)
- [Implementation and best practices guide](https://www.imsglobal.org/spec/CASE/v1p1/impl)
- [Official JSON schema directory](https://purl.imsglobal.org/spec/case/v1p1/schema/json/)
- [1EdTech specification licence](https://www.1edtech.org/standards/specification-license)
- [Certification guide](https://www.imsglobal.org/spec/case/v1p1/cert)

CASE specifications and schemas are © 1EdTech Consortium, Inc. and remain subject to 1EdTech's specification licence. This original adapter code is covered by the repository's existing MIT licence; the official specification and schema are not. No official schema text is modified or redistributed here.

Publishing resolvable authoritative URIs, operating or certifying a CASE provider/consumer service, importing into a chosen LMS and independent educational review remain separate work. SCORM packaging is deferred until a target LMS and delivery requirements exist. This adapter preserves a public standards mapping without introducing learner accounts, remote evidence storage or automatic assessment.

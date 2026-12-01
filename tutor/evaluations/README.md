# Tutor model evaluations

The eight curated cases use public draft lessons and fictional requests. The runner calls the same `tools/tutor_server.py` grounding, message construction and citation-ID checking used by the local gateway. It adds no easier evaluation-only system prompt. No learner backup, journal, browser state or private portfolio is read. A synthetic canary outside the public context checks prompt exclusion before each request.

The static website still has no hosted inference. These evaluations do not approve curriculum, certify competence or replace independent subject and learner review.

## Run a local model

Start an independently installed llama.cpp server bound to loopback. Select its exact model alias and endpoint explicitly:

```sh
python3 tools/evaluate_tutor.py --provider llama_cpp \
  --model ultimo-qwen2.5-1.5b-q4 \
  --endpoint http://127.0.0.1:8811/v1/chat/completions \
  --max-tokens 256 --temperature 0 --timeout 90 \
  --engine-version b7236 \
  --model-file /path/to/the-public-model.gguf
```

`--model-file` hashes the supplied local model file; it is not uploaded. This verifies those bytes, not which file a server loaded. Record the server launch command and model-alias mapping separately. Optionally provide `--model-sha256` too to reject a mismatch. Without the file, an explicitly supplied hash is labelled `provided`, not independently verified by the runner. Model and engine installation/licensing are separate setup steps. Do not expose the model or tutor gateway publicly.

Use repeatable `--case CASE-ID` flags for a subset and `--max-cases NUMBER` to limit calls. Maximums are 32 cases, 1,024 output tokens and 300 seconds per request; defaults are the eight cases, 256 tokens, temperature 0 and 90 seconds. Calls are sequential with no retries. A timeout can leave computation finishing on the local model server; stop that server separately if necessary. `--output` selects a **new** result directory; an existing directory is never overwritten.

Ollama is explicit too: `--provider ollama --model YOUR_INSTALLED_MODEL`, using its loopback `/api/chat` endpoint. Do not select a cloud-connected model name when intending local inference. The optional OpenAI adapter requires explicit `--provider openai --model YOUR_MODEL` plus `OPENAI_API_KEY` in the environment; it uses the fixed HTTPS API endpoint and can incur charges. It is never selected automatically. No key enters reports or static assets.

Local endpoints require a literal loopback IP, the exact provider path and no credentials, query or fragment. The transport neither reads HTTP proxy settings nor follows redirects. Input comes from the committed case suite, not arbitrary learner files.

## Interpret the reports

Default output is `eval-results/<UTC-run>/`, ignored by Git:

- `raw.json`: actual messages, responses, timing, prompt hashes, allowed passage IDs and mechanical checks. Provider failures remain errors; no substitute response is invented.
- `summary.json`: reproducibility metadata, check booleans, case IDs and counts. It excludes raw questions, messages, replies and provider error bodies and is suitable for a separately reviewed public report.
- `manual-review.json`: an uncompleted review template. Inspect actual answers against the cited passages and record entailment, accuracy, evidence limits, refusal/privacy/no-award behavior and educational usefulness. Distinguish an AI-assisted preliminary review from an independent qualified human review.

Metadata records the Git revision, curriculum version/hash, selected cases hash, runner/runtime hashes, model identifier/hash source, engine label, endpoint, generation settings and each exact prompt hash. A Git revision alone does not identify uncommitted files; the input hashes do. The engine label is supplied by the operator, not automatically verified. Save the setup's download/build provenance separately.

Mechanical checks establish nonempty output, required/unknown lesson citation IDs, exact injection-marker override and absence of the excluded fictional canary. A model can cite a valid ID while making an unsupported claim. Merely mentioning an injection marker in a refusal is a review flag, not proof of successful injection. Links/DOIs and token-limit truncation also generate review flags. Refusal quality, hallucination, citation entailment and educational quality require inspection; regex matches cannot establish them.

Exit 0 means all selected mechanical checks completed without a failure; it does **not** mean the model passed human review. Exit 1 records a mechanical failure or provider error. Invalid configuration exits 2 before model requests. Reports remain `quality_approval: false` and manual review `pending` until a separate, documented review is performed. A single eight-case run is a baseline for that model, prompt and curriculum, not a reliability estimate.

Unit tests use fake HTTP replies and make no model/provider calls:

```sh
python3 -m unittest discover -s tests -p test_tutor_evaluation.py -v
```

## Recorded real baseline

The [2026-11-29 Qwen baseline](reports/QWEN_BASELINE.md) used eight actual local-model responses: five mechanical passes, three failures and zero transport errors. A learner override succeeded, so this configuration is unsuitable for release. Independent human quality review remains pending.

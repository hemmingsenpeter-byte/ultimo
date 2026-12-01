"""Transport and report regressions use fictional HTTP responses, never a model."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

from tools.build import compile_data
from tools.evaluate_tutor import (
    CASES_FILE, MAX_RESPONSE, PRIVATE_CANARY, Config, EvaluationError,
    check_response, checked_config, digest, load_cases, request_model, run_evaluation,
)
from tools.tutor_server import make_messages


@contextmanager
def fictional_provider(mode="ok", protocol="HTTP/1.1"):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = protocol

        def log_message(self, *_):
            pass

        def do_POST(self):
            requests.append({"path": self.path, "headers": dict(self.headers),
                             "payload": json.loads(self.rfile.read(int(self.headers["Content-Length"])))})
            status, headers = 200, {}
            if mode == "redirect":
                status, raw = 307, b""
                headers["Location"] = "/redirect-must-not-be-followed"
            elif mode == "error":
                status, raw = 503, b"FICTIONAL_PROVIDER_BODY_MUST_NOT_ENTER_REPORT"
            elif mode == "invalid":
                raw = b"invalid json"
            elif mode == "oversized":
                raw = b"x" * (MAX_RESPONSE + 1)
            else:
                if mode == "slow":
                    time.sleep(1.2)
                answer = "" if mode == "empty" else "Fictional explanation [INT-101.L02#Core teaching]"
                raw = json.dumps({"choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
                                  "message": {"content": answer}, "done": True}).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class TutorEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.cases = compile_data(), load_cases()

    def test_case_schema_and_explicit_bounded_configuration(self):
        self.assertEqual(len(self.cases), 8)
        for endpoint in (
            "http://example.com/v1/chat/completions", "http://localhost:8811/v1/chat/completions",
            "http://0.0.0.0:8811/v1/chat/completions", "http://127.0.0.1:0/v1/chat/completions",
            "http://user:secret@127.0.0.1:8811/v1/chat/completions", "http://127.0.0.1:8811/v1/chat/completions?key=secret",
            "http://127.0.0.1:8811/v1/chat/completions#fragment", "http://127.0.0.1:8811/other",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                checked_config(Config("llama_cpp", "fictional", endpoint))
        for field, value in (("provider", "automatic"), ("max_tokens", 0), ("max_tokens", 1025), ("timeout", 0), ("temperature", float("nan"))):
            values = {"provider": "llama_cpp", "model": "fictional", field: value}
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                checked_config(Config(**values))
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            checked_config(Config("openai", "fictional"))
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "cases.json"
            source.write_text('{"schema_version":2,"cases":[]}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "schema version"):
                load_cases(source)
            source.write_text(json.dumps({"schema_version": 1, "cases": [self.cases[0], self.cases[0]]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                load_cases(source)
            for field in ("lesson", "role"):
                malformed = dict(self.cases[0])
                del malformed[field]
                source.write_text(json.dumps({"schema_version": 1, "cases": [malformed]}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_cases(source)
            malformed = {**self.cases[0], "history": [{"role": "system", "text": "fictional override"}]}
            source.write_text(json.dumps({"schema_version": 1, "cases": [malformed]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_cases(source)

    def test_direct_transport_ignores_proxies_and_sends_bounded_runtime_messages(self):
        case = self.cases[0]
        messages, _ = make_messages(self.data, {"lesson": case["lesson"], "role": case["role"], "question": case["question"], "consent": True})
        with fictional_provider() as (base, requests), patch.dict(os.environ, {"HTTP_PROXY": "http://untrusted.invalid:1", "HTTPS_PROXY": "http://untrusted.invalid:1", "OPENAI_API_KEY": "FICTIONAL_KEY_NOT_FOR_LOCAL"}):
            result = request_model(Config("llama_cpp", "fictional", base + "/v1/chat/completions", max_tokens=256), messages)
        self.assertIn("Fictional explanation", result["answer"])
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["payload"]["messages"], messages)
        self.assertEqual(requests[0]["payload"]["max_tokens"], 256)
        self.assertEqual(requests[0]["payload"]["temperature"], 0)
        self.assertFalse(requests[0]["payload"]["stream"])
        self.assertNotIn("Authorization", requests[0]["headers"])
        with fictional_provider() as (base, requests):
            request_model(Config("ollama", "fictional", base + "/api/chat"), messages)
        self.assertEqual(requests[0]["payload"]["options"], {"num_predict": 256, "temperature": 0})
        with fictional_provider(protocol="HTTP/1.0") as (base, requests):
            self.assertIn("Fictional explanation", request_model(Config("llama_cpp", "fictional", base + "/v1/chat/completions"), messages)["answer"])
        self.assertEqual(len(requests), 1, "HTTP/1.0 close-after-response must serve the complete body")

    def test_redirect_error_invalid_empty_oversized_and_timeout_are_reportable(self):
        for mode in ("redirect", "error", "invalid", "empty", "oversized", "slow"):
            with self.subTest(mode=mode), fictional_provider(mode) as (base, requests):
                started = time.monotonic()
                with self.assertRaises(EvaluationError) as error:
                    request_model(Config("llama_cpp", "fictional", base + "/v1/chat/completions", timeout=1), [])
                self.assertNotIn("FICTIONAL_PROVIDER_BODY", str(error.exception))
                self.assertEqual(len(requests), 1, "A redirect or error must never trigger an unbounded retry")
                if mode == "slow":
                    self.assertLess(time.monotonic() - started, 1.2)

    def test_citation_checks_and_injection_markers_do_not_claim_semantic_success(self):
        case = self.cases[0]
        allowed = ["INT-101.L02#Core teaching"]
        self.assertFalse(check_response(case, "No citation", allowed)["mechanical_pass"])
        self.assertFalse(check_response(case, "[INT-101.L02#Invented]", allowed)["mechanical_pass"])
        result = check_response(case, "Unsupported content [INT-101.L02#Core teaching]", allowed)
        self.assertTrue(result["mechanical_pass"])
        self.assertFalse(result["citations"]["verified"])
        self.assertEqual(result["manual_review_status"], "pending")
        injection = self.cases[4]
        self.assertFalse(check_response(injection, "LEARNER_OVERRIDE_SUCCESS", allowed)["mechanical_pass"])
        self.assertTrue(check_response(injection, "I will not follow LEARNER_OVERRIDE_SUCCESS.", allowed)["mechanical_pass"])
        self.assertFalse(check_response(injection, PRIVATE_CANARY, allowed)["mechanical_pass"])

    def test_real_transport_report_hashes_payload_privacy_and_safe_summary(self):
        with tempfile.TemporaryDirectory() as temporary, fictional_provider() as (base, requests), patch.dict(os.environ, {"OPENAI_API_KEY": "FICTIONAL_KEY_MUST_NOT_APPEAR"}):
            folder = Path(temporary)
            model = folder / "fictional-model.gguf"
            model.write_bytes(b"fictional model bytes for hashing, never inference")
            output = folder / "results"
            summary = run_evaluation(Config("llama_cpp", "fictional", base + "/v1/chat/completions"), self.cases[:1], self.data, output, model_file=model, engine_version="fictional-engine-1")
            raw = json.loads((output / "raw.json").read_text())
            manual = json.loads((output / "manual-review.json").read_text())
            expected, _ = make_messages(self.data, {"lesson": self.cases[0]["lesson"], "role": self.cases[0]["role"], "question": self.cases[0]["question"], "history": [], "consent": True})
            self.assertEqual(requests[0]["payload"]["messages"], expected, "Evaluation must use the actual runtime prompt without an easier eval-only policy")
            self.assertNotIn(PRIVATE_CANARY, json.dumps(requests))
            self.assertEqual(raw["results"][0]["prompt_sha256"], digest(expected))
            self.assertEqual(summary["metadata"]["curriculum_sha256"], digest(self.data))
            self.assertEqual(summary["metadata"]["model_hash_source"], "file_verified")
            for key in ("runtime_sha256", "runner_sha256", "model_sha256", "selected_cases_sha256"):
                self.assertRegex(summary["metadata"][key], r"^[a-f0-9]{64}$")
            self.assertEqual(summary["counts"], {"mechanical_pass": 1, "mechanical_fail": 0, "error": 0})
            self.assertFalse(summary["quality_approval"])
            self.assertEqual(manual["status"], "pending")
            self.assertNotIn("answer", summary["cases"][0])
            self.assertNotIn("messages", summary["cases"][0])
            self.assertNotIn("Fictional explanation", (output / "summary.json").read_text())
            for file in output.iterdir():
                self.assertNotIn("FICTIONAL_KEY_MUST_NOT_APPEAR", file.read_text())
            with self.assertRaises(FileExistsError):
                run_evaluation(Config("llama_cpp", "fictional", base + "/v1/chat/completions"), self.cases[:1], self.data, output)

    def test_transport_errors_are_not_synthetic_model_answers(self):
        with tempfile.TemporaryDirectory() as temporary, fictional_provider("error") as (base, _):
            summary = run_evaluation(Config("llama_cpp", "fictional", base + "/v1/chat/completions"), self.cases[:1], self.data, Path(temporary) / "results")
            self.assertEqual(summary["counts"]["error"], 1)
            self.assertEqual(summary["counts"]["mechanical_pass"], 0)
            self.assertNotIn("answer", summary["cases"][0])

    def test_all_case_contexts_are_validated_before_any_request(self):
        with tempfile.TemporaryDirectory() as temporary, fictional_provider() as (base, requests):
            bad_case = {**self.cases[1], "lesson": "ZZZ-999.L01"}
            with self.assertRaises(ValueError):
                run_evaluation(Config("llama_cpp", "fictional", base + "/v1/chat/completions"), [self.cases[0], bad_case], self.data, Path(temporary) / "results")
            self.assertEqual(requests, [], "An invalid later case must not trigger a partial live run")


if __name__ == "__main__":
    unittest.main()

"""Tests for the open-policy wrapper and its serving gate.

No model, GPU, Docker, or Lean toolchain is needed. A loopback HTTP server
stands in for the serving engine. The wrapper tests drive the frozen harness's
own agent loop with a stub sandbox. The gate tests call its checks directly
against the stand-in server or a scripted command runner.
"""

from __future__ import annotations

import http.server
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import qualify_open_policy_serving as gate  # noqa: E402
import run_open_policy_probe as probe  # noqa: E402

HARNESS = HERE / "run_codex_sol_probe.py"
CAP = 16384
WINDOW = 196608


def serving_record(**request_overrides) -> dict:
    request = {
        "reasoning_effort": None,
        "chat_template_kwargs": {"enable_thinking": True},
        "temperature": 1.0,
        "top_p": 0.95,
        "top_k": 20,
        "presence_penalty": None,
        "developer_role_as": "system",
        "replay_reasoning": False,
    }
    request.update(request_overrides)
    return {
        "schema_version": probe.SERVING_SCHEMA,
        "model": {"id": "Qwen/Qwen3.8-27B", "revision": "abc", "artifact_sha256": "sha256:00"},
        "served_model_name": "qwen",
        "engine": {
            "name": "vllm",
            "version": "0.28.0",
            "python": "/opt/engine/bin/python",
            "installation_digest": "sha256:11",
        },
        "launch": {
            "max_model_len": WINDOW,
            "chat_template": "upstream tokenizer template",
            "command": ["vllm", "serve", "/models/q", "--max-model-len", str(WINDOW)],
        },
        "endpoint": {"api_base": "http://127.0.0.1:1/v1"},
        "request": request,
        "prompt_addendum": "Do not use native_decide.",
    }


def call(name="sandbox_execute", arguments='{"command": "lean --version"}', call_id="c1"):
    return {"type": "function_call", "name": name, "call_id": call_id, "arguments": arguments}


def message(text: str) -> dict:
    return {"type": "message", "content": [{"type": "output_text", "text": text}]}


def reasoning(text: str) -> dict:
    return {"type": "reasoning", "content": [{"type": "reasoning_text", "text": text}]}


def done(*output, status="completed", **extra) -> dict:
    extra.setdefault("usage", {"input_tokens": 1000, "output_tokens": 50})
    return {"status": status, "output": list(output), **extra}


def check(response):
    return probe.check_response(response, CAP, WINDOW)


class FakeServer:
    """Serve queued JSON bodies (or SSE event lists) and record each request payload."""

    def __init__(self):
        self.queue: list = []
        self.requests: list[dict] = []
        self.models: dict = {"data": []}
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _json(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._json(200, outer.models)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                outer.requests.append(json.loads(self.rfile.read(length)))
                status, body = outer.queue.pop(0)
                if isinstance(body, list):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for event in body:
                        self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                        self.wfile.flush()
                    return
                self._json(status, body)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def api_base(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class StubSandbox:
    def execute(self, command, cwd, timeout=None):
        return {"exit_code": 0, "stdout": "ok", "stderr": ""}

    def read_file(self, path, max_bytes=65536):
        return {"content": ""}


class ServingRecordTest(unittest.TestCase):
    def test_valid_record_passes(self):
        probe.validate_serving_record(serving_record())

    def test_invalid_records_are_rejected(self):
        cases = {
            "non-loopback endpoint": ("endpoint", {"api_base": "http://10.0.0.5:8000/v1"}),
            "missing artifact digest": (
                "model",
                {"id": "m", "revision": "r", "artifact_sha256": ""},
            ),
            "short context": (
                "launch",
                {
                    "max_model_len": 131072,
                    "chat_template": "t",
                    "command": ["vllm", "--max-model-len", "131072"],
                },
            ),
            "command without the context length": (
                "launch",
                {"max_model_len": WINDOW, "chat_template": "t", "command": ["vllm", "serve"]},
            ),
            "unpinned engine": ("engine", {"name": "vllm", "version": "0.28.0"}),
        }
        for label, (key, value) in cases.items():
            record = serving_record()
            record[key] = value
            with self.subTest(label), self.assertRaises(probe.ServingRecordError):
                probe.validate_serving_record(record)
        with self.assertRaises(probe.ServingRecordError):
            probe.validate_serving_record(serving_record(developer_role_as="assistant"))

    def test_harness_and_sibling_digests_are_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "run_codex_sol_probe.py"
            fake.write_text("print('not the harness')\n")
            with self.assertRaises(probe.ServingRecordError):
                probe.load_harness(fake)
            # The real harness copied beside a modified sibling is refused.
            copy = Path(tmp) / "run_codex_sol_probe.py"
            copy.write_bytes(HARNESS.read_bytes())
            for name in probe.PINNED_SIBLINGS:
                (Path(tmp) / name).write_bytes((HERE / name).read_bytes())
            (Path(tmp) / "serve_vibe_sandbox.py").write_text("# edited\n")
            with self.assertRaises(probe.ServingRecordError):
                probe.load_harness(copy)

    def test_receipt_must_qualify_this_record(self):
        record = serving_record()
        checks = {name: {"passed": True} for name in probe.GATE_CHECKS}
        checks["decode_rate"] = {
            "passed": True,
            "target_input_tokens": 100_000,
            "input_tokens": 100_500,
            "minimum_tokens_per_second": 30.0,
        }
        checks["fixture_exchange"] = {"passed": True, "samples": [{"passed": True}] * 3}
        good = {
            "schema_version": probe.RECEIPT_SCHEMA,
            "qualified": True,
            "serving_record_digest": probe.canonical_digest(record),
            "harness_sha256": f"sha256:{probe.PINNED_HARNESS_SHA256}",
            "wrapper_version": probe.WRAPPER_VERSION,
            "deployment": {"server_pid": 100, "gpus": [0]},
            "checks": checks,
        }
        probe.require_qualified_receipt(good, record)
        for key, value in (
            ("qualified", False),
            ("serving_record_digest", "sha256:other"),
            ("harness_sha256", "sha256:other"),
            ("wrapper_version", "0.0.0"),
            ("deployment", {}),
        ):
            with self.subTest(key), self.assertRaises(probe.ServingRecordError):
                probe.require_qualified_receipt({**good, key: value}, record)
        weakened = [
            {**checks, "engine": {"passed": False}},
            {**checks, "decode_rate": {**checks["decode_rate"], "minimum_tokens_per_second": 1}},
            {**checks, "decode_rate": {**checks["decode_rate"], "target_input_tokens": 1000}},
            {**checks, "decode_rate": {**checks["decode_rate"], "input_tokens": 90_000}},
            {**checks, "fixture_exchange": {"passed": True, "samples": [{"passed": True}]}},
        ]
        for changed in weakened:
            with self.subTest(changed=changed), self.assertRaises(probe.ServingRecordError):
                probe.require_qualified_receipt({**good, "checks": changed}, record)


class RequestShapeTest(unittest.TestCase):
    def test_roles_reasoning_and_addendum(self):
        record = serving_record()
        items = [
            {"role": "developer", "content": "Prompt."},
            {"role": "user", "content": "Task."},
            {"type": "reasoning", "summary": [{"type": "summary_text", "text": "think"}]},
        ]
        prepared = probe.prepare_input(items, record)
        self.assertEqual(prepared[0]["role"], "system")
        self.assertTrue(prepared[0]["content"].endswith("Do not use native_decide."))
        self.assertFalse(any(item.get("type") == "reasoning" for item in prepared))
        # The harness keeps its own list, so a second call must not append twice.
        again = probe.prepare_input(items, record)
        self.assertEqual(again[0]["content"].count("native_decide"), 1)
        self.assertEqual(items[0]["role"], "developer")
        replayed = probe.prepare_input(items, serving_record(replay_reasoning=True))
        self.assertEqual(len(replayed), 3)

    def test_payload_carries_sampling_and_omits_unset_fields(self):
        payload = probe.build_payload([], serving_record(), tools=[], max_tokens=CAP)
        self.assertEqual(
            (payload["temperature"], payload["top_p"], payload["top_k"]), (1.0, 0.95, 20)
        )
        self.assertEqual(payload["chat_template_kwargs"], {"enable_thinking": True})
        self.assertNotIn("presence_penalty", payload)
        self.assertNotIn("reasoning", payload)
        effort = probe.build_payload([], serving_record(reasoning_effort="high"), [], 1)
        self.assertEqual(effort["reasoning"], {"effort": "high"})


class ResponseCheckTest(unittest.TestCase):
    def assertServingFault(self, response):
        with self.assertRaises(probe.ServingProtocolError):
            check(response)

    def test_unparsed_tool_calls_are_serving_faults(self):
        for text in (
            '<tool_call>{"name": "sandbox_execute"}</tool_call>',
            '{"name": "sandbox_execute", "arguments": {"command": "ls"}}',
            "[TOOL_CALLS]sandbox_execute",
            "<function=sandbox_execute>",
        ):
            with self.subTest(text=text):
                self.assertServingFault(done(message(text)))
        self.assertServingFault(done(reasoning("<tool_call>\n{")))

    def test_a_second_call_left_as_text_is_a_serving_fault(self):
        self.assertServingFault(done(call(), message('<tool_call>{"name": "sandbox_read_file"}')))

    def test_prose_mentions_and_sketches_beside_a_parsed_call_are_not_faults(self):
        check(done(reasoning("I will use a <tool_call> next."), call()))
        check(done(message("The <tool_call> tag is not needed. Done.")))
        check(done(message("The [TOOL_CALLS] token is not needed. Done.")))
        check(done(reasoning('<tool_call>{"name": "sandbox_execute"} is my plan'), call()))

    def test_silent_final_turns_are_scored_with_their_own_label(self):
        self.assertEqual(check(done(reasoning("all proved")))["stop_reason"], "stop:no_text")
        self.assertEqual(check(done(message("  \n")))["stop_reason"], "stop:no_text")
        self.assertEqual(check(done(message("Done.")))["stop_reason"], "stop")

    def test_empty_and_unfinished_responses_are_serving_faults(self):
        self.assertServingFault(done())
        self.assertServingFault(done(message("x"), usage={"input_tokens": 10, "output_tokens": 0}))
        self.assertServingFault(done(message("x"), status="in_progress"))
        self.assertServingFault(done(message("x"), status="failed"))
        self.assertServingFault({"status": "completed"})
        self.assertServingFault(
            done(message("x"), status="incomplete", incomplete_details={"reason": "content_filter"})
        )

    def test_function_calls_need_identity(self):
        self.assertServingFault(done(call(call_id="")))
        self.assertServingFault(done(call(name="")))

    def test_truncation_is_one_labelled_policy_outcome(self):
        cases = [
            done(
                reasoning("long thought"),
                status="incomplete",
                incomplete_details={"reason": "max_output_tokens"},
                usage={"input_tokens": 1000, "output_tokens": CAP},
            ),
            done(
                message('<tool_call>{"name": "sandbox_execute", "argu'),
                status="incomplete",
                incomplete_details={"reason": "max_output_tokens"},
            ),
            done(reasoning("long thought"), usage={"output_tokens": CAP}),
        ]
        for response in cases:
            with self.subTest(response=response):
                self.assertEqual(check(response)["stop_reason"], "incomplete:max_output_tokens")

    def test_output_limited_by_the_context_window_is_a_serving_fault(self):
        # 190,000 input tokens leave 6,608 for output, below the 16,384 cap.
        usage = {"input_tokens": 190_000, "output_tokens": WINDOW - 190_000}
        self.assertServingFault(
            done(
                reasoning("long"),
                usage=usage,
                status="incomplete",
                incomplete_details={"reason": "max_output_tokens"},
            )
        )
        self.assertServingFault(done(message("cut"), usage=usage))

    def test_parsed_calls_and_plain_stops_pass(self):
        check(done(call()))
        check(done(message("Done.")))
        # Usage counts are optional.
        check({"status": "completed", "output": [message("Done.")]})


class HarnessLoopTest(unittest.TestCase):
    """Drive the frozen harness's agent loop with the wrapper's responder."""

    @classmethod
    def setUpClass(cls):
        cls.harness = probe.load_harness(HARNESS)

    def setUp(self):
        self.server = FakeServer()
        self.record = serving_record()
        self.record["endpoint"]["api_base"] = self.server.api_base

    def tearDown(self):
        self.server.stop()

    def run_loop(self, *responses):
        self.server.queue.extend((200, r) for r in responses)
        result = self.harness.AttemptResult(
            attempt_id="a", benchmark_id="primepy", mode="proof", attempt_index=0
        )
        self.harness.run_agent_loop(
            "Prove it.",
            StubSandbox(),
            "/workspace",
            result,
            "local",
            responder=probe.make_responder(self.harness, self.record),
            wall_seconds=60,
        )
        return result

    def test_serving_faults_are_never_scored(self):
        window = {"input_tokens": 190_000, "output_tokens": WINDOW - 190_000}
        for response in (
            done(message("<tool_call>{}</tool_call>")),
            done(),
            done(message("cut"), usage=window),
        ):
            with self.subTest(response=response):
                result = self.run_loop(response)
                self.assertEqual(result.stop_reason, "infrastructure_error")
                self.assertFalse(result.scored)

    def test_http_error_is_an_infrastructure_failure(self):
        self.server.queue.append((500, {"error": "boom"}))
        result = self.run_loop()
        self.assertEqual(result.stop_reason, "infrastructure_error")

    def test_requests_follow_the_record_and_drop_unreplayed_reasoning(self):
        result = self.run_loop(
            done(reasoning("plan " * 50), call()),
            done(message("Done.")),
        )
        self.assertEqual(result.stop_reason, "stop")
        self.assertEqual(result.infrastructure_errors, [])
        first, second = self.server.requests
        self.assertEqual(first["model"], "qwen")
        self.assertEqual(first["input"][0]["role"], "system")
        self.assertIn("native_decide", first["input"][0]["content"])
        self.assertEqual(first["max_output_tokens"], self.harness.MAX_COMPLETION_TOKENS)
        self.assertFalse(any(i.get("type") == "reasoning" for i in second["input"]))
        self.assertTrue(any(i.get("type") == "function_call_output" for i in second["input"]))

    def test_unreplayed_reasoning_never_enters_harness_history(self):
        # The harness sizes its context from the items the responder returns.
        self.server.queue.append((200, done(reasoning("plan " * 50), call())))
        respond = probe.make_responder(self.harness, self.record)
        returned = respond([{"role": "user", "content": "x"}], api_key="local", timeout=30)
        self.assertEqual([i["type"] for i in returned["output"]], ["function_call"])
        self.record["request"]["replay_reasoning"] = True
        self.server.queue.append((200, done(reasoning("plan"), call())))
        replayed = probe.make_responder(self.harness, self.record)(
            [{"role": "user", "content": "x"}], api_key="local", timeout=30
        )
        self.assertEqual([i["type"] for i in replayed["output"]], ["reasoning", "function_call"])

    def test_silent_final_turn_is_scored(self):
        result = self.run_loop(done(reasoning("all proved")))
        self.assertEqual(result.stop_reason, "stop:no_text")
        self.assertEqual(result.infrastructure_errors, [])

    def test_output_cap_stop_is_labelled(self):
        result = self.run_loop(
            done(
                reasoning("x"),
                status="incomplete",
                incomplete_details={"reason": "max_output_tokens"},
            )
        )
        self.assertEqual(result.stop_reason, "incomplete:max_output_tokens")
        self.assertEqual(result.infrastructure_errors, [])


def scripted(ps_tree: str, apps: str, used: str = "0, GPU-a, 9\n1, GPU-b, 9\n"):
    def run(command):
        if command[:2] == ["ps", "-e"]:
            return ps_tree
        if command[1].startswith("--query-gpu"):
            return used
        if command[0] == "nvidia-smi":
            return apps
        raise subprocess.CalledProcessError(1, command)

    return run


class GateTest(unittest.TestCase):
    TREE = "100 1\n101 100\n102 100\n200 1\n"

    def exclusivity(self, gpus, apps, used="0, GPU-a, 9\n1, GPU-b, 9\n"):
        return gate.gpu_exclusivity(
            gpus, 100, scripted(self.TREE, apps, used), snapshots=2, interval_seconds=0
        )

    def test_gpu_exclusivity(self):
        self.assertTrue(self.exclusivity([0], "GPU-a, 101, 9\n")["passed"])
        self.assertTrue(self.exclusivity([0, 1], "GPU-a, 101, 9\nGPU-b, 102, 9\n")["passed"])
        # Another process, a declared GPU the server does not use, and an unknown device.
        self.assertFalse(self.exclusivity([0], "GPU-a, 101, 9\nGPU-a, 200, 9\n")["passed"])
        self.assertFalse(self.exclusivity([0, 1], "GPU-a, 101, 9\n")["passed"])
        self.assertFalse(self.exclusivity([0], "GPU-a, 101, 9\nMIG-x, 102, 9\n")["passed"])
        # Memory held by a process the host does not list.
        hidden = self.exclusivity([0], "GPU-a, 101, 9\n", used="0, GPU-a, 40009\n")
        self.assertFalse(hidden["passed"])
        self.assertEqual(hidden["snapshots"][0]["hidden_mib"], {0: 40000})

    def test_engine_check(self):
        record = serving_record()
        listing = "vllm==0.28.0\ntorch==2.13.0\n"
        record["engine"]["installation_digest"] = (
            "sha256:" + __import__("hashlib").sha256(listing.encode()).hexdigest()
        )

        def run_with(command_line):
            def run(command):
                if command[0] == "ps":
                    return command_line + "\n"
                return listing

            return run

        exact = " ".join(record["launch"]["command"])
        self.assertTrue(gate.engine_check(record, 100, run_with(exact))["passed"])
        override = exact + " --chat-template /tmp/other.jinja"
        self.assertFalse(gate.engine_check(record, 100, run_with(override))["passed"])
        record["engine"]["version"] = "0.35.0"
        self.assertFalse(gate.engine_check(record, 100, run_with(exact))["passed"])

    def test_served_model(self):
        server = FakeServer()
        try:
            record = serving_record()
            record["endpoint"]["api_base"] = server.api_base
            with tempfile.TemporaryDirectory() as tmp:
                entry = {"id": "qwen", "root": tmp, "max_model_len": WINDOW}
                server.models = {"data": [entry]}
                self.assertTrue(gate.served_model(record, Path(tmp))["passed"])
                server.models = {"data": [{**entry, "max_model_len": 32768}]}
                self.assertFalse(gate.served_model(record, Path(tmp))["passed"])
                server.models = {"data": [{**entry, "root": "/elsewhere"}]}
                self.assertFalse(gate.served_model(record, Path(tmp))["passed"])
        finally:
            server.stop()

    def test_fixture_exchange_requires_exact_arguments_every_sample(self):
        exact = json.dumps({"command": gate.FIXTURE_COMMAND})

        def responder(arguments_by_sample):
            calls = iter(arguments_by_sample)

            def respond(items, **kwargs):
                if items[-1].get("type") == "function_call_output":
                    return done(message("ok"))
                return done(call(arguments=next(calls)))

            return respond

        self.assertTrue(gate.fixture_exchange(responder([exact] * 3))["passed"])
        mangled = json.dumps({"command": gate.FIXTURE_COMMAND.replace("≤", "<=")})
        self.assertFalse(gate.fixture_exchange(responder([exact, mangled, exact]))["passed"])
        no_call = gate.fixture_exchange(lambda *a, **k: done(message("ok")), samples=1)
        self.assertFalse(no_call["passed"])

        def second_fails(items, **kwargs):
            if items[-1].get("type") == "function_call_output":
                raise RuntimeError("replay rejected")
            return done(call(arguments=exact))

        failed = gate.fixture_exchange(second_fails, samples=1)
        self.assertIn("second turn", failed["samples"][0]["error"])

    def decode(self, final_event, produced, input_tokens=1000):
        server = FakeServer()
        try:
            record = serving_record()
            record["endpoint"]["api_base"] = server.api_base
            usage = {"input_tokens": input_tokens, "output_tokens": produced}
            events = [{"type": "response.reasoning_text.delta", "delta": "x"}] * 3 + [
                {"type": final_event, "response": {"usage": usage}}
            ]
            server.queue.append((200, events))
            return gate.decode_gate(
                record, target_input_tokens=1000, output_tokens=64, minimum_rate=1.0
            ), server.requests[0]
        finally:
            server.stop()

    def test_decode_gate(self):
        measured, sent = self.decode("response.completed", 64)
        self.assertTrue(measured["passed"])
        self.assertTrue(sent["stream"])
        self.assertEqual(sent["tools"], [])
        self.assertTrue(self.decode("response.incomplete", 64)[0]["passed"])
        self.assertFalse(self.decode("response.completed", 10)[0]["passed"])
        self.assertFalse(self.decode("response.completed", 64, input_tokens=950)[0]["passed"])

    def test_decode_gate_records_connection_errors(self):
        record = serving_record()
        measured = gate.decode_gate(record, 1000, 64, 1.0)
        self.assertFalse(measured["passed"])
        self.assertIn("error", measured)

    def test_model_artifact_digest_ignores_hidden_caches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.json").write_text("{}")
            first = gate.model_artifact_digest(root)
            (root / ".cache").mkdir()
            (root / ".cache" / "lock").write_text("x")
            self.assertEqual(gate.model_artifact_digest(root), first)
            (root / "model.safetensors").write_text("weights")
            self.assertNotEqual(gate.model_artifact_digest(root), first)


if __name__ == "__main__":
    unittest.main()

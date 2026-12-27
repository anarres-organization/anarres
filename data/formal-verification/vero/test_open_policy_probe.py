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
ENGINE_COMMAND = [
    "/opt/engine/bin/python",
    "/opt/engine/bin/vllm",
    "serve",
    "/models/q",
    "--reasoning-parser",
    "qwen3",
    "--max-model-len",
    str(WINDOW),
]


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
        "thinking": True,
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
            "command": ENGINE_COMMAND,
            "environment": {},
            "file_digests": {},
        },
        "endpoint": {"api_base": "http://127.0.0.1:1/v1"},
        "request": request,
        "prompt_addendum": "Do not use native_decide.",
    }


METRICS = (
    "# HELP vllm:generation_tokens_total Number of generation tokens processed.\n"
    'vllm:generation_tokens_total{engine="0",model_name="qwen"} 1200.0\n'
    'vllm:num_requests_running{engine="0",model_name="qwen"} 1.0\n'
)


def call(name="sandbox_execute", arguments='{"command": "lean --version"}', call_id="c1"):
    return {"type": "function_call", "name": name, "call_id": call_id, "arguments": arguments}


def message(text: str) -> dict:
    return {"type": "message", "content": [{"type": "output_text", "text": text}]}


def reasoning(text: str) -> dict:
    return {"type": "reasoning", "content": [{"type": "reasoning_text", "text": text}]}


def capped(*output, **extra) -> dict:
    """A response that reached the per-call output cap."""
    extra.setdefault("usage", {"input_tokens": 1000, "output_tokens": CAP})
    return done(
        *output, status="incomplete", incomplete_details={"reason": "max_output_tokens"}, **extra
    )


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
        self.metrics = METRICS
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
                if self.path == "/metrics":
                    data = outer.metrics.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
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
            "endpoint without a port": ("endpoint", {"api_base": "http://127.0.0.1/v1"}),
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
            "relative executable": (
                "launch",
                {
                    "max_model_len": WINDOW,
                    "chat_template": "t",
                    "command": ["vllm", "--max-model-len", str(WINDOW)],
                    "environment": {},
                    "file_digests": {},
                },
            ),
            "no environment": (
                "launch",
                {
                    "max_model_len": WINDOW,
                    "chat_template": "t",
                    "command": ENGINE_COMMAND,
                    "file_digests": {},
                },
            ),
            "no file digests": (
                "launch",
                {
                    "max_model_len": WINDOW,
                    "chat_template": "t",
                    "command": ENGINE_COMMAND,
                    "environment": {},
                },
            ),
        }
        for label, (key, value) in cases.items():
            record = serving_record()
            record[key] = value
            with self.subTest(label), self.assertRaises(probe.ServingRecordError):
                probe.validate_serving_record(record)
        for overrides in (
            {"developer_role_as": "assistant"},
            {"replay_reasoning": "no"},
            {"temperature": "1.0"},
            {"thinking": "on"},
            {"thinking": False},
            {"chat_template_kwargs": None},
        ):
            with self.subTest(overrides), self.assertRaises(probe.ServingRecordError):
                probe.validate_serving_record(serving_record(**overrides))
        no_parser = serving_record()
        no_parser["launch"]["command"] = [
            part for part in ENGINE_COMMAND if part not in ("--reasoning-parser", "qwen3")
        ]
        with self.assertRaises(probe.ServingRecordError):
            probe.validate_serving_record(no_parser)
        thinking_off = serving_record(
            thinking=False, chat_template_kwargs={"enable_thinking": False}
        )
        thinking_off["launch"]["command"] = no_parser["launch"]["command"]
        probe.validate_serving_record(thinking_off)
        for key, value in (("chat_template", ""), ("command", "vllm serve")):
            record = serving_record()
            record["launch"][key] = value
            with self.subTest(key), self.assertRaises(probe.ServingRecordError):
                probe.validate_serving_record(record)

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
            "tokens_per_second": 45.0,
            "requested_output_tokens": 16384,
            "output_tokens": 16384,
        }
        checks["fixture_exchange"] = {"passed": True, "samples": [{"passed": True}] * 3}
        good = {
            "schema_version": probe.RECEIPT_SCHEMA,
            "qualified": True,
            "serving_record_digest": probe.canonical_digest(record),
            "harness_sha256": f"sha256:{probe.PINNED_HARNESS_SHA256}",
            "wrapper_version": probe.WRAPPER_VERSION,
            "code_sha256": probe.code_digests(),
            "deployment": {"server_pid": 100, "gpus": [0]},
            "checks": checks,
        }
        probe.require_qualified_receipt(good, record)
        for key, value in (
            ("qualified", False),
            ("serving_record_digest", "sha256:other"),
            ("harness_sha256", "sha256:other"),
            ("wrapper_version", "0.0.0"),
            ("schema_version", "other"),
            ("code_sha256", {**probe.code_digests(), "run_open_policy_probe.py": "sha256:0"}),
            ("deployment", {}),
        ):
            with self.subTest(key), self.assertRaises(probe.ServingRecordError):
                probe.require_qualified_receipt({**good, key: value}, record)
        weakened = [
            {**checks, "engine": {"passed": False}},
            {**checks, "decode_rate": {**checks["decode_rate"], "minimum_tokens_per_second": 1}},
            {**checks, "decode_rate": {**checks["decode_rate"], "target_input_tokens": 1000}},
            {**checks, "decode_rate": {**checks["decode_rate"], "input_tokens": 90_000}},
            {**checks, "decode_rate": {**checks["decode_rate"], "tokens_per_second": 12.0}},
            {
                **checks,
                "decode_rate": {
                    **checks["decode_rate"],
                    "requested_output_tokens": 64,
                    "output_tokens": 64,
                },
            },
            {**checks, "decode_rate": {**checks["decode_rate"], "output_tokens": 4000}},
            {
                **checks,
                "decode_rate": {
                    **checks["decode_rate"],
                    "requested_output_tokens": 8192,
                    "output_tokens": 8192,
                },
            },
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
        # Each request is built from the harness's unmodified list.
        again = probe.prepare_input(items, record)
        self.assertEqual(again[0]["content"].count("native_decide"), 1)
        self.assertEqual(items[0]["content"], "Prompt.")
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
        self.assertServingFault(done(message("x"), error={"message": "engine failure"}))
        # Without usage a context-window cut cannot be told from the cap.
        self.assertServingFault({"status": "completed", "output": [message("Done.")]})
        self.assertServingFault(done(message("Done."), usage={"output_tokens": 50}))
        self.assertServingFault(
            done(message("x"), status="incomplete", incomplete_details={"reason": "content_filter"})
        )

    def test_function_calls_need_identity(self):
        self.assertServingFault(done(call(call_id="")))
        self.assertServingFault(done(call(name="")))

    def test_truncation_is_one_labelled_policy_outcome(self):
        cases = [
            capped(reasoning("long thought")),
            capped(message('<tool_call>{"name": "sandbox_execute", "argu')),
            capped(call(), message('<tool_call>{"name": "sandbox_read_file", "argu')),
            done(reasoning("long thought"), usage={"input_tokens": 1000, "output_tokens": CAP}),
        ]
        for response in cases:
            with self.subTest(response=response):
                self.assertEqual(check(response)["stop_reason"], "incomplete:max_output_tokens")

    def test_a_complete_call_left_as_text_at_the_cap_is_a_serving_fault(self):
        # A parser that fails on a cut-off second call can return the first as text.
        whole = '<tool_call>\n{"name": "sandbox_execute", "arguments": {}}\n</tool_call>'
        thought = reasoning("plan")
        self.assertServingFault(capped(thought, message(whole + '\n<tool_call>\n{"na')))
        self.assertServingFault(capped(thought, message("<function=sandbox_execute>x</function>")))

    def test_unterminated_thinking_at_the_cap_is_scored(self):
        # With thinking on and no reasoning item, the text may be cut-off thinking.
        whole = '<tool_call>\n{"name": "sandbox_execute", "arguments": {}}\n</tool_call>'
        self.assertEqual(
            check(capped(message("thinking " + whole)))["stop_reason"],
            "incomplete:max_output_tokens",
        )
        with self.assertRaises(probe.ServingProtocolError):
            probe.check_response(capped(message(whole)), CAP, WINDOW, thinking=False)

    def test_a_length_stop_below_the_cap_is_a_serving_fault(self):
        for reason in ("max_output_tokens", "length"):
            with self.subTest(reason=reason):
                self.assertServingFault(
                    capped(message("x"), usage={"input_tokens": 1000, "output_tokens": 50})
                    | {"incomplete_details": {"reason": reason}}
                )
                # The same stop reported as completed.
                self.assertServingFault(done(message("x"), incomplete_details={"reason": reason}))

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

    def test_context_overflow_lets_the_harness_trim_and_retry(self):
        self.server.queue.append(
            (400, {"error": {"message": "This model's maximum context length is 196608 tokens."}})
        )
        result = self.run_loop(done(message("Done.")))
        self.assertEqual(result.stop_reason, "stop")
        self.assertEqual(len(self.server.requests), 2)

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
        result = self.run_loop(capped(reasoning("x")))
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

    def engine_run(self, record, argv=None, environ="PATH=/bin\0", listeners=None, cwd="/srv/run"):
        rows = (
            ['LISTEN 0 4096 127.0.0.1:1 0.0.0.0:* users:(("python",pid=100,fd=9))']
            if listeners is None
            else listeners
        )
        listing = "vllm==0.28.0\ntorch==2.13.0\n"
        record["engine"]["installation_digest"] = (
            "sha256:" + __import__("hashlib").sha256(listing.encode()).hexdigest()
        )
        argv = record["launch"]["command"] if argv is None else argv

        def run(command):
            if command[0] == "cat" and command[1].endswith("/cmdline"):
                return "\0".join(argv) + "\0"
            if command[0] == "cat" and command[1].endswith("/environ"):
                return environ
            if command[:2] == ["ps", "-e"]:
                return self.TREE
            if command[0] == "ss":
                return "\n".join(rows) + "\n"
            if command[0] == "readlink":
                return cwd + "\n"
            if command[-1] == gate.PREFIX_SCRIPT:
                return "/opt/engine\n"
            return listing

        return run

    def test_engine_check(self):
        record = serving_record()
        exact = gate.engine_check(record, 100, self.engine_run(record))
        self.assertTrue(exact["passed"], exact)
        failing = {
            "chat-template override": {
                "argv": [*ENGINE_COMMAND, "--chat-template", "/tmp/other.jinja"]
            },
            # Same text once joined, different argument list.
            "split differently": {"argv": [*ENGINE_COMMAND[:-2], "--max-model-len " + str(WINDOW)]},
            "unrecorded engine variable": {"environ": "PATH=/bin\0VLLM_USE_V1=0\0"},
            "other listener": {
                "listeners": ['LISTEN 0 4096 127.0.0.1:1 0.0.0.0:* users:(("python",pid=200,fd=9))']
            },
            "no listener": {"listeners": []},
            # Another user's socket on the same port shows no process.
            "unowned second socket": {
                "listeners": [
                    'LISTEN 0 4096 [::1]:1 [::]:* users:(("python",pid=100,fd=9))',
                    "LISTEN 0 4096 127.0.0.1:1 0.0.0.0:*",
                ]
            },
            "empty argument element": {"argv": [*ENGINE_COMMAND, ""]},
            "unrecorded device order": {"environ": "CUDA_VISIBLE_DEVICES=0\0"},
            "unrecorded import path": {"environ": "PYTHONPATH=/tmp/patch\0"},
        }
        for label, kwargs in failing.items():
            with self.subTest(label):
                result = gate.engine_check(record, 100, self.engine_run(record, **kwargs))
                self.assertFalse(result["passed"])
        recorded_env = serving_record()
        recorded_env["launch"]["environment"] = {"VLLM_USE_V1": "0"}
        run = self.engine_run(recorded_env, environ="VLLM_USE_V1=0\0CUDA_HOME=/x\0")
        self.assertTrue(gate.engine_check(recorded_env, 100, run)["passed"])
        outside = serving_record()
        outside["launch"]["command"] = ["/usr/bin/python3", *ENGINE_COMMAND[1:]]
        self.assertFalse(gate.engine_check(outside, 100, self.engine_run(outside))["passed"])
        devices = serving_record()
        devices["launch"]["environment"] = {"CUDA_VISIBLE_DEVICES": "0"}
        run = self.engine_run(devices, environ="CUDA_VISIBLE_DEVICES=1\0")
        self.assertFalse(gate.engine_check(devices, 100, run)["passed"])
        run = self.engine_run(devices, environ="CUDA_VISIBLE_DEVICES=0\0")
        self.assertTrue(gate.engine_check(devices, 100, run)["passed"])
        record["engine"]["version"] = "0.35.0"
        self.assertFalse(gate.engine_check(record, 100, self.engine_run(record))["passed"])

    def test_engine_check_digests_relative_directory_and_json_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "chat.jinja").write_text("{{ messages }}")
            (root / "gen").mkdir()
            (root / "gen" / "generation_config.json").write_text("{}")
            (root / "draft.json").write_text("{}")
            model = root / "model"
            model.mkdir()
            (model / "config.json").write_text("{}")
            record = serving_record()
            record["launch"]["command"] = [
                *ENGINE_COMMAND[:3],
                str(model),
                "--max-model-len",
                str(WINDOW),
                "--chat-template",
                "chat.jinja",
                "--generation-config",
                str(root / "gen"),
                "--speculative-config",
                json.dumps({"config": str(root / "draft.json")}),
            ]
            named = gate.named_paths(record["launch"]["command"], str(root), model)
            self.assertEqual(
                set(named), {"chat.jinja", str(root / "gen"), str(root / "draft.json")}
            )
            record["launch"]["file_digests"] = {
                name: gate.path_digest(path) for name, path in named.items()
            }

            def passes():
                run = self.engine_run(record, cwd=str(root))
                return gate.engine_check(record, 100, run, model_dir=model)["passed"]

            self.assertTrue(passes())
            for edited in ("chat.jinja", "gen/generation_config.json", "draft.json"):
                original = (root / edited).read_text()
                (root / edited).write_text("edited")
                with self.subTest(edited=edited):
                    self.assertFalse(passes())
                (root / edited).write_text(original)
            # Model files are covered by the artifact check, not here.
            (model / "config.json").write_text("changed")
            self.assertTrue(passes())

    def test_engine_check_digests_named_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            template = Path(tmp) / "chat.jinja"
            template.write_text("{{ messages }}")
            record = serving_record()
            record["launch"]["command"] = [*ENGINE_COMMAND, "--chat-template", str(template)]
            # A named file without a recorded digest fails.
            self.assertFalse(gate.engine_check(record, 100, self.engine_run(record))["passed"])
            digest = "sha256:" + __import__("hashlib").sha256(template.read_bytes()).hexdigest()
            record["launch"]["file_digests"] = {str(template): digest}
            self.assertTrue(gate.engine_check(record, 100, self.engine_run(record))["passed"])
            template.write_text("{{ edited }}")
            self.assertFalse(gate.engine_check(record, 100, self.engine_run(record))["passed"])

    def test_deployment_health(self):
        server = FakeServer()
        try:
            record = serving_record()
            record["endpoint"]["api_base"] = server.api_base
            server.models = {"data": [{"id": "qwen", "max_model_len": WINDOW}]}
            ok_run = self.engine_run(record)

            def with_apps(apps):
                def run(command):
                    if command[0] == "nvidia-smi":
                        return scripted(self.TREE, apps)(command)
                    return ok_run(command)

                return run

            healthy = gate.deployment_health(record, [0], 100, with_apps("GPU-a, 101, 9\n"))
            self.assertTrue(healthy["passed"], healthy)
            crowded = with_apps("GPU-a, 101, 9\nGPU-a, 200, 9\n")
            self.assertFalse(gate.deployment_health(record, [0], 100, crowded)["passed"])
            stolen_run = self.engine_run(
                record,
                listeners=['LISTEN 0 4096 127.0.0.1:1 0.0.0.0:* users:(("python",pid=200,fd=9))'],
            )

            def stolen(command):
                if command[0] == "nvidia-smi":
                    return scripted(self.TREE, "GPU-a, 101, 9\n")(command)
                return stolen_run(command)

            moved = gate.deployment_health(record, [0], 100, stolen)
            self.assertFalse(moved["passed"])
            self.assertFalse(moved["checks"]["listener"]["passed"])
            self.assertTrue(moved["checks"]["gpu_exclusivity"]["passed"])
            server.models = {"data": [{"id": "qwen", "max_model_len": 32768}]}
            shrunk = gate.deployment_health(record, [0], 100, with_apps("GPU-a, 101, 9\n"))
            self.assertFalse(shrunk["checks"]["endpoint"]["passed"])
            server.models = {"data": []}
            listed = gate.deployment_health(record, [0], 100, with_apps("GPU-a, 101, 9\n"))
            self.assertFalse(listed["passed"])
        finally:
            server.stop()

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
                server.models = {"data": [entry]}
                server.metrics = "vllm:num_requests_running 0.0\n"
                self.assertFalse(gate.served_model(record, Path(tmp))["passed"])
        finally:
            server.stop()

    def test_engine_counters_sum_every_engine(self):
        server = FakeServer()
        try:
            record = serving_record()
            record["endpoint"]["api_base"] = server.api_base
            server.metrics = METRICS + 'vllm:generation_tokens_total{engine="1"} 300.0\n'
            self.assertEqual(
                gate.engine_counters(record), {"generation_tokens": 1500.0, "running": 1.0}
            )
            server.metrics = METRICS.replace("1200.0", "NaN")
            with self.assertRaises(ValueError):
                gate.engine_counters(record)
        finally:
            server.stop()

    def test_named_paths_cover_the_installation_but_not_the_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            venv = root / "venv"
            (venv / "lib").mkdir(parents=True)
            (venv / "lib" / "parser.py").write_text("x")
            cache = root / "hf"
            model = cache / "snapshots" / "q"
            model.mkdir(parents=True)
            (root / "conf").mkdir()
            (root / "conf" / ".hidden").write_text("a")
            command = [
                str(venv / "bin" / "python"),
                "serve",
                str(model),
                "--tool-parser-plugin",
                str(venv / "lib" / "parser.py"),
                "--download-dir",
                str(cache),
                "--config-dir",
                str(root / "conf"),
            ]
            (model / ".t.jinja").write_text("t")
            (model / "tokenizer.json").write_text("{}")
            command += ["--chat-template", str(model / ".t.jinja"), str(model / "tokenizer.json")]
            named = gate.named_paths(command, str(root), model)
            self.assertEqual(
                set(named),
                {str(venv / "lib" / "parser.py"), str(root / "conf"), str(model / ".t.jinja")},
            )
            before = gate.path_digest(root / "conf")
            (root / "conf" / ".hidden").write_text("b")
            self.assertNotEqual(gate.path_digest(root / "conf"), before)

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

    def decode(
        self, final_event, produced, input_tokens=1000, minimum_rate=1.0, reason=None, then=()
    ):
        """Queue one streamed measurement, then any further (event, produced) tries."""
        server = FakeServer()
        try:
            record = serving_record()
            record["endpoint"]["api_base"] = server.api_base
            for event, tokens in [(final_event, produced), *then]:
                usage = {"input_tokens": input_tokens, "output_tokens": tokens}
                events = [{"type": "response.reasoning_text.delta", "delta": "x"}] * 3 + [
                    {
                        "type": event,
                        "response": {"usage": usage, "incomplete_details": {"reason": reason}},
                    }
                ]
                server.queue.append((200, events))
            measured = gate.decode_gate(
                record, target_input_tokens=1000, output_tokens=64, minimum_rate=minimum_rate
            )
            measured["requests"] = len(server.requests)
            return measured, server.requests[0]
        finally:
            server.stop()

    def test_decode_gate(self):
        measured, sent = self.decode("response.completed", 64)
        self.assertTrue(measured["passed"])
        self.assertTrue(sent["stream"])
        self.assertEqual(sent["tools"], [])
        self.assertTrue(self.decode("response.incomplete", 64)[0]["passed"])
        # A natural stop short of the request earns another try, up to three in all.
        short = self.decode("response.completed", 10, then=[("response.completed", 64)])[0]
        self.assertTrue(short["passed"])
        self.assertEqual((short["requests"], len(short["tries"])), (2, 1))
        short_thrice = [("response.completed", 10)] * 2
        never = self.decode("response.completed", 10, then=short_thrice)[0]
        self.assertFalse(never["passed"])
        self.assertEqual(never["requests"], 3)
        self.assertFalse(self.decode("response.completed", 64, input_tokens=950)[0]["passed"])
        self.assertFalse(self.decode("response.completed", 64, minimum_rate=1e9)[0]["passed"])
        # A deployment that stops output early at its own length limit fails, even above 90%.
        early = self.decode(
            "response.incomplete", 40, reason="length", then=[("response.completed", 64)]
        )[0]
        self.assertFalse(early["passed"])
        self.assertEqual(early["requests"], 1)
        self.assertTrue(self.decode("response.incomplete", 64, reason="length")[0]["passed"])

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


class AttemptQueueTest(unittest.TestCase):
    """The attempt loop in ``main`` with stand-in attempts and deployment checks."""

    @classmethod
    def setUpClass(cls):
        cls.harness = probe.load_harness(HARNESS)

    def queue(
        self,
        checks,
        harness_path=HARNESS,
        specs=("primepy:proof:0", "primepy:proof:1"),
        stop_reason="max_turns",
        call_timings=(),
    ):
        calls: list[dict] = []
        outcomes = iter(checks)
        ran = []

        def deployment_check():
            return {"passed": next(outcomes)}

        def run_attempt(benchmark_id, directory, mode, index):
            ran.append(index)
            calls.extend(dict(timing) for timing in call_timings)
            return self.harness.AttemptResult(
                attempt_id=f"a{index}",
                benchmark_id=benchmark_id,
                mode=mode,
                attempt_index=index,
                stop_reason=stop_reason,
                grade={"passed": 1},
            )

        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp) / "results.jsonl"
            raised = None
            try:
                probe.run_attempts(
                    list(specs),
                    harness=self.harness,
                    harness_path=harness_path,
                    record=serving_record(),
                    receipt_digest="sha256:r",
                    deployment_check=deployment_check,
                    run_attempt=run_attempt,
                    results_path=results,
                    code_sha256={"run_open_policy_probe.py": "sha256:c"},
                    calls=calls,
                    interval_seconds=3600,
                )
            except SystemExit as exc:
                raised = exc
            text = results.read_text() if results.exists() else ""
            lines = [json.loads(x) for x in text.splitlines()]
        return ran, lines, raised

    def test_healthy_queue_records_every_attempt(self):
        ran, lines, raised = self.queue([True] * 4)
        self.assertIsNone(raised)
        self.assertEqual(ran, [0, 1])
        self.assertTrue(all(line["deployment_checks"]["passed"] for line in lines))
        self.assertEqual(lines[0]["code_sha256"], {"run_open_policy_probe.py": "sha256:c"})
        self.assertEqual(lines[0]["stop_reason"], "max_turns")
        self.assertTrue(lines[0]["scored"])

    def test_failure_before_an_attempt_stops_the_queue(self):
        ran, lines, raised = self.queue([False])
        self.assertIsNotNone(raised)
        self.assertEqual((ran, lines), ([], []))

    def test_failure_after_an_attempt_unscores_it_and_stops_the_queue(self):
        ran, lines, raised = self.queue([True, False])
        self.assertIsNotNone(raised)
        self.assertEqual(ran, [0])
        (line,) = lines
        self.assertEqual(line["stop_reason"], "infrastructure_error")
        self.assertEqual(line["harness_stop_reason"], "max_turns")
        self.assertFalse(line["scored"])
        self.assertIn("deployment check failed", line["infrastructure_errors"][-1])

    def test_slow_calls_unscore_only_wall_limit_attempts(self):
        slow = [{"start": 0, "seconds": 2000.0, "output_tokens": None}]
        ran, lines, raised = self.queue([True] * 4, stop_reason="max_turns", call_timings=slow)
        self.assertIsNone(raised)
        self.assertTrue(lines[0]["scored"])
        # Each attempt reports only its own calls.
        self.assertEqual([len(line["slow_calls"]) for line in lines], [1, 1])
        ran, lines, raised = self.queue(
            [True] * 4, stop_reason="wall_time_limit", call_timings=slow
        )
        self.assertIsNotNone(raised)
        self.assertEqual(lines[0]["stop_reason"], "infrastructure_error")
        self.assertEqual(lines[0]["harness_stop_reason"], "wall_time_limit")
        self.assertFalse(lines[0]["scored"])
        fast = [{"start": 0, "seconds": 400.0, "output_tokens": 16384}]
        ran, lines, raised = self.queue(
            [True] * 4, stop_reason="wall_time_limit", call_timings=fast
        )
        self.assertIsNone(raised)
        self.assertTrue(lines[0]["scored"])

    def test_slow_call_threshold(self):
        def timing(seconds, tokens):
            return {"start": 0, "seconds": seconds, "output_tokens": tokens}

        # 120 seconds plus 1,000 tokens at 15 per second is about 187 seconds.
        self.assertEqual(probe.slow_calls([timing(180, 1000)], CAP), [])
        self.assertEqual(len(probe.slow_calls([timing(200, 1000)], CAP)), 1)
        # A failed call counts as a full-length one, so a fast error is not slow.
        self.assertEqual(probe.slow_calls([timing(5, None)], CAP), [])
        self.assertEqual(len(probe.slow_calls([timing(1800, None)], CAP)), 1)

    def test_responder_times_each_call(self):
        server = FakeServer()
        try:
            record = serving_record()
            record["endpoint"]["api_base"] = server.api_base
            respond = probe.make_responder(self.harness, record)
            server.queue.append((200, done(message("Done."))))
            respond([{"role": "user", "content": "x"}], api_key="local", timeout=30)
            server.queue.append((500, {"error": "boom"}))
            with self.assertRaises(RuntimeError):
                respond([{"role": "user", "content": "x"}], api_key="local", timeout=30)
            first, second = respond.calls
            self.assertEqual(first["output_tokens"], 50)
            self.assertIsNotNone(first["seconds"])
            self.assertIsNone(second["output_tokens"])
            self.assertIsNotNone(second["seconds"])
        finally:
            server.stop()

    def test_stall_tracker(self):
        tracker = probe.StallTracker()

        def observe(tokens, running):
            return tracker.observe({"generation_tokens": tokens, "running": running})

        # Reading a long input stalls one interval, which passes.
        self.assertTrue(observe(100, 1)["passed"])
        self.assertTrue(observe(100, 1)["passed"])
        self.assertTrue(observe(400, 1)["passed"])
        # Two intervals with a running request and no new token fail.
        self.assertTrue(observe(400, 1)["passed"])
        self.assertFalse(observe(400, 1)["passed"])
        # No running request, as during tool calls and grading, never stalls.
        tracker.reset()
        for _ in range(4):
            self.assertTrue(observe(400, 0)["passed"])

    def test_changed_pinned_files_stop_the_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "run_codex_sol_probe.py"
            copy.write_bytes(HARNESS.read_bytes() + b"\n")
            with self.assertRaises(probe.ServingRecordError):
                self.queue([True] * 4, harness_path=copy)

    def test_monitor_records_failures_while_an_attempt_runs(self):
        outcomes = iter([True, False, True, True, True, True])

        def check():
            return {"passed": next(outcomes)}

        with probe.DeploymentMonitor(check, interval_seconds=0.01) as monitor:
            deadline = 0
            while len(monitor.observations) < 3 and deadline < 3000:
                threading.Event().wait(0.01)
                deadline += 1
        summary = monitor.summary()
        self.assertFalse(summary["passed"])
        self.assertGreaterEqual(summary["checks"], 4)

        def raises():
            raise OSError("nvidia-smi missing")

        with probe.DeploymentMonitor(raises, interval_seconds=3600) as failing:
            pass
        self.assertFalse(failing.summary()["passed"])
        with probe.DeploymentMonitor(lambda: None, interval_seconds=3600) as odd:
            pass
        self.assertFalse(odd.summary()["passed"])


if __name__ == "__main__":
    unittest.main()

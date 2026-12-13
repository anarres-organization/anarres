import json
import shutil
import tempfile
import unittest
from pathlib import Path

from anarres.robotics import execution, planning
from anarres.robotics.contract import RoboticsContractError
from anarres.robotics.drivers.base import load_driver
from test_fixture_driver import FIXTURE, load_fixture

RUNNER = Path(__file__).parent / "fixtures" / "fixture_runner.py"


class ExecutionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        source_root = self.directory / "source"
        shutil.copytree(FIXTURE, source_root)
        self.source = load_fixture(source_root)
        self.driver = load_driver("robotics-fixture-v1")
        self.description = self.driver.describe(self.source)
        self.plan = self.directory / "plan"
        request = planning.build_request(
            self.source,
            self.description,
            self.driver,
            policy="fixture-policy",
            policy_revision="sha256:" + "a" * 64,
            wall_clock_seconds=30,
        )
        planning.write_plan(request, self.plan)
        self.runs = self.directory / "runs"

    def tearDown(self) -> None:
        shutil.rmtree(self.directory)

    def execute(self) -> dict:
        return execution.execute(
            plan_directory=self.plan,
            runs_directory=self.runs,
            runner=RUNNER,
            description=self.description,
        )

    def test_external_runner_is_verified(self) -> None:
        result = self.execute()
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["attempts"], 6)
        self.assertEqual(result["scientific_failures"], 3)
        self.assertEqual(result["infrastructure_failures"], 0)
        self.assertFalse(result["candidate_outcomes_opened"])

    def test_content_addressed_run_is_never_reused(self) -> None:
        self.execute()
        with self.assertRaisesRegex(RoboticsContractError, "already exists"):
            self.execute()

    def test_tampered_attempt_identity_is_rejected(self) -> None:
        result = self.execute()
        run = Path(result["run"])
        attempts_path = run / "attempts.jsonl"
        attempts = [json.loads(line) for line in attempts_path.read_text().splitlines()]
        attempts[0]["seed"] = 999
        attempts_path.write_text("".join(json.dumps(row) + "\n" for row in attempts))
        runner_result = json.loads((run / "result.json").read_text())
        runner_result["attempts"]["sha256"] = execution._file_digest(attempts_path)
        (run / "result.json").write_text(json.dumps(runner_result))
        request = json.loads((self.plan / "request.json").read_text())
        plan = json.loads((self.plan / "plan.json").read_text())
        with self.assertRaisesRegex(RoboticsContractError, "ordered probe plan"):
            execution.verify_run(run, request, plan, self.description)

    def test_escaping_artifact_path_is_rejected(self) -> None:
        result = self.execute()
        run = Path(result["run"])
        attempts_path = run / "attempts.jsonl"
        attempts = [json.loads(line) for line in attempts_path.read_text().splitlines()]
        attempts[0]["artifact"]["path"] = "../outside.json"
        (run.parent / "outside.json").write_text("outside")
        attempts_path.write_text("".join(json.dumps(row) + "\n" for row in attempts))
        runner_result = json.loads((run / "result.json").read_text())
        runner_result["attempts"]["sha256"] = execution._file_digest(attempts_path)
        (run / "result.json").write_text(json.dumps(runner_result))
        request = json.loads((self.plan / "request.json").read_text())
        plan = json.loads((self.plan / "plan.json").read_text())
        with self.assertRaisesRegex(RoboticsContractError, "escapes"):
            execution.verify_run(run, request, plan, self.description)


if __name__ == "__main__":
    unittest.main()

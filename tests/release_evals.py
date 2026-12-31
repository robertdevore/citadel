"""Contract checks for the Kujo release evidence reader using synthetic receipts."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-release-evals.kujo"


def store(path, value):
    raw = json.dumps(value).encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


class Evidence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.results = self.root / "results/example"
        self.results.mkdir(parents=True)
        (self.root / "evals").mkdir()
        self.case = {"name": "sample", "check": "command_succeeds"}
        definition = {"name": "sample-suite", "version": "1", "tests": [self.case]}
        checksum = store(self.root / "evals/example.json", definition)
        self.receipt = {"schema": "kujo.eval-receipt/v1", "definition_sha256": checksum,
                        "suite_id": "sample-suite", "run_id": "synthetic", "gate": {"verdict": "pass"}}
        self.run = {**self.receipt, "suite_name": "sample-suite", "suite_version": "1",
                    "total": 1, "passed": 1, "active_policy_stage": "release",
                    "test_results": [{**self.case, "passed": True, "outcome": "passed", "skipped": False}]}

    def save(self):
        self.receipt["result_sha256"] = store(self.results / "last_run.json", {"ok": True, "data": self.run})
        store(self.results / "eval-receipt.json", self.receipt)

    def check(self, expected):
        process = subprocess.run(["kujo", "run", "--isolated-imports", "--allow-fs-read", SCRIPT, "results"],
                                 cwd=self.root, text=True, capture_output=True, timeout=20)
        self.assertEqual(process.returncode, 0 if expected else 1, process.stderr)
        self.assertIs(json.loads(process.stdout)["all_suites_passed"], expected)

    def test_missing_or_changed(self):
        self.check(False)
        self.save()
        self.check(True)
        (self.results / "last_run.json").write_bytes(b"{}")
        self.check(False)
        self.save()
        (self.root / "evals/example.json").write_text("{}")
        self.check(False)

    def test_wrong_stage_filtered_or_different_case(self):
        self.run["active_policy_stage"] = "development"
        self.save()
        self.check(False)
        self.run["active_policy_stage"] = "release"
        for field, value in (("skipped", True), ("name", "unrelated"), ("outcome", "timed_out")):
            self.run["test_results"][0] = {**self.case, "passed": True, "outcome": "passed",
                                           "skipped": False, field: value}
            self.save()
            self.check(False)


if __name__ == "__main__":
    unittest.main()

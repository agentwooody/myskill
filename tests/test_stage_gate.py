"""Synthetic workflow regression cases; no business project or network access."""
import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "stage_gate", Path(__file__).resolve().parents[1] / "scripts/stage_gate.py"
)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def stage_state(accepted=0):
    stages = {}
    for n in range(1, 5):
        stages[str(n)] = {
            "cycle": "C1", "status": "accepted" if n <= accepted else "not_started",
            "revision": f"r{n}", "frozen": n <= accepted,
            "accepted_by": "previous-controller" if n <= accepted else "",
            "acceptance_record": f"reviews/S{n}.md" if n <= accepted else "",
            "based_on": {str(k): f"r{k}" for k in range(1, n)},
        }
    return {"schema_version": 1, "project": "sample", "cycle": "C1",
            "controller": "root", "status": "active", "stages": stages,
            "grant": {"stage": min(accepted + 1, 4), "task": "T1",
                      "task_revision": "1", "executor": "worker"}}


def task_for(stage=2):
    return {"schema_version": 1, "project": "sample", "cycle": "C1", "id": "T1",
            "revision": "1", "stage": stage, "executor": "worker",
            "authorized_by": "root", "allowed_write_paths": ["design/"],
            "based_on": {str(k): f"r{k}" for k in range(1, stage)}}


def release_pair():
    state = stage_state(4)
    state["release"] = {
        "candidate": "app-a_config-b", "stage4_revision": "r4", "target": "staging-proxy",
        "authorized_by": "root", "authorization_record": "authority/release.md",
        "requirements_record": "acceptance/critical-paths.md",
        "required_journeys": [{"id": "claim-order", "steps": [
            "entry", "redeem", "choose", "submit", "lookup"]}],
        "required_checks": ["wrong-origin-rejected", "same-order"],
    }
    receipt = {"schema_version": 1, "project": "sample", "cycle": "C1",
               "candidate": "app-a_config-b", "target": "staging-proxy",
               "via_target_entry": True, "uses_real_request_shapes": True,
               "journeys": [{"id": "claim-order", "steps": [
                   "entry", "redeem", "choose", "submit", "lookup"],
                   "result": "passed", "record": "evidence/claim.json"}],
               "checks": [{"id": check, "result": "passed", "record": "evidence/checks.json"}
                          for check in state["release"]["required_checks"]]}
    return state, receipt


class StageGateTests(unittest.TestCase):
    def assertBlocked(self, state, task=None, code=None, **kwargs):
        result = gate.validate(state, task, **kwargs)
        self.assertFalse(result["allowed"], result)
        if code:
            self.assertIn(code, [r["code"] for r in result["reasons"]], result)

    def test_dispatch_after_accepted_upstream(self):
        self.assertTrue(gate.validate(stage_state(1), task_for(), actor="root")["allowed"])

    def test_s1_user_authorization_can_be_recorded_by_controller(self):
        self.assertTrue(gate.validate(stage_state(), task_for(1), actor="root")["allowed"])

    def test_parallel_preparation_does_not_bypass_acceptance(self):
        state = stage_state()
        state["stages"]["1"]["status"] = "in_progress"
        for stage in (2, 3, 4):
            with self.subTest(stage=stage):
                self.assertBlocked(state, task_for(stage), "UPSTREAM_NOT_ACCEPTED", actor="root")

    def test_old_cycle_acceptance_is_not_current_authority(self):
        state = stage_state(1)
        state["stages"]["1"]["cycle"] = "C0"
        self.assertBlocked(state, task_for(), "CYCLE_MISMATCH", actor="root")

    def test_changed_requirement_invalidates_accepted_design(self):
        state = stage_state(2)
        state["stages"]["1"]["revision"] = "r1-new"
        task = task_for(3)
        task["based_on"]["1"] = "r1-new"
        self.assertBlocked(state, task, "STALE_ACCEPTANCE", actor="root")

    def test_stale_task_inputs_are_blocked(self):
        task = task_for()
        task["based_on"]["1"] = "old"
        self.assertBlocked(stage_state(1), task, "STALE_TASK", actor="root")

    def test_acceptance_needs_freeze_reviewer_and_record(self):
        for key, value in (("frozen", False), ("accepted_by", ""), ("acceptance_record", "")):
            with self.subTest(key=key):
                state = stage_state(1)
                state["stages"]["1"][key] = value
                self.assertBlocked(state, task_for(), "INCOMPLETE_ACCEPTANCE", actor="root")

    def test_execute_requires_exact_current_grant(self):
        for key, value in (("stage", 3), ("task", "T-old"), ("task_revision", "old"), ("executor", "other")):
            with self.subTest(key=key):
                state = stage_state(1)
                state["grant"][key] = value
                self.assertBlocked(state, task_for(), "GRANT_MISMATCH", mode="execute", actor="worker")

    def test_execute_with_matching_grant(self):
        self.assertTrue(gate.validate(stage_state(1), task_for(), mode="execute", actor="worker")["allowed"])

    def test_dispatch_can_replace_previous_accepted_stage_grant(self):
        state = stage_state(1)
        state["grant"]["stage"] = 1
        self.assertTrue(gate.validate(state, task_for(), actor="root")["allowed"])

    def test_roles_and_pause_are_enforced(self):
        self.assertBlocked(stage_state(1), task_for(), "ACTOR_MISMATCH", actor="worker")
        self.assertBlocked(stage_state(1), task_for(), "ACTOR_MISMATCH", mode="execute", actor="root")
        state = stage_state(1)
        state["status"] = "paused"
        self.assertBlocked(state, task_for(), "WORKFLOW_PAUSED", actor="root")

    def test_delivered_stage_is_frozen_until_rework_authorized(self):
        state = stage_state(1)
        state["stages"]["2"]["status"] = "delivered"
        state["stages"]["2"]["frozen"] = True
        self.assertBlocked(state, task_for(), "TARGET_NOT_EDITABLE", actor="root")

    def test_rework_inside_current_stage_is_allowed(self):
        state = stage_state(1)
        state["stages"]["2"]["status"] = "rework"
        self.assertTrue(gate.validate(state, task_for(), mode="execute", actor="worker")["allowed"])

    def test_concurrent_or_noninvalidated_downstream_blocks(self):
        for status in ("in_progress", "accepted", "delivered"):
            state = stage_state(1)
            state["stages"]["3"]["status"] = status
            self.assertBlocked(state, task_for(), "DOWNSTREAM_NOT_RESET", actor="root")

    def test_scope_and_schema_are_checked(self):
        for value in ([], ["../outside"], ["/absolute"], ["."], ["src/**"]):
            task = task_for()
            task["allowed_write_paths"] = value
            with self.subTest(value=value):
                self.assertBlocked(stage_state(1), task, "INVALID_INPUT", actor="root")
        task = task_for()
        task["stage"] = True
        self.assertBlocked(stage_state(1), task, "INVALID_INPUT", actor="root")

    def test_validation_does_not_mutate_records(self):
        state, task = stage_state(1), task_for()
        before = copy.deepcopy((state, task))
        gate.validate(state, task, actor="root")
        self.assertEqual((state, task), before)

    def test_malformed_status_is_data_error_without_crash(self):
        state = stage_state(1)
        state["stages"]["1"]["status"] = {}
        self.assertBlocked(state, task_for(), "INVALID_INPUT", actor="root")

    def test_task_from_another_project_or_cycle_is_not_authority(self):
        for key in ("project", "cycle"):
            task = task_for()
            task[key] = "different"
            self.assertBlocked(stage_state(1), task, "IDENTITY_MISMATCH", actor="root")


class ReleaseEvidenceTests(unittest.TestCase):
    assertBlocked = StageGateTests.assertBlocked

    def test_complete_bound_target_path_is_allowed(self):
        state, receipt = release_pair()
        self.assertTrue(gate.validate(state, mode="release", actor="root", receipt=receipt)["allowed"])

    def test_landing_page_only_is_not_complete_chain(self):
        state, receipt = release_pair()
        receipt["journeys"][0]["steps"] = ["entry"]
        self.assertBlocked(state, code="INCOMPLETE_JOURNEY", mode="release", actor="root", receipt=receipt)

    def test_direct_backend_or_artificial_request_shapes_are_rejected(self):
        for key in ("via_target_entry", "uses_real_request_shapes"):
            state, receipt = release_pair()
            receipt[key] = False
            self.assertBlocked(state, code="TARGET_PATH_UNVERIFIED", mode="release", actor="root", receipt=receipt)

    def test_new_config_or_different_target_invalidates_old_evidence(self):
        for key in ("candidate", "target"):
            state, receipt = release_pair()
            receipt[key] = "old-value"
            self.assertBlocked(state, code="RELEASE_BINDING_MISMATCH", mode="release", actor="root", receipt=receipt)

    def test_reject_case_and_persistent_fact_need_real_evidence(self):
        state, receipt = release_pair()
        receipt["checks"][0]["result"] = "failed"
        self.assertBlocked(state, code="REQUIRED_CHECK_UNPASSED", mode="release", actor="root", receipt=receipt)

    def test_current_phase_acceptance_is_required(self):
        state, receipt = release_pair()
        state["stages"]["4"]["status"] = "delivered"
        self.assertBlocked(state, code="UPSTREAM_NOT_ACCEPTED", mode="release", actor="root", receipt=receipt)

    def test_out_of_order_steps_or_missing_original_are_not_complete(self):
        for field, value in (("steps", ["lookup", "entry", "redeem", "choose", "submit"]), ("record", "")):
            state, receipt = release_pair()
            receipt["journeys"][0][field] = value
            self.assertBlocked(state, code="INCOMPLETE_JOURNEY", mode="release", actor="root", receipt=receipt)


class CommandLineTests(unittest.TestCase):
    def test_exit_codes_digest_and_read_only_behavior(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state_path, task_path = root / "state.json", root / "task.json"
            state_path.write_text(json.dumps(stage_state(1)))
            task_path.write_text(json.dumps(task_for()))
            command = [sys.executable, str(Path(gate.__file__)), "--state", str(state_path),
                       "--task", str(task_path), "--mode", "dispatch", "--actor", "root"]

            def run():
                result = subprocess.run(command, capture_output=True, text=True,
                                        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
                return result.returncode, json.loads(result.stdout)

            before = {p.name: p.read_bytes() for p in root.iterdir()}
            code, allowed = run()
            self.assertEqual(code, 0)
            self.assertTrue(allowed["allowed"])
            self.assertEqual(allowed["input_digest"], run()[1]["input_digest"])
            self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})
            state = stage_state(1)
            state["status"] = "paused"
            state_path.write_text(json.dumps(state))
            code, blocked = run()
            self.assertEqual(code, 1)
            self.assertNotEqual(allowed["input_digest"], blocked["input_digest"])
            state_path.write_text("{bad-json")
            code, invalid = run()
            self.assertEqual(code, 2)
            self.assertTrue(invalid["error"])

    def test_release_cli_uses_target_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state, receipt = release_pair()
            (root / "state.json").write_text(json.dumps(state))
            (root / "receipt.json").write_text(json.dumps(receipt))
            result = subprocess.run([sys.executable, str(Path(gate.__file__)), "--state",
                                     str(root / "state.json"), "--receipt", str(root / "receipt.json"),
                                     "--mode", "release", "--actor", "root"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)["allowed"])


if __name__ == "__main__":
    unittest.main()

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from hydroshare_sync import synchronize_hydroshare_resources
from test_hydroshare_sync import (
    RESOURCE_A,
    RESOURCE_B,
    FakeHydroShare,
    FakeSession,
    resource_payload,
)


class HydroShareProgressTests(unittest.TestCase):
    def test_timeout_continues_and_preserves_all_previous_final_outputs(self):
        searches = {"nwm_portal_app": [RESOURCE_A, RESOURCE_B]}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch("builtins.print"):
                synchronize_hydroshare_resources(
                    root, client=FakeHydroShare(searches=searches), session=FakeSession([])
                )
            final_paths = [
                root / "dashboard/formated_files/hydroshare_artifacts.json",
                root / "dashboard/formated_files/hydroshare_chunks.json",
                root / "local_change_dashboard/hydroshare_sync.json",
            ]
            before = {path: path.read_bytes() for path in final_paths}
            client = FakeHydroShare(
                resources={
                    RESOURCE_A: resource_payload(RESOURCE_A),
                    RESOURCE_B: resource_payload(RESOURCE_B, checksum="changed"),
                },
                searches=searches,
            )
            original_resource = client.resource

            def resource_with_timeout(resource_id):
                if resource_id == RESOURCE_A:
                    client.resource_calls.append(resource_id)
                    raise requests.ReadTimeout("simulated stalled response")
                return original_resource(resource_id)

            client.resource = resource_with_timeout
            with patch("builtins.print") as output:
                with self.assertRaisesRegex(RuntimeError, "outputs were left unchanged"):
                    synchronize_hydroshare_resources(
                        root, client=client, session=FakeSession([])
                    )

            self.assertEqual(client.resource_calls, [RESOURCE_A, RESOURCE_B])
            self.assertEqual(before, {path: path.read_bytes() for path in final_paths})
            report = json.loads(
                (root / "dashboard/formated_files/hydroshare_generation_report.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["status"], "failed")
            self.assertEqual([error["resource_id"] for error in report["errors"]], [RESOURCE_A])
            self.assertEqual(report["inaccessible_count"], 0)
            self.assertIn(RESOURCE_B, report["updated_resource_ids"])
            messages = [call.args[0] for call in output.call_args_list]
            failed = next(i for i, text in enumerate(messages) if f"[1/2] {RESOURCE_A}: FAILED" in text)
            saved = next(i for i, text in enumerate(messages) if f"[2/2] {RESOURCE_B}: saved" in text)
            self.assertLess(failed, saved)
            self.assertIn("ReadTimeout", messages[failed])
            self.assertIn("outputs preserved", messages[-1])
            self.assertTrue(all(call.kwargs.get("flush") is True for call in output.call_args_list))

    def test_saved_and_reused_resources_report_flushed_progress(self):
        searches = {"nwm_portal_app": [RESOURCE_A, RESOURCE_B]}
        with tempfile.TemporaryDirectory() as temporary:
            for expected_action in ("saved", "reused"):
                with self.subTest(action=expected_action), patch("builtins.print") as output:
                    report = synchronize_hydroshare_resources(
                        temporary,
                        client=FakeHydroShare(searches=searches),
                        session=FakeSession([]),
                    )
                messages = [call.args[0] for call in output.call_args_list]
                for index, resource_id in enumerate((RESOURCE_A, RESOURCE_B), 1):
                    prefix = f"[{index}/2] {resource_id}:"
                    started = next(i for i, text in enumerate(messages) if f"{prefix} fetching" in text)
                    completed = next(i for i, text in enumerate(messages) if f"{prefix} {expected_action}" in text)
                    self.assertLess(started, completed)
                    self.assertIn("chunks", messages[completed])
                self.assertTrue(any("Discovered 2 unique resources" in text for text in messages))
                self.assertIn("Complete: 2 artifacts", messages[-1])
                self.assertIn("Database update: skipped by design", messages[-1])
                self.assertEqual(report["status"], "completed")
                self.assertEqual(report["reused_count"], 2 if expected_action == "reused" else 0)
                self.assertTrue(all(call.kwargs.get("flush") is True for call in output.call_args_list))


if __name__ == "__main__":
    unittest.main()

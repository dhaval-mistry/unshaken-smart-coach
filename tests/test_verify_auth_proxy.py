"""Check that the local proxy verifier cannot pass with a failed cleanup."""

import contextlib
import io
import subprocess
import unittest
from unittest.mock import Mock, patch

from scripts import verify_auth_proxy as verifier


class ProxyVerifierCleanupTests(unittest.TestCase):
    """Use synthetic command outcomes without touching Docker resources."""

    def test_failed_compose_cleanup_is_a_verification_failure(self):
        """A failed down command identifies the isolated project and exits nonzero."""
        project = "usc-proxy-test-0123456789ab"
        run = Mock(side_effect=subprocess.CalledProcessError(1, ["docker"]))
        output = io.StringIO()
        with patch.object(verifier, "verify", side_effect=lambda: verifier.cleanup(run, project)):
            with contextlib.redirect_stdout(output):
                self.assertEqual(verifier.main(), 1)
        run.assert_called_once_with("down", "--volumes")
        self.assertIn(project, output.getvalue())
        self.assertIn("label=com.docker.compose.project=", output.getvalue())
        self.assertNotIn("PASS", output.getvalue())

    def test_missing_image_after_successful_cleanup_is_normal(self):
        """Cleanup tolerates a run that did not reach the image build."""
        run = Mock()
        with patch.object(verifier.subprocess, "run",
                          return_value=subprocess.CompletedProcess([], 0, stdout="")) as docker:
            verifier.cleanup(run, "usc-proxy-test-0123456789ab")
        run.assert_called_once_with("down", "--volumes")
        docker.assert_called_once()

    def test_image_removal_timeout_reports_project(self):
        """A disposable image cleanup timeout prevents a pass."""
        listing = subprocess.CompletedProcess([], 0, stdout="fixture-image-id")
        timeout = subprocess.TimeoutExpired(["docker"], 30)
        with patch.object(verifier.subprocess, "run", side_effect=[listing, timeout]):
            with self.assertRaisesRegex(verifier.CleanupError, "usc-proxy-test-0123456789ab"):
                verifier.cleanup(Mock(), "usc-proxy-test-0123456789ab")

    def test_image_removal_failure_is_sanitized_and_exits_nonzero(self):
        """A failed image removal after teardown cannot report success or leak output."""
        project = "usc-proxy-test-0123456789ab"
        secret = "synthetic-secret-must-not-appear"
        listing = subprocess.CompletedProcess([], 0, stdout="fixture-image-id")
        failure = subprocess.CalledProcessError(
            1, ["docker", "image", "rm", f"unshaken-backend:{project}"],
            output=secret, stderr=secret,
        )
        calls = []
        run = Mock(side_effect=lambda *args: calls.append("compose-down"))
        output = io.StringIO()

        def docker_result(*args, **kwargs):
            """Record ordering without starting Docker."""
            calls.append(args[0][2])
            if args[0][2] == "ls":
                return listing
            raise failure

        with patch.object(verifier.subprocess, "run", side_effect=docker_result) as docker:
            with patch.object(verifier, "verify", side_effect=lambda: verifier.cleanup(run, project)):
                with contextlib.redirect_stdout(output):
                    self.assertEqual(verifier.main(), 1)

        run.assert_called_once_with("down", "--volumes")
        self.assertEqual(calls, ["compose-down", "ls", "rm"])
        self.assertEqual(docker.call_count, 2)
        self.assertEqual(docker.call_args_list[0].args[0],
                         ["docker", "image", "ls", "--quiet", f"unshaken-backend:{project}"])
        self.assertEqual(docker.call_args_list[1].args[0],
                         ["docker", "image", "rm", f"unshaken-backend:{project}"])
        self.assertIn(project, output.getvalue())
        self.assertIn(f"label=com.docker.compose.project={project}", output.getvalue())
        self.assertNotIn("PASS", output.getvalue())
        self.assertNotIn(secret, output.getvalue())

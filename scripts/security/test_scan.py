"""Synthetic classification fixtures; no live target or advisory query."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scan import ZAP, ScanError, dependencies, npm_result, pip_result, zap_result


def npm_fixture(severity=None):
    counts = {k: int(k == severity) for k in ("info", "low", "moderate", "high", "critical")}
    counts["total"] = int(severity is not None)
    return {"auditReportVersion": 2, "metadata": {"vulnerabilities": counts,
            "dependencies": {"total": 2}},
            "vulnerabilities": {"example": {"severity": severity}} if severity else {}}


def pip_fixture(vulns=None):
    return {"dependencies": [{"name": "example", "version": "1.0",
                              "vulns": vulns or []}], "fixes": []}


def zap_fixture(risk=None):
    return {"@version": "2.17.1", "site": [{"@name": "http://security-frontend:3000",
             "alerts": [{"pluginid": "10001", "riskcode": risk}] if risk is not None else []}]}


class TestReports(unittest.TestCase):
    def test_npm_clean_and_lower_severity(self):
        self.assertFalse(npm_result(npm_fixture(), 0)["blocking"])
        self.assertFalse(npm_result(npm_fixture("moderate"), 1)["blocking"])

    def test_npm_high_and_critical(self):
        for level in ("high", "critical"):
            self.assertTrue(npm_result(npm_fixture(level), 1)["blocking"])

    def test_npm_incomplete_or_failed(self):
        for report, code in (({}, 1), (npm_fixture(), 1), (npm_fixture("high"), 0),
                             (npm_fixture(), 125), ({"error": {"code": "EAUDIT"}}, 1)):
            with self.subTest(report=report, code=code), self.assertRaises((ScanError, KeyError)):
                npm_result(report, code)

    def test_npm_totals_mismatch(self):
        report = npm_fixture("high")
        report["metadata"]["vulnerabilities"]["high"] = 0
        with self.assertRaises(ScanError):
            npm_result(report, 1)

    def test_pip_clean_and_unknown_severity(self):
        self.assertFalse(pip_result(pip_fixture(), 0)["blocking"])
        self.assertTrue(pip_result(pip_fixture([{"id": "TEST-1"}]), 1)["blocking"])

    def test_pip_skipped_empty_error(self):
        for report, code in (({"dependencies": []}, 0),
                             ({"dependencies": [{"name": "example", "skip_reason": "unknown"}]}, 0),
                             (pip_fixture(), 1), (pip_fixture(), 125)):
            with self.subTest(report=report, code=code), self.assertRaises(ScanError):
                pip_result(report, code)

    def test_zap_high_is_blocking_even_when_warn(self):
        target = "http://security-frontend:3000/"
        self.assertTrue(zap_result(zap_fixture("3"), 2, target)["blocking"])
        self.assertFalse(zap_result(zap_fixture("2"), 2, target)["blocking"])
        self.assertFalse(zap_result(zap_fixture(), 0, target)["blocking"])

    def test_zap_missing_wrong_target_and_tool_error(self):
        target = "http://security-frontend:3000/"
        wrong = zap_fixture()
        wrong["site"][0]["@name"] = "http://other:8000"
        for report, code in (({"@version": "2.17.1", "site": []}, 0),
                             (wrong, 0), (zap_fixture(), 3), (zap_fixture(), 2),
                             (zap_fixture("9"), 2)):
            with self.subTest(report=report, code=code), self.assertRaises(ScanError):
                zap_result(report, code, target)



class TestPythonAuditEnvironment(unittest.TestCase):
    def test_locked_export_uses_application_python_base_for_both_scopes(self):
        for scope, flag in (("backend-all", "--all-groups"),
                            ("backend-runtime", "--no-default-groups")):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / "backend").mkdir()
                (root / "backend" / "pyproject.toml").write_text("[project]\n")
                (root / "backend" / "uv.lock").write_text("version = 1\n")
                out = root / "evidence"
                out.mkdir()
                calls = []

                def fake_run(args, **kwargs):
                    calls.append(args)
                    if "export" in args:
                        output = b"example==1.0\n"
                    elif "sh" in args:
                        output = json.dumps(pip_fixture()).encode()
                    elif "--version" in args:
                        output = b"tool version\n"
                    else:
                        output = b""
                    return subprocess.CompletedProcess(args, 0, output, b"")

                with patch("scan.ROOT", root), patch("scan.run", side_effect=fake_run), \
                        patch("scan.image", return_value="sha256:python-base") as inspect:
                    result = dependencies(scope, out, {})
                self.assertFalse(result["blocking"])
                self.assertIn("--target", calls[0])
                self.assertEqual(calls[0][calls[0].index("--target") + 1], "base")
                inspect.assert_called_once()
                self.assertFalse(inspect.call_args.kwargs["pull"])
                export = next(args for args in calls if "export" in args)
                self.assertIn("sha256:python-base", export)
                self.assertIn("--locked", export)
                self.assertIn("--no-python-downloads", export)
                self.assertIn("/usr/local/bin/python", export)
                self.assertIn(flag, export)
                self.assertNotIn("--entrypoint", export)
                self.assertEqual((out / "requirements.txt").read_text(), "example==1.0\n")
                self.assertEqual((out / "uv-input" / "uv.lock").read_text(), "version = 1\n")

    def test_failed_export_never_invokes_pip_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "backend").mkdir()
            for name in ("uv.lock", "pyproject.toml"):
                (root / "backend" / name).write_text("input\n")
            out = root / "evidence"
            out.mkdir()
            calls = []

            def fake_run(args, **kwargs):
                calls.append(args)
                if "export" in args:
                    return subprocess.CompletedProcess(args, 2, b"", b"export failed")
                return subprocess.CompletedProcess(args, 0, b"version", b"")

            with patch("scan.ROOT", root), patch("scan.run", side_effect=fake_run), \
                    patch("scan.image", return_value="sha256:python-base"):
                with self.assertRaisesRegex(ScanError, "locked uv export failed"):
                    dependencies("backend-all", out, {})
            self.assertFalse(any("sh" in args for args in calls))
            self.assertEqual((out / "uv-export.stderr.txt").read_bytes(), b"export failed")


class ScannerImageTests(unittest.TestCase):
    def test_zap_image_is_pinned_to_the_verified_digest(self):
        self.assertEqual(
            ZAP,
            "ghcr.io/zaproxy/zaproxy@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c",
        )


if __name__ == "__main__":
    unittest.main()

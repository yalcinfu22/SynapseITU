"""Synthetic classification fixtures; no live target or advisory query."""
import unittest

from scan import ScanError, npm_result, pip_result, zap_result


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


if __name__ == "__main__":
    unittest.main()

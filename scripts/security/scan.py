"""WBS-15.3: locked audits and passive baseline on disposable local targets only."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit
import uuid

ROOT = Path(__file__).resolve().parents[2]
NODE = "node:22.19.0-alpine"
# Verified ZAP 2.17.1 image from Security scans run 48835120647; update only after re-verification.
ZAP = "ghcr.io/zaproxy/zaproxy@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c"
PIP_AUDIT = "2.10.1"
SCOPES = ("frontend-all", "frontend-runtime", "backend-all", "backend-runtime", "zap")


class ScanError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ScanError(message)


def npm_result(report, code):
    require(code in (0, 1), "npm audit did not complete")
    require(isinstance(report, dict) and not report.get("error"), "npm audit error")
    require(report.get("auditReportVersion") == 2, "unexpected npm report version")
    counts = report["metadata"]["vulnerabilities"]
    levels = ("info", "low", "moderate", "high", "critical")
    require(all(type(counts[k]) is int and counts[k] >= 0 for k in levels),
            "invalid npm severity counts")
    findings = report["vulnerabilities"]
    require(isinstance(findings, dict), "invalid npm findings")
    require(type(counts["total"]) is int and counts["total"] == len(findings)
            and counts["total"] == sum(counts[k] for k in levels),
            "npm totals do not match report")
    require(report["metadata"]["dependencies"]["total"] > 0, "empty dependency scope")
    require(all(isinstance(v, dict) and v.get("severity") in levels
                for v in findings.values()), "unknown npm severity")
    for level in levels:
        require(sum(v["severity"] == level for v in findings.values()) == counts[level],
                "inconsistent npm severity counts")
    require(code == int(any(counts[k] for k in levels[1:])),
            "npm exit inconsistent with audit-level=low")
    return {"status": "findings" if findings else "clean",
            "counts": counts, "blocking": bool(counts["high"] or counts["critical"])}


def pip_result(report, code):
    require(code in (0, 1), "pip-audit did not complete")
    require(isinstance(report, dict), "invalid pip-audit report")
    deps = report["dependencies"]
    require(isinstance(deps, list) and deps, "empty Python dependency scope")
    findings = []
    for dep in deps:
        require(isinstance(dep, dict) and not dep.get("skip_reason"),
                "Python dependency skipped")
        require(bool(dep.get("name") and dep.get("version"))
                and isinstance(dep.get("vulns"), list), "incomplete Python dependency")
        for vuln in dep["vulns"]:
            require(isinstance(vuln, dict) and bool(vuln.get("id")), "missing advisory ID")
            findings.append({"package": dep["name"], "version": dep["version"],
                             "id": vuln["id"], "severity": "unclassified"})
    require(code == int(bool(findings)), "pip-audit exit inconsistent with report")
    return {"status": "findings" if findings else "clean", "packages": len(deps),
            "findings": findings, "blocking": bool(findings)}


def zap_result(report, code, target):
    require(code in (0, 1, 2), "ZAP scan did not complete")
    require(isinstance(report, dict) and bool(report.get("@version")), "invalid ZAP report")
    sites = report["site"]
    require(isinstance(sites, list) and sites, "no ZAP site coverage")
    expected = urlsplit(target)
    counts = {"0": 0, "1": 0, "2": 0, "3": 0}
    for site in sites:
        actual = urlsplit(site["@name"])
        require((actual.scheme, actual.netloc) == (expected.scheme, expected.netloc),
                "unexpected ZAP site")
        require(isinstance(site["alerts"], list), "missing ZAP alerts")
        for alert in site["alerts"]:
            risk = str(alert["riskcode"])
            require(risk in counts and bool(alert.get("pluginid")), "invalid ZAP alert")
            counts[risk] += 1
    require(code == 0 or sum(counts.values()) > 0, "ZAP exit without alerts")
    return {"status": "findings" if sum(counts.values()) else "clean",
            "target": target, "counts_by_riskcode": counts,
            "blocking": bool(counts["3"] or code == 1)}


def run(args, *, timeout=600, check=True):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=timeout)
    if check and result.returncode != 0:
        raise ScanError(f"{args[0]} {args[1]} failed (exit {result.returncode})")
    return result


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def image(meta, tag, *, pull=True):
    if pull:
        run(["docker", "pull", tag])
    info = json.loads(run(["docker", "image", "inspect", tag]).stdout)[0]
    meta.setdefault("images", {})[tag] = {
        "id": info["Id"], "repo_digests": info.get("RepoDigests") or []
    }
    return info["Id"]


def save_process(out, name, result):
    (out / f"{name}.json").write_bytes(result.stdout)
    (out / f"{name}.stderr.txt").write_bytes(result.stderr)
    (out / f"{name}.exit.txt").write_text(str(result.returncode) + "\n")
    return json.loads(result.stdout)


def dependencies(scope, out, meta):
    runtime = scope.endswith("-runtime")
    if scope.startswith("frontend"):
        node = image(meta, NODE)
        meta["npm_version"] = run(["docker", "run", "--rm", node, "npm", "--version"]
                                  ).stdout.decode().strip()
        # Copy only the manifest and lock into a disposable writable directory.
        project = out / "npm-input"
        project.mkdir()
        for name in ("package.json", "package-lock.json"):
            (project / name).write_bytes((ROOT / "frontend" / name).read_bytes())
        result = run(["docker", "run", "--rm", "-v", f"{project}:/project:rw",
                      "-w", "/project", node, "npm", "audit", "--package-lock-only",
                      "--json", "--audit-level=low", "--registry=https://registry.npmjs.org/",
                      "--omit=dev" if runtime else "--include=dev"], check=False)
        return npm_result(save_process(out, "npm-audit", result), result.returncode)

    # The uv distribution image is distroless: uv needs a real interpreter
    # and Linux userland for project export. Reuse the application's base stage.
    tag = f"synapse-security-python:{uuid.uuid4().hex[:12]}"
    build = run(["docker", "build", "-f", "backend/Dockerfile", "--target", "base",
                 "-t", tag, "."], check=False)
    (out / "audit-base.stdout.txt").write_bytes(build.stdout)
    (out / "audit-base.stderr.txt").write_bytes(build.stderr)
    require(build.returncode == 0, "Python audit base build failed")
    python = image(meta, tag, pull=False)
    meta["python_version"] = run(["docker", "run", "--rm", python, "python", "--version"]
                                 ).stdout.decode().strip()
    meta["uv_version"] = run(["docker", "run", "--rm", python, "uv", "--version"]
                             ).stdout.decode().strip()
    meta["pip_audit_version"] = PIP_AUDIT
    project = out / "uv-input"
    project.mkdir()
    inputs = {name: (ROOT / "backend" / name).read_bytes()
              for name in ("pyproject.toml", "uv.lock")}
    for name, content in inputs.items():
        (project / name).write_bytes(content)
    export = run(["docker", "run", "--rm", "-v", f"{project}:/project:rw",
                  "-w", "/project", python, "uv", "export", "--locked",
                  "--python", "/usr/local/bin/python", "--no-python-downloads",
                  "--no-emit-project", "--no-hashes",
                  "--no-default-groups" if runtime else "--all-groups"], check=False)
    (out / "uv-export.stderr.txt").write_bytes(export.stderr)
    (out / "uv-export.exit.txt").write_text(str(export.returncode) + "\n")
    require(export.returncode == 0 and export.stdout.strip(), "locked uv export failed")
    require(all((project / name).read_bytes() == content for name, content in inputs.items()),
            "locked uv inputs changed")
    (out / "requirements.txt").write_bytes(export.stdout)
    result = run(["docker", "run", "--rm", "-v", f"{out}:/evidence:ro", python,
                  "sh", "-ec",
                  f"python -m pip install --disable-pip-version-check --index-url "
                  f"https://pypi.org/simple pip-audit=={PIP_AUDIT} >&2 && "
                  "exec pip-audit --strict --no-deps --disable-pip --progress-spinner off "
                  "--format json -r /evidence/requirements.txt"], check=False)
    return pip_result(save_process(out, "pip-audit", result), result.returncode)


def health(container, command, evidence):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        result = run(["docker", "exec", container, *command], timeout=10, check=False)
        if result.returncode == 0:
            payload = json.loads(result.stdout)
            require(payload.get("status") == "ok", "unexpected health response")
            evidence.write_bytes(result.stdout)
            return
        time.sleep(2)
    raise ScanError(f"{container} health check failed")


def zap(out, meta):
    suffix = uuid.uuid4().hex[:12]
    network = f"synapse-security-{suffix}"
    backend = f"security-backend-{suffix}"
    frontend = f"security-frontend-{suffix}"
    tags = [f"synapse-security-backend:{suffix}", f"synapse-security-frontend:{suffix}"]
    scanner = image(meta, ZAP)
    containers = [backend, frontend]
    results = {}
    try:
        run(["docker", "build", "-f", "backend/Dockerfile", "-t", tags[0], "."], timeout=900)
        run(["docker", "build", "-f", "frontend/Dockerfile", "-t", tags[1],
             "--build-arg", "NEXT_PUBLIC_API_BASE_URL=http://security-backend:8000", "."],
            timeout=900)
        ids = [image(meta, tag, pull=False) for tag in tags]
        run(["docker", "network", "create", "--internal", network])
        run(["docker", "run", "-d", "--name", backend, "--network", network,
             "--network-alias", "security-backend", ids[0]])
        run(["docker", "run", "-d", "--name", frontend, "--network", network,
             "--network-alias", "security-frontend", ids[1]])
        health(backend, ["python", "-c",
                         "import urllib.request; print(urllib.request.urlopen("
                         "'http://127.0.0.1:8000/health', timeout=3).read().decode())"],
               out / "backend-health.txt")
        health(frontend, ["wget", "-qO-", "http://127.0.0.1:3000/api/health"],
               out / "frontend-health.txt")
        for label, target in (("frontend", "http://security-frontend:3000/"),
                              ("backend", "http://security-backend:8000/docs")):
            directory = out / label
            directory.mkdir()
            directory.chmod(0o777)
            name = f"security-zap-{label}-{suffix}"
            containers.append(name)
            try:
                # Confirm the intended entry point returns a successful response
                # from the target container, rather than scanning an error page.
                service, command = (frontend, ["wget", "-qO", "/dev/null",
                                               "http://127.0.0.1:3000/"]) if label == "frontend" else (
                    backend, ["python", "-c", "import urllib.request; "
                              "assert urllib.request.urlopen('http://127.0.0.1:8000/docs', timeout=5).status == 200"])
                run(["docker", "exec", service, *command], timeout=15)
                result = run(["docker", "run", "--rm", "--name", name, "--network", network,
                              "-v", f"{directory}:/zap/wrk:rw", scanner,
                              "zap-baseline.py", "--autooff", "-t", target, "-m", "1",
                              "-T", "10", "-J", "report.json", "-z", "-silent"],
                             timeout=720, check=False)
                (directory / "scan.stdout.txt").write_bytes(result.stdout)
                (directory / "scan.stderr.txt").write_bytes(result.stderr)
                (directory / "scan.exit.txt").write_text(str(result.returncode) + "\n")
                results[label] = zap_result(
                    json.loads((directory / "report.json").read_text(encoding="utf-8")),
                    result.returncode, target)
            except (ScanError, ValueError, KeyError, TypeError, OSError,
                    subprocess.TimeoutExpired) as exc:
                results[label] = {"status": "error", "blocking": True, "error": str(exc)}
        return {"status": "error" if any(v["status"] == "error" for v in results.values())
                else "findings" if any(v["status"] == "findings" for v in results.values())
                else "clean", "blocking": any(v["blocking"] for v in results.values()),
                "coverage": "anonymous passive crawl; no mounted DB/auth or AI workflows",
                "targets": results}
    finally:
        for name in reversed(containers):
            run(["docker", "rm", "-f", name], check=False, timeout=30)
        run(["docker", "network", "rm", network], check=False, timeout=30)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scope", choices=SCOPES)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    meta = {"scope": args.scope, "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "github_run_id": os.environ.get("GITHUB_RUN_ID"),
            "github_run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "advisory_source": "npm public registry and PyPI (live query; no snapshot date)"}
    try:
        meta["commit"] = run(["git", "rev-parse", "HEAD"]).stdout.decode().strip()
        for path in ("frontend/package-lock.json", "backend/uv.lock"):
            meta.setdefault("lock_sha256", {})[path] = hashlib.sha256(
                (ROOT / path).read_bytes()).hexdigest()
        result = zap(out, meta) if args.scope == "zap" else dependencies(args.scope, out, meta)
    except (ScanError, ValueError, KeyError, TypeError, OSError,
            subprocess.TimeoutExpired) as exc:
        result = {"status": "error", "blocking": True, "error": str(exc)}
    meta["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    write_json(out / "metadata.json", meta)
    write_json(out / "result.json", result)
    message = f"{args.scope}: {result['status']}; gate {'BLOCKED' if result['blocking'] else 'passed'}"
    print(message)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(message + "\n\nSee security evidence artifact for coverage and findings.\n")
    return int(result["blocking"])


if __name__ == "__main__":
    raise SystemExit(main())

"""Prepare independent local authentication demo secrets."""

import os
import secrets
from pathlib import Path


KEY_NAMES = ("AUTH_SIGNING_KEY", "AUTH_RESET_DELIVERY_KEY")


class SetupValidationError(ValueError):
    """Validation failure with a safe diagnostic message."""


def prepare_keys(existing: dict[str, str]) -> dict[str, str]:
    """Preserve configured keys and generate only missing ones."""
    keys = {}

    for name in KEY_NAMES:
        value = existing.get(name, "")
        if value and len(value.encode("utf-8")) < 32:
            raise SetupValidationError(f"{name} must contain at least 32 bytes.")
        keys[name] = value or secrets.token_hex(32)

    if keys[KEY_NAMES[0]] == keys[KEY_NAMES[1]]:
        raise SetupValidationError("Authentication and reset keys must be different.")

    return keys


def create_new_env(path: Path) -> None:
    """Create a new environment file without overwriting existing data."""
    keys = prepare_keys({})
    content = "".join(f"{name}={value}\n" for name, value in keys.items())

    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
    ) as file:
        file.write(content)


def compose_command(wsl_distro: str | None = None) -> list[str]:
    """Build a Compose command for native Docker or WSL."""
    if wsl_distro:
        return ["wsl", "-d", wsl_distro, "--", "docker", "compose"]
    return ["docker", "compose"]


def read_compose_environment(wsl_distro: str | None = None) -> dict[str, str]:
    """Read resolved Compose interpolation variables without logging secrets."""
    import subprocess

    command = compose_command(wsl_distro) + [
        "--env-file", ".env",
        "-f", "compose.yml", "config", "--environment"
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode != 0:
        raise RuntimeError("Unable to resolve Compose environment.")

    environment = {}
    for line in result.stdout.splitlines():
        name, separator, value = line.partition("=")
        if separator and name in KEY_NAMES:
            environment[name] = value

    return environment


def update_env_text(
    content: str, existing: dict[str, str]
) -> str:
    """Add missing keys while preserving unrelated configuration."""
    import re

    keys = prepare_keys(existing)

    for name in KEY_NAMES:
        pattern = rf"(?m)^[ \t]*(?:export[ \t]+)?{name}[ \t]*=[^\r\n]*"
        matches = list(re.finditer(pattern, content))

        if len(matches) > 1:
            raise SetupValidationError(f"Duplicate configuration for {name}.")

        if existing.get(name):
            continue

        if matches:
            match = matches[0]
            if match.group().split("=", 1)[1].strip() not in ("", '""', "''"):
                raise SetupValidationError(f"Cannot safely replace {name}.")
            content = (
                content[:match.start()]
                + f"{name}={keys[name]}"
                + content[match.end():]
            )
        else:
            newline = "\r\n" if "\r\n" in content else "\n"
            if content and not content.endswith("\n"):
                content += newline
            content += f"{name}={keys[name]}{newline}"

    return content


def ensure_fresh_project(
    project: str, wsl_distro: str | None = None
) -> None:
    """Refuse fresh deployment over existing containers or volumes."""
    import subprocess

    docker = compose_command(wsl_distro)[:-1]
    label = f"label=com.docker.compose.project={project}"

    checks = [
        ["ps", "-a", "--filter", label, "-q"],
        ["volume", "ls", "--filter", label, "-q"],
    ]

    for args in checks:
        result = subprocess.run(
            docker + args,
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            raise RuntimeError("Unable to verify deployment isolation.")

        if result.stdout.strip():
            raise RuntimeError(
                f"Project {project} already has containers or volumes. "
                "Existing deployment preserved. "
                "Use --project <new-name> for a fresh project "
                "with available ports."
            )


    result = subprocess.run(
        docker + ["volume", "ls", "--format", "{{.Name}}"],
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode != 0:
        raise RuntimeError("Unable to inspect existing Docker volumes.")

    existing_volumes = set(result.stdout.splitlines())
    expected_volumes = {
        f"{project}_db-data",
        f"{project}_mail-data",
    }

    if existing_volumes.intersection(expected_volumes):
        raise RuntimeError(
            "Existing named Docker volumes detected. Deployment refused. "
            "Use --project <new-name> for a fresh project "
            "with available ports."
        )


def write_env_update(path: Path, existing: dict[str, str]) -> bool:
    """Safely update an existing environment file."""
    import tempfile

    if path.is_symlink() or not path.is_file():
        raise SetupValidationError("Expected a regular environment file.")

    original = path.read_bytes()
    updated = update_env_text(
        original.decode("utf-8"), existing
    ).encode("utf-8")

    if updated == original:
        return False

    fd, temporary = tempfile.mkstemp(
        prefix=".env.setup-", dir=path.parent
    )

    try:
        with os.fdopen(fd, "wb") as file:
            file.write(updated)
            file.flush()
            os.fsync(file.fileno())

        if path.is_symlink() or path.read_bytes() != original:
            raise RuntimeError("Configuration changed during setup.")

        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

    return True


def startup_commands(
    project: str, wsl_distro: str | None = None
) -> list[list[str]]:
    """Construct the ordered authentication demo startup commands."""
    base = compose_command(wsl_distro) + [
        "--env-file", ".env",
        "-p", project,
        "-f", "compose.yml",
        "-f", "compose.auth-demo.yml",
        "--profile", "notifications",
    ]

    return [
        base + ["config", "--quiet"],
        base + ["up", "-d", "--wait", "db"],
        base + ["run", "--rm", "--build", "migrate", "upgrade", "head"],
        base + ["up", "-d", "--build", "--wait",
                "db", "mailpit", "backend", "frontend", "proxy"],
        base + ["up", "-d", "--build", "--no-deps", "notification-worker"],
        base + ["exec", "-T", "notification-worker",
                "/app/backend/.venv/bin/python", "-m", "app.delivery_worker",
                "--once"],
    ]


def required_demo_ports(config: dict) -> set[int]:
    """Extract published TCP ports from the demo services."""
    ports = set()

    for name in ("db", "mailpit", "backend", "frontend", "proxy"):
        for mapping in config["services"][name].get("ports", []):
            if mapping.get("protocol", "tcp") != "tcp":
                raise SetupValidationError("Unsupported demo port protocol.")

            published = str(mapping.get("published", ""))

            if not published.isdecimal():
                raise SetupValidationError("Unsupported published port configuration.")

            port = int(published)

            if not 1 <= port <= 65535:
                raise SetupValidationError("Invalid published port.")

            ports.add(port)

    return ports


def ensure_demo_ports_available(
    wsl_distro: str | None = None,
    required_ports: set[int] | None = None,
) -> None:
    """Reject conflicting published Docker ports."""
    import re
    import subprocess

    docker = compose_command(wsl_distro)[:-1]

    result = subprocess.run(
        docker + ["ps", "--format", "{{.Ports}}"],
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode != 0:
        raise RuntimeError("Unable to inspect Docker ports.")

    occupied = set()

    for first, last in re.findall(
        r":(\d+)(?:-(\d+))?->", result.stdout
    ):
        start = int(first)
        end = int(last or first)
        occupied.update(range(start, end + 1))

    if required_ports is None:
        required_ports = {80, 5432, 8025}

    conflicts = occupied.intersection(required_ports)

    if conflicts:
        ports = ", ".join(map(str, sorted(conflicts)))
        raise RuntimeError(f"Demo ports already occupied: {ports}")


def validate_backend_keys(config: dict) -> None:
    """Verify that password recovery will be configured."""
    environment = config["services"]["backend"]["environment"]

    for name in KEY_NAMES:
        value = environment.get(name)
        if not isinstance(value, str) or len(value.encode("utf-8")) < 32:
            raise SetupValidationError(f"Backend requires a valid {name}.")

    if environment[KEY_NAMES[0]] == environment[KEY_NAMES[1]]:
        raise SetupValidationError("Backend authentication keys must be different.")


def validate_demo_features(config: dict) -> None:
    """Fail before startup if the demo overlay does not enable delivery."""
    services = config["services"]
    backend = services["backend"]["environment"]
    worker = services["notification-worker"]["environment"]

    for name in ("SYNAPSEITU_MODERATION", "SYNAPSEITU_NOTIFICATION_DELIVERY"):
        if backend.get(name) != "enabled":
            raise SetupValidationError(f"Demo backend requires {name}=enabled.")

    if worker.get("SYNAPSEITU_NOTIFICATION_DELIVERY") != "enabled":
        raise SetupValidationError("Demo notification worker requires delivery enabled.")


def execute_startup(commands: list[list[str]]) -> None:
    """Stop startup immediately if any deployment stage fails."""
    import subprocess

    stages = (
        "Compose validation",
        "Database startup",
        "Database migration",
        "Application startup",
        "Notification worker startup",
        "Notification worker verification",
    )

    for stage, command in zip(stages, commands, strict=True):
        try:
            subprocess.run(command, check=True)
        except subprocess.CalledProcessError:
            raise RuntimeError(f"{stage} failed.") from None


def main() -> None:
    """Prepare and start a fresh local authentication demo."""
    import argparse
    import json
    import re
    import subprocess

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wsl-distro")
    parser.add_argument("--project", default="synapseitu")

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--start", action="store_true")

    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    os.chdir(root)

    try:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project):
            raise RuntimeError("Invalid Compose project name.")

        if not args.prepare:
            ensure_fresh_project(args.project, args.wsl_distro)
            if args.check:
                ensure_demo_ports_available(args.wsl_distro)

        if args.check:
            print("Preliminary project and default Docker port checks passed.")
            return

        path = root / ".env"
        if any(name in os.environ for name in KEY_NAMES):
            raise RuntimeError(
                "Unset shell authentication keys before automated setup."
            )

        if args.wsl_distro:
            for name in KEY_NAMES:
                result = subprocess.run(
                    ["wsl", "-d", args.wsl_distro,
                     "--", "printenv", name],
                    capture_output=True,
                    check=False,
                )
                if result.returncode != 1:
                    raise RuntimeError(
                        "WSL authentication environment is not clear."
                    )

        if path.is_symlink():
            raise SetupValidationError("Symbolic environment files are unsupported.")

        if path.exists():
            if not path.is_file():
                raise SetupValidationError("Expected a regular environment file.")
            existing = read_compose_environment(args.wsl_distro)
            write_env_update(path, existing)
        else:
            create_new_env(path)

        commands = startup_commands(args.project, args.wsl_distro)

        result = subprocess.run(
            commands[0][:-1] + ["--format", "json"],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            raise RuntimeError("Compose configuration validation failed.")

        config = json.loads(result.stdout)
        validate_backend_keys(config)
        validate_demo_features(config)

        if args.prepare:
            print("Authentication configuration prepared and validated.")
            return

        ensure_demo_ports_available(
            args.wsl_distro, required_demo_ports(config)
        )

        execute_startup(commands)

        print("Authentication demo started successfully.")

    except (RuntimeError, SetupValidationError) as error:
        raise SystemExit(f"Setup stopped: {error}") from None
    except (ValueError, OSError,
            KeyError, subprocess.CalledProcessError):
        raise SystemExit(
            "Setup stopped. Existing resources were not automatically removed."
        ) from None


if __name__ == "__main__":
    main()

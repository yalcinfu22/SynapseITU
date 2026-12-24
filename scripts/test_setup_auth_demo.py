"""Regression tests for local authentication demo setup."""

import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from scripts.setup_auth_demo import (
    create_new_env,
    ensure_demo_ports_available,
    ensure_fresh_project,
    prepare_keys,
    required_demo_ports,
    startup_commands,
    update_env_text,
    validate_backend_keys,
    validate_demo_features,
    write_env_update,
)


class AuthDemoSetupTests(unittest.TestCase):
    def test_generate_independent_keys(self):
        keys = prepare_keys({})
        self.assertEqual(len(keys["AUTH_SIGNING_KEY"]), 64)
        self.assertEqual(len(keys["AUTH_RESET_DELIVERY_KEY"]), 64)
        self.assertNotEqual(*keys.values())

    def test_preserve_existing_keys(self):
        existing = {
            "AUTH_SIGNING_KEY": "a" * 64,
            "AUTH_RESET_DELIVERY_KEY": "b" * 64,
        }
        self.assertEqual(prepare_keys(existing), existing)

    def test_reject_short_key(self):
        with self.assertRaisesRegex(
            ValueError, "AUTH_SIGNING_KEY must contain at least 32 bytes"
        ):
            prepare_keys({"AUTH_SIGNING_KEY": "short"})

    def test_reject_identical_keys(self):
        with self.assertRaises(ValueError):
            prepare_keys({
                "AUTH_SIGNING_KEY": "a" * 64,
                "AUTH_RESET_DELIVERY_KEY": "a" * 64,
            })

    def test_create_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            create_new_env(path)
            original = path.read_bytes()

            with self.assertRaises(FileExistsError):
                create_new_env(path)

            self.assertEqual(path.read_bytes(), original)

    def test_preserve_unrelated_configuration(self):
        original = "CUSTOM_SETTING=value\r\n"
        updated = update_env_text(original, {})
        self.assertTrue(updated.startswith(original))
        self.assertIn("AUTH_SIGNING_KEY=", updated)
        self.assertIn("AUTH_RESET_DELIVERY_KEY=", updated)

    def test_repeated_update_preserves_file(self):
        keys = prepare_keys({})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text(
                "".join(f"{k}={v}\n" for k, v in keys.items()),
                encoding="utf-8",
            )
            original = path.read_bytes()
            self.assertFalse(write_env_update(path, keys))
            self.assertEqual(path.read_bytes(), original)

    def test_existing_project_rejected(self):
        response = CompletedProcess([], 0, "container-id\n", "")
        with patch("subprocess.run", return_value=response):
            with self.assertRaisesRegex(
                RuntimeError, "Use --project <new-name>"
            ):
                ensure_fresh_project("demo-test")

    def test_unlabeled_volume_rejected(self):
        responses = [
            CompletedProcess([], 0, "", ""),
            CompletedProcess([], 0, "", ""),
            CompletedProcess([], 0, "demo-test_db-data\n", ""),
        ]
        with patch("subprocess.run", side_effect=responses):
            with self.assertRaisesRegex(
                RuntimeError, "Use --project <new-name>"
            ):
                ensure_fresh_project("demo-test")

    def test_custom_port_conflict(self):
        response = CompletedProcess(
            [], 0, "127.0.0.1:15432->5432/tcp", ""
        )
        with patch("subprocess.run", return_value=response):
            with self.assertRaises(RuntimeError):
                ensure_demo_ports_available(required_ports={15432})

    def test_port_range_conflict(self):
        response = CompletedProcess(
            [], 0, "127.0.0.1:8000-8010->8000-8010/tcp", ""
        )
        with patch("subprocess.run", return_value=response):
            with self.assertRaises(RuntimeError):
                ensure_demo_ports_available(required_ports={8005})
            ensure_demo_ports_available(required_ports={9000})

    def test_dynamic_ports(self):
        config = {"services": {
            "db": {"ports": [{"published": "15432"}]},
            "mailpit": {"ports": [{"published": "18025"}]},
            "backend": {},
            "frontend": {},
            "proxy": {"ports": [{"published": "80"}]},
        }}
        self.assertEqual(
            required_demo_ports(config), {80, 15432, 18025}
        )

    def test_backend_key_validation(self):
        config = {"services": {"backend": {"environment": {
            "AUTH_SIGNING_KEY": "a" * 64,
            "AUTH_RESET_DELIVERY_KEY": "b" * 64,
        }}}}
        validate_backend_keys(config)

        config["services"]["backend"]["environment"][
            "AUTH_RESET_DELIVERY_KEY"
        ] = ""

        with self.assertRaises(ValueError):
            validate_backend_keys(config)

    def test_demo_feature_validation(self):
        config = {"services": {
            "backend": {"environment": {
                "SYNAPSEITU_MODERATION": "enabled",
                "SYNAPSEITU_NOTIFICATION_DELIVERY": "enabled",
            }},
            "notification-worker": {"environment": {
                "SYNAPSEITU_NOTIFICATION_DELIVERY": "enabled",
            }},
        }}
        validate_demo_features(config)

        for service, name in (
            ("backend", "SYNAPSEITU_MODERATION"),
            ("backend", "SYNAPSEITU_NOTIFICATION_DELIVERY"),
            ("notification-worker", "SYNAPSEITU_NOTIFICATION_DELIVERY"),
        ):
            config["services"][service]["environment"][name] = "disabled"
            with self.assertRaises(ValueError):
                validate_demo_features(config)
            config["services"][service]["environment"][name] = "enabled"

    def test_migration_before_backend_startup(self):
        commands = startup_commands("demo-test")
        self.assertEqual(commands[2][-3:], [
            "migrate", "upgrade", "head"
        ])
        self.assertIn("backend", commands[3])
        self.assertNotIn("notification-worker", commands[3])
        self.assertEqual(commands[4][-3:], [
            "--build", "--no-deps", "notification-worker"
        ])
        self.assertEqual(commands[5][-2:], ["app.delivery_worker", "--once"])
        self.assertIn("notifications", commands[0])
        self.assertNotIn("backend", commands[1])


    def test_migration_failure_stops_startup(self):
        from subprocess import CalledProcessError
        from scripts.setup_auth_demo import execute_startup

        commands = startup_commands("demo-test")

        with patch("subprocess.run") as run:
            run.side_effect = [
                None,
                None,
                CalledProcessError(1, commands[2]),
            ]

            with self.assertRaisesRegex(
                RuntimeError, "Database migration failed"
            ):
                execute_startup(commands)

            self.assertEqual(run.call_count, 3)

    def test_successful_startup_executes_all_stages(self):
        from scripts.setup_auth_demo import execute_startup

        commands = startup_commands("demo-test")

        with patch("subprocess.run") as run:
            execute_startup(commands)
            self.assertEqual(run.call_count, 6)

    def test_worker_verification_failure_is_reported(self):
        from subprocess import CalledProcessError
        from scripts.setup_auth_demo import execute_startup

        commands = startup_commands("demo-test")
        with patch("subprocess.run") as run:
            run.side_effect = [None] * 5 + [
                CalledProcessError(1, commands[5]),
            ]
            with self.assertRaisesRegex(
                RuntimeError, "Notification worker verification failed"
            ):
                execute_startup(commands)


if __name__ == "__main__":
    unittest.main()

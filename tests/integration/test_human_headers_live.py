"""Opt-in live smoke test for shortened ``--human`` headers.

Exercises ``jellyfin recent``, ``latest``, and ``resume`` against a live
instance with ``COLUMNS`` pinned to ``120``. Asserts each header row has
no ``…``, every rendered line fits 120 characters, and a non-human
invocation still emits the JSON summary dot-path keys.

The test is skipped unless the integration suite is opted into and
``ARR_LIVE_URL``, ``ARR_LIVE_API_KEY``, and ``ARR_LIVE_USER_ID`` are set.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

try:
    from tests.integration.conftest import skip_unless_run_integration
except ImportError:  # pragma: no cover - fallback for top-level discovery
    from conftest import skip_unless_run_integration  # type: ignore[no-redef]

from arr_cli import jellyfin


_LIVE_ENV_VARS = (
    "ARR_LIVE_URL",
    "ARR_LIVE_API_KEY",
    "ARR_LIVE_USER_ID",
)

_JELLYFIN_OVERRIDE_VARS = (
    "ARR_JELLYFIN_URL",
    "ARR_JELLYFIN_API_KEY",
    "ARR_JELLYFIN_USER_ID",
)


def _live_env(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return None
    return value.strip()


@skip_unless_run_integration()
class TestHumanHeadersLive(unittest.TestCase):
    """Live check for the 120-column ``--human`` header contract."""

    COMMANDS: dict[str, tuple[str, ...]] = {
        "recent": (
            "UserData.PlayCount",
            "UserData.LastPlayedDate",
        ),
        "latest": ("UserData.PlayCount",),
        "resume": (
            "UserData.PlaybackPositionTicks",
            "UserData.PlayCount",
        ),
    }

    def _require_live_env(self) -> tuple[str, str, str]:
        missing = [
            name for name in _LIVE_ENV_VARS if _live_env(name) is None
        ]
        if missing:
            self.skipTest(
                f"{', '.join(missing)} must be set to run the live "
                "Jellyfin --human header test"
            )
        return (
            _live_env("ARR_LIVE_URL") or "",
            _live_env("ARR_LIVE_API_KEY") or "",
            _live_env("ARR_LIVE_USER_ID") or "",
        )

    @staticmethod
    def _write_config(
        tmpdir: str,
        url: str,
        api_key: str,
        user_id: str,
    ) -> str:
        path = Path(tmpdir) / "arr.toml"
        content = (
            "[jellyfin]\n"
            f"url = {json.dumps(url)}\n"
            f"api_key = {json.dumps(api_key)}\n"
            f"user_id = {json.dumps(user_id)}\n"
        )
        path.write_text(content, encoding="utf-8")
        os.chmod(path, 0o600)
        return str(path)

    @staticmethod
    def _invoke(argv: list[str]) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(
            stderr
        ):
            code = jellyfin.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    @staticmethod
    def _clean_env() -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in _JELLYFIN_OVERRIDE_VARS
        }
        env["COLUMNS"] = "120"
        return env

    def test_human_headers_and_json_keys_against_live_instance(self) -> None:
        url, api_key, user_id = self._require_live_env()
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = self._write_config(tmpdir, url, api_key, user_id)
            with patch.dict(os.environ, self._clean_env(), clear=True):
                for command, expected_keys in self.COMMANDS.items():
                    with self.subTest(command=command):
                        code, stdout, stderr = self._invoke(
                            [command, "--human", "--config", config_path]
                        )
                        self.assertEqual(
                            code,
                            0,
                            msg=(
                                f"jellyfin {command} --human exited "
                                f"{code}; stderr={stderr!r}"
                            ),
                        )
                        lines = stdout.splitlines()
                        self.assertTrue(
                            lines,
                            msg=f"jellyfin {command} --human printed nothing",
                        )
                        self.assertNotIn(
                            "…",
                            lines[0],
                            msg=(
                                f"jellyfin {command} --human header "
                                f"truncated: {lines[0]!r}"
                            ),
                        )
                        for line in lines:
                            self.assertLessEqual(
                                len(line),
                                120,
                                msg=(
                                    f"jellyfin {command} --human line "
                                    f"exceeds 120 chars: {line!r}"
                                ),
                            )

                        json_code, json_stdout, json_stderr = self._invoke(
                            [command, "--config", config_path]
                        )
                        self.assertEqual(
                            json_code,
                            0,
                            msg=(
                                f"jellyfin {command} exited {json_code}; "
                                f"stderr={json_stderr!r}"
                            ),
                        )
                        payload: Any = json.loads(json_stdout)
                        self.assertIsInstance(payload, list)
                        self.assertTrue(
                            payload,
                            msg=(
                                f"jellyfin {command} returned an empty "
                                "summary; cannot assert dot-path keys"
                            ),
                        )
                        row = payload[0]
                        self.assertIsInstance(row, dict)
                        for key in expected_keys:
                            self.assertIn(
                                key,
                                row,
                                msg=(
                                    f"jellyfin {command} JSON summary "
                                    f"missing {key!r}; got {sorted(row)}"
                                ),
                            )


if __name__ == "__main__":
    unittest.main()

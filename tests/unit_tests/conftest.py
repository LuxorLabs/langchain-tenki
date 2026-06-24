"""Shared fakes for the fully-mocked unit tests.

Two fakes are provided:

* `make_command_result` — builds a real `CommandResult` for use as a
  `MagicMock` `shell()` return value, so tests can assert the exact calls and
  error mapping performed by `TenkiSandbox`'s three primitives.
* `LocalSandbox` — a sandbox whose `shell()` actually runs the command via
  `bash -c` on the host and whose `fs` reads/writes the real filesystem. It
  lets the tests drive the *inherited* `BaseSandbox` file operations (ls, read,
  grep, glob, write, edit) end-to-end and confirm they parse `execute()`
  output correctly, without provisioning a remote Tenki sandbox.

  `LocalSandbox` treats the host as the sandbox: it operates on the real
  absolute paths it is given. Tests therefore pass paths under pytest's
  `tmp_path`, which keeps every operation confined to a throwaway directory.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from tenki_sandbox import (
    CommandResult,
    PermissionDeniedError,
    SandboxError,
    SessionNotFoundError,
)


def make_command_result(
    *,
    stdout: bytes = b"",
    stderr: bytes = b"",
    exit_code: int = 0,
) -> CommandResult:
    """Build a real `CommandResult` for use as a `shell()` return value."""
    return CommandResult(
        argv=["bash", "-lc", "<test>"],
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
    )


class _LocalFS:
    """A `SandboxFS` stand-in backed by the real host filesystem.

    Operates on the literal (absolute) paths it is given so that it stays
    consistent with the absolute paths baked into the shell commands the
    inherited `BaseSandbox` helpers run. Error conditions are surfaced using
    the same `tenki_sandbox` exception types the real SDK raises.
    """

    def mkdir(self, path: str, *, recursive: bool = True, mode: int = 0o755) -> None:
        Path(path).mkdir(parents=recursive, exist_ok=True, mode=mode)

    def write_bytes(self, path: str, data: bytes) -> None:
        Path(path).write_bytes(data)

    def read_bytes(self, path: str) -> bytes:
        target = Path(path)
        if target.is_dir():
            msg = f"{path}: is a directory"
            raise SandboxError(msg)
        if not target.exists():
            msg = f"{path}: not found"
            raise SessionNotFoundError(msg)
        try:
            return target.read_bytes()
        except PermissionError as err:  # pragma: no cover - environment dependent
            raise PermissionDeniedError(str(err)) from err


class LocalSandbox:
    """Minimal `tenki_sandbox.Sandbox` stand-in that runs commands locally."""

    def __init__(self, *, sandbox_id: str = "local-sandbox") -> None:
        self._id = sandbox_id
        self.fs = _LocalFS()

    @property
    def id(self) -> str:
        return self._id

    def shell(self, command: str, *, timeout: int | None = None) -> CommandResult:  # noqa: ARG002
        # Use `bash -c` (not `-lc`) so host login-profile noise never pollutes
        # the structured stdout the inherited helpers parse.
        completed = subprocess.run(
            ["bash", "-c", command],
            capture_output=True,
            check=False,
        )
        return CommandResult(
            argv=["bash", "-c", command],
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )

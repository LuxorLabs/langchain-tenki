"""Fully-mocked unit tests for `TenkiSandbox`."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from tenki_sandbox import (
    CommandTimeoutError,
    PermissionDeniedError,
    PrimitiveTimeoutError,
    SandboxError,
    SessionNotFoundError,
)

from langchain_tenki import TenkiSandbox
from langchain_tenki.sandbox import _DEFAULT_TIMEOUT, _TIMEOUT_EXIT_CODE
from tests.unit_tests.conftest import LocalSandbox, make_command_result

if TYPE_CHECKING:
    from pathlib import Path


def _mock_sandbox() -> MagicMock:
    sandbox = MagicMock()
    sandbox.id = "sbx-123"
    return sandbox


# --------------------------------------------------------------------------- #
# execute()
# --------------------------------------------------------------------------- #


def test_id_property() -> None:
    backend = TenkiSandbox(sandbox=_mock_sandbox())
    assert backend.id == "sbx-123"


def test_execute_stdout_only() -> None:
    sandbox = _mock_sandbox()
    sandbox.shell.return_value = make_command_result(stdout=b"hello\n")
    backend = TenkiSandbox(sandbox=sandbox)

    result = backend.execute("echo hello")

    assert result.output == "hello\n"
    assert result.exit_code == 0
    assert result.truncated is False


def test_execute_combines_stdout_and_stderr() -> None:
    sandbox = _mock_sandbox()
    # With `2>&1` the shell interleaves stderr into stdout before the SDK
    # captures it, so the merged text arrives on stdout. The adapter no longer
    # merges streams itself.
    sandbox.shell.return_value = make_command_result(
        stdout=b"out\nwarn\n",
        exit_code=2,
    )
    backend = TenkiSandbox(sandbox=sandbox)

    result = backend.execute("do-thing 2>&1")

    assert "out" in result.output
    assert "warn" in result.output
    assert result.exit_code == 2


def test_execute_stderr_only() -> None:
    sandbox = _mock_sandbox()
    # `2>&1` routes the error-only output to stdout.
    sandbox.shell.return_value = make_command_result(stdout=b"boom\n", exit_code=1)
    backend = TenkiSandbox(sandbox=sandbox)

    result = backend.execute("false 2>&1")

    assert result.output == "boom\n"
    assert result.exit_code == 1


def test_execute_falls_back_to_stderr_when_stdout_empty() -> None:
    # Without `2>&1`, error-only output stays on stderr; the adapter surfaces
    # it only because stdout is empty, so it is not lost.
    sandbox = _mock_sandbox()
    sandbox.shell.return_value = make_command_result(stderr=b"boom\n", exit_code=1)
    backend = TenkiSandbox(sandbox=sandbox)

    result = backend.execute("false")

    assert result.output == "boom\n"
    assert result.exit_code == 1


def test_execute_prefers_stdout_and_does_not_merge_stderr() -> None:
    # When stdout has content, stderr is NOT appended (no adapter-side merging).
    sandbox = _mock_sandbox()
    sandbox.shell.return_value = make_command_result(
        stdout=b"out\n",
        stderr=b"warn\n",
        exit_code=0,
    )
    backend = TenkiSandbox(sandbox=sandbox)

    result = backend.execute("do-thing")

    assert result.output == "out\n"
    assert "warn" not in result.output


def test_execute_passes_explicit_timeout() -> None:
    sandbox = _mock_sandbox()
    sandbox.shell.return_value = make_command_result(stdout=b"")
    backend = TenkiSandbox(sandbox=sandbox)

    backend.execute("sleep 1", timeout=5)

    sandbox.shell.assert_called_once_with("sleep 1", timeout=5)


def test_execute_uses_default_timeout_when_none() -> None:
    sandbox = _mock_sandbox()
    sandbox.shell.return_value = make_command_result(stdout=b"")
    backend = TenkiSandbox(sandbox=sandbox)

    backend.execute("echo hi")

    sandbox.shell.assert_called_once_with("echo hi", timeout=_DEFAULT_TIMEOUT)


def test_execute_custom_default_timeout() -> None:
    sandbox = _mock_sandbox()
    sandbox.shell.return_value = make_command_result(stdout=b"")
    backend = TenkiSandbox(sandbox=sandbox, timeout=42)

    backend.execute("echo hi")

    sandbox.shell.assert_called_once_with("echo hi", timeout=42)


def test_execute_timeout_maps_to_124() -> None:
    sandbox = _mock_sandbox()
    sandbox.shell.side_effect = CommandTimeoutError("deadline exceeded")
    backend = TenkiSandbox(sandbox=sandbox, timeout=7)

    result = backend.execute("sleep 999")

    assert result.exit_code == _TIMEOUT_EXIT_CODE
    assert "timed out" in result.output
    assert "7" in result.output


@pytest.mark.parametrize(
    "exc",
    [
        CommandTimeoutError("command deadline exceeded"),
        PrimitiveTimeoutError("primitive deadline exceeded"),
        TimeoutError("socket timed out"),
    ],
)
def test_execute_all_timeout_types_map_to_124(exc: Exception) -> None:
    sandbox = _mock_sandbox()
    sandbox.shell.side_effect = exc
    backend = TenkiSandbox(sandbox=sandbox, timeout=9)

    result = backend.execute("sleep 999")

    assert result.exit_code == _TIMEOUT_EXIT_CODE
    assert "timed out" in result.output
    assert "9" in result.output


def test_execute_sandbox_error_maps_to_exit_1() -> None:
    sandbox = _mock_sandbox()
    sandbox.shell.side_effect = SandboxError("rpc unavailable")
    backend = TenkiSandbox(sandbox=sandbox)

    result = backend.execute("echo hi")

    assert result.exit_code == 1
    assert "rpc unavailable" in result.output
    assert result.truncated is False


# --------------------------------------------------------------------------- #
# upload_files()
# --------------------------------------------------------------------------- #


def test_upload_success_creates_parent_and_writes() -> None:
    sandbox = _mock_sandbox()
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.upload_files([("/app/data/config.json", b"{}")])

    assert len(responses) == 1
    assert responses[0].path == "/app/data/config.json"
    assert responses[0].error is None
    sandbox.fs.mkdir.assert_called_once_with("/app/data", recursive=True)
    sandbox.fs.write_bytes.assert_called_once_with("/app/data/config.json", b"{}")


def test_upload_rejects_relative_path() -> None:
    sandbox = _mock_sandbox()
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.upload_files([("relative/path.txt", b"x")])

    assert responses[0].error == "invalid_path"
    sandbox.fs.write_bytes.assert_not_called()


def test_upload_partial_success_preserves_order() -> None:
    sandbox = _mock_sandbox()
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.upload_files(
        [
            ("/ok/a.txt", b"a"),
            ("bad.txt", b"b"),
            ("/ok/c.txt", b"c"),
        ],
    )

    assert [r.error for r in responses] == [None, "invalid_path", None]
    assert [r.path for r in responses] == ["/ok/a.txt", "bad.txt", "/ok/c.txt"]
    assert sandbox.fs.write_bytes.call_count == 2


def test_upload_permission_denied() -> None:
    sandbox = _mock_sandbox()
    sandbox.fs.write_bytes.side_effect = PermissionDeniedError("nope")
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.upload_files([("/readonly/f.txt", b"x")])

    assert responses[0].error == "permission_denied"


def test_upload_generic_error_returns_message() -> None:
    sandbox = _mock_sandbox()
    sandbox.fs.write_bytes.side_effect = SandboxError("disk full")
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.upload_files([("/app/f.txt", b"x")])

    assert responses[0].error == "disk full"


# --------------------------------------------------------------------------- #
# download_files()
# --------------------------------------------------------------------------- #


def test_download_success() -> None:
    sandbox = _mock_sandbox()
    sandbox.fs.read_bytes.return_value = b"file-bytes"
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.download_files(["/app/f.txt"])

    assert responses[0].content == b"file-bytes"
    assert responses[0].error is None
    sandbox.fs.read_bytes.assert_called_once_with("/app/f.txt")


def test_download_rejects_relative_path() -> None:
    sandbox = _mock_sandbox()
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.download_files(["rel.txt"])

    assert responses[0].error == "invalid_path"
    assert responses[0].content is None
    sandbox.fs.read_bytes.assert_not_called()


def test_download_not_found_maps_to_file_not_found() -> None:
    sandbox = _mock_sandbox()
    sandbox.fs.read_bytes.side_effect = SessionNotFoundError("/x: not found")
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.download_files(["/x"])

    assert responses[0].error == "file_not_found"


def test_download_directory_maps_to_is_directory() -> None:
    sandbox = _mock_sandbox()
    sandbox.fs.read_bytes.side_effect = SandboxError("/d: is a directory")
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.download_files(["/d"])

    assert responses[0].error == "is_directory"


def test_download_permission_denied() -> None:
    sandbox = _mock_sandbox()
    sandbox.fs.read_bytes.side_effect = PermissionDeniedError("denied")
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.download_files(["/secret"])

    assert responses[0].error == "permission_denied"


def test_download_partial_success() -> None:
    sandbox = _mock_sandbox()

    def fake_read(path: str) -> bytes:
        if path == "/missing":
            msg = "/missing: no such file"
            raise SessionNotFoundError(msg)
        return b"ok"

    sandbox.fs.read_bytes.side_effect = fake_read
    backend = TenkiSandbox(sandbox=sandbox)

    responses = backend.download_files(["/a", "rel", "/missing"])

    assert [r.error for r in responses] == [None, "invalid_path", "file_not_found"]
    assert responses[0].content == b"ok"


# --------------------------------------------------------------------------- #
# Inherited BaseSandbox operations, driven through a real local shell.
# These confirm that execute()'s stdout/stderr combining does not break the
# JSON/grep parsing the base class relies on.
# --------------------------------------------------------------------------- #


def test_write_then_read_roundtrip(tmp_path: Path) -> None:
    backend = TenkiSandbox(sandbox=LocalSandbox())
    notes = f"{tmp_path}/notes.txt"

    write_result = backend.write(notes, "line one\nline two\n")
    assert write_result.error is None

    read_result = backend.read(notes)
    assert read_result.error is None
    assert read_result.file_data is not None
    assert "line one" in read_result.file_data["content"]
    assert "line two" in read_result.file_data["content"]


def test_write_refuses_to_overwrite(tmp_path: Path) -> None:
    backend = TenkiSandbox(sandbox=LocalSandbox())
    dup = f"{tmp_path}/dup.txt"

    assert backend.write(dup, "first").error is None
    second = backend.write(dup, "second")
    assert second.error is not None


def test_ls_lists_directory(tmp_path: Path) -> None:
    backend = TenkiSandbox(sandbox=LocalSandbox())
    backend.write(f"{tmp_path}/dir/a.txt", "a")
    backend.write(f"{tmp_path}/dir/b.txt", "b")

    result = backend.ls(f"{tmp_path}/dir")

    assert result.error is None
    assert result.entries is not None
    names = sorted(entry["path"] for entry in result.entries)
    assert names == [f"{tmp_path}/dir/a.txt", f"{tmp_path}/dir/b.txt"]


def test_grep_finds_match(tmp_path: Path) -> None:
    backend = TenkiSandbox(sandbox=LocalSandbox())
    backend.write(f"{tmp_path}/src/app.py", "import os\nNEEDLE = 1\n")

    result = backend.grep("NEEDLE", path=f"{tmp_path}/src")

    assert result.error is None
    assert result.matches is not None
    assert len(result.matches) == 1
    assert result.matches[0]["line"] == 2
    assert "NEEDLE" in result.matches[0]["text"]


def test_glob_matches_pattern(tmp_path: Path) -> None:
    backend = TenkiSandbox(sandbox=LocalSandbox())
    backend.write(f"{tmp_path}/proj/x.py", "x")
    backend.write(f"{tmp_path}/proj/y.txt", "y")

    result = backend.glob("**/*.py", path=str(tmp_path))

    assert result.error is None
    assert result.matches is not None
    matched = [m["path"] for m in result.matches]
    assert any(p.endswith("proj/x.py") for p in matched)
    assert not any(p.endswith("y.txt") for p in matched)


def test_edit_replaces_string(tmp_path: Path) -> None:
    backend = TenkiSandbox(sandbox=LocalSandbox())
    code = f"{tmp_path}/code.py"
    backend.write(code, "value = OLD\n")

    edit_result = backend.edit(code, "OLD", "NEW")
    assert edit_result.error is None
    assert edit_result.occurrences == 1

    read_result = backend.read(code)
    assert read_result.file_data is not None
    assert "NEW" in read_result.file_data["content"]
    assert "OLD" not in read_result.file_data["content"]


@pytest.mark.asyncio
async def test_aexecute_delegates_to_execute() -> None:
    backend = TenkiSandbox(sandbox=LocalSandbox())

    result = await backend.aexecute("echo async-hello")

    assert "async-hello" in result.output
    assert result.exit_code == 0

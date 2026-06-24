"""Live integration tests against a real Tenki sandbox.

These are skipped unless ``TENKI_API_KEY`` (or ``TENKI_AUTH_TOKEN``) is set in
the environment. Each test provisions a fresh sandbox and terminates it on
teardown, so running the suite consumes real resources.

Run with::

    TENKI_API_KEY=... pytest tests/integration_tests -q
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from tenki_sandbox import Sandbox

from langchain_tenki import TenkiSandbox

_HAS_AUTH = bool(os.getenv("TENKI_API_KEY") or os.getenv("TENKI_AUTH_TOKEN"))

pytestmark = pytest.mark.skipif(
    not _HAS_AUTH,
    reason="Set TENKI_API_KEY (or TENKI_AUTH_TOKEN) to run integration tests.",
)


@pytest.fixture
def backend() -> Iterator[TenkiSandbox]:
    """Provision a fresh sandbox for a test and terminate it afterwards."""
    sandbox = Sandbox.create()
    try:
        yield TenkiSandbox(sandbox=sandbox)
    finally:
        sandbox.terminate()


def test_execute_echo(backend: TenkiSandbox) -> None:
    result = backend.execute("echo hello-tenki")
    assert result.exit_code == 0
    assert "hello-tenki" in result.output


def test_execute_nonzero_exit(backend: TenkiSandbox) -> None:
    result = backend.execute("exit 3")
    assert result.exit_code == 3


def test_execute_stderr_captured(backend: TenkiSandbox) -> None:
    result = backend.execute("echo to-stderr 1>&2")
    assert "to-stderr" in result.output


def test_execute_timeout(backend: TenkiSandbox) -> None:
    result = backend.execute("sleep 10", timeout=1)
    assert result.exit_code == 124
    assert "timed out" in result.output


def test_upload_and_download_roundtrip(backend: TenkiSandbox) -> None:
    payload = b"tenki-bytes\x00\x01"
    uploads = backend.upload_files([("/tmp/tenki_it/blob.bin", payload)])
    assert uploads[0].error is None

    downloads = backend.download_files(["/tmp/tenki_it/blob.bin"])
    assert downloads[0].error is None
    assert downloads[0].content == payload


def test_download_missing_file(backend: TenkiSandbox) -> None:
    downloads = backend.download_files(["/tmp/definitely_absent_file"])
    assert downloads[0].error == "file_not_found"


def test_upload_rejects_relative_path(backend: TenkiSandbox) -> None:
    uploads = backend.upload_files([("relative.txt", b"x")])
    assert uploads[0].error == "invalid_path"


def test_inherited_write_read_ls_grep_glob_edit(backend: TenkiSandbox) -> None:
    # write + read
    assert backend.write("/tmp/tenki_it/app.py", "x = OLD\ny = 2\n").error is None
    read_result = backend.read("/tmp/tenki_it/app.py")
    assert read_result.file_data is not None
    assert "x = OLD" in read_result.file_data["content"]

    # ls
    ls_result = backend.ls("/tmp/tenki_it")
    assert ls_result.entries is not None
    assert any(e["path"].endswith("app.py") for e in ls_result.entries)

    # grep
    grep_result = backend.grep("OLD", path="/tmp/tenki_it")
    assert grep_result.matches is not None
    assert len(grep_result.matches) >= 1

    # glob
    glob_result = backend.glob("**/*.py", path="/tmp/tenki_it")
    assert glob_result.matches is not None
    assert any(m["path"].endswith("app.py") for m in glob_result.matches)

    # edit
    edit_result = backend.edit("/tmp/tenki_it/app.py", "OLD", "NEW")
    assert edit_result.error is None
    reread = backend.read("/tmp/tenki_it/app.py")
    assert reread.file_data is not None
    assert "NEW" in reread.file_data["content"]


def test_id_is_nonempty(backend: TenkiSandbox) -> None:
    assert isinstance(backend.id, str)
    assert backend.id

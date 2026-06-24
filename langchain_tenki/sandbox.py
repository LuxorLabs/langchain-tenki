"""Tenki sandbox backend implementation."""

from __future__ import annotations

import posixpath

import tenki_sandbox
from deepagents.backends.protocol import (
    ExecuteResponse,
    FileDownloadResponse,
    FileUploadResponse,
)
from deepagents.backends.sandbox import BaseSandbox
from tenki_sandbox import (
    CommandTimeoutError,
    PermissionDeniedError,
    PrimitiveTimeoutError,
    SandboxError,
)

# Exit code conventionally used by shells (e.g. `timeout(1)`) to signal that a
# command was killed because it exceeded its time limit. deepagents surfaces it
# to the model so it can react to timeouts the same way across backends.
_TIMEOUT_EXIT_CODE = 124

# Default command timeout in seconds, mirroring `langchain-daytona`. Applied
# when `execute()` is called without an explicit `timeout`.
_DEFAULT_TIMEOUT = 30 * 60


class TenkiSandbox(BaseSandbox):
    """Tenki sandbox implementation conforming to `SandboxBackendProtocol`.

    This implementation inherits all file-operation methods (`ls`, `read`,
    `grep`, `glob`, `write`, `edit`) from
    [`BaseSandbox`][deepagents.backends.sandbox.BaseSandbox], which derives them
    from `execute()` and `upload_files()`. Only the three sandbox primitives
    (`execute`, `upload_files`, `download_files`) and the `id` property are
    implemented here, on top of the `tenki-sandbox` SDK.

    Usage mirrors the Daytona integration:

    ```python
    from tenki_sandbox import Sandbox

    from langchain_tenki import TenkiSandbox

    sandbox = Sandbox.create()
    backend = TenkiSandbox(sandbox=sandbox)
    result = backend.execute("echo hello")
    print(result.output)
    ```
    """

    def __init__(
        self,
        *,
        sandbox: tenki_sandbox.Sandbox,
        timeout: int = _DEFAULT_TIMEOUT,
    ) -> None:
        """Create a backend wrapping an existing Tenki sandbox.

        Args:
            sandbox: Existing Tenki `Sandbox` instance to wrap.
            timeout: Default command timeout in seconds used when `execute()` is
                called without an explicit `timeout`.
        """
        self._sandbox = sandbox
        self._default_timeout = timeout

    @property
    def id(self) -> str:
        """Return the Tenki sandbox id."""
        return self._sandbox.id

    def execute(
        self,
        command: str,
        *,
        timeout: int | None = None,
    ) -> ExecuteResponse:
        """Execute a shell command inside the sandbox.

        The command runs via `Sandbox.shell()`, i.e. through `bash -lc`, so
        shell features (pipes, redirection, globbing, `&&`) work as written.
        `output` is the command's stdout; when stdout is empty the command's
        stderr is returned instead, so error-only output is not lost. To
        capture both streams interleaved into a single output, append `2>&1`
        to the command string.

        Args:
            command: Shell command string to execute.
            timeout: Maximum time in seconds to wait for the command to
                complete. If `None`, uses the backend's default timeout.

        Returns:
            `ExecuteResponse` with the command output and exit code. A command
            that exceeds the timeout returns exit code 124 (the conventional
            timeout exit status); any other sandbox/RPC error returns exit code
            1. Both cases return a structured response rather than raising.
        """
        effective_timeout = timeout if timeout is not None else self._default_timeout
        try:
            result = self._sandbox.shell(command, timeout=effective_timeout)
        except (CommandTimeoutError, PrimitiveTimeoutError, TimeoutError):
            return ExecuteResponse(
                output=f"Command timed out after {effective_timeout} seconds",
                exit_code=_TIMEOUT_EXIT_CODE,
                truncated=False,
            )
        except SandboxError as err:
            return ExecuteResponse(
                output=f"Sandbox error: {err}",
                exit_code=1,
                truncated=False,
            )

        output = result.stdout_text
        if not output:
            output = result.stderr_text

        return ExecuteResponse(
            output=output,
            exit_code=result.exit_code,
            truncated=False,
        )

    def upload_files(
        self,
        files: list[tuple[str, bytes]],
    ) -> list[FileUploadResponse]:
        """Upload files into the sandbox.

        Each file is handled independently so a failure on one does not abort
        the rest (partial success). Parent directories are created as needed.
        Relative paths are rejected with `invalid_path`.

        Args:
            files: List of `(path, content)` tuples. Paths must be absolute.

        Returns:
            One `FileUploadResponse` per input file, in the same order.
        """
        responses: list[FileUploadResponse] = []
        for path, content in files:
            if not path.startswith("/"):
                responses.append(
                    FileUploadResponse(path=path, error="invalid_path"),
                )
                continue
            try:
                parent = posixpath.dirname(path)
                if parent:
                    self._sandbox.fs.mkdir(parent, recursive=True)
                self._sandbox.fs.write_bytes(path, content)
            except PermissionDeniedError:
                responses.append(
                    FileUploadResponse(path=path, error="permission_denied"),
                )
            except SandboxError as err:
                responses.append(FileUploadResponse(path=path, error=str(err)))
            else:
                responses.append(FileUploadResponse(path=path, error=None))
        return responses

    def download_files(
        self,
        paths: list[str],
    ) -> list[FileDownloadResponse]:
        """Download files from the sandbox.

        Each path is handled independently (partial success). Relative paths
        are rejected with `invalid_path`; missing files map to
        `file_not_found`, directories to `is_directory`, and access failures to
        `permission_denied`.

        Args:
            paths: List of absolute file paths to download.

        Returns:
            One `FileDownloadResponse` per input path, in the same order.
        """
        responses: list[FileDownloadResponse] = []
        for path in paths:
            if not path.startswith("/"):
                responses.append(
                    FileDownloadResponse(
                        path=path,
                        content=None,
                        error="invalid_path",
                    ),
                )
                continue
            try:
                content = self._sandbox.fs.read_bytes(path)
            except PermissionDeniedError:
                responses.append(
                    FileDownloadResponse(
                        path=path,
                        content=None,
                        error="permission_denied",
                    ),
                )
            except SandboxError as err:
                responses.append(
                    FileDownloadResponse(
                        path=path,
                        content=None,
                        error=_classify_read_error(err),
                    ),
                )
            else:
                responses.append(
                    FileDownloadResponse(path=path, content=content, error=None),
                )
        return responses


def _classify_read_error(err: SandboxError) -> str:
    """Map a Tenki filesystem error to a deepagents `FileOperationError` code.

    The SDK collapses several gRPC conditions onto generic error types (e.g. a
    missing file surfaces as a `NOT_FOUND`-derived error), so we inspect the
    message to recover the specific, LLM-actionable code where possible.
    """
    message = str(err).lower()
    if "is a directory" in message or "is_directory" in message:
        return "is_directory"
    if "not found" in message or "no such file" in message or "does not exist" in message:
        return "file_not_found"
    # Fall back to the raw message for conditions we can't normalize.
    return str(err)

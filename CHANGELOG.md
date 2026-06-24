# Changelog

All notable changes to `langchain-tenki` are documented here. This file is
maintained automatically by [release-please](https://github.com/googleapis/release-please)
from [Conventional Commits](https://www.conventionalcommits.org/).

## 0.0.1 (unreleased)

Initial release.

- `TenkiSandbox`, a deepagents `SandboxBackendProtocol` backend that runs code
  and file operations inside a [Tenki](https://pypi.org/project/tenki-sandbox/)
  sandbox.
  - `execute()` via `Sandbox.shell()` (`bash -lc`), combining stdout/stderr and
    mapping command timeouts to exit code `124`.
  - `upload_files()` / `download_files()` via `Sandbox.fs`, with partial-success
    semantics and normalized error codes.
  - `ls`, `read`, `grep`, `glob`, `write`, `edit` (and async variants) inherited
    from `deepagents.backends.sandbox.BaseSandbox`.

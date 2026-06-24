# langchain-tenki

[![PyPI - Version](https://img.shields.io/pypi/v/langchain-tenki?label=%20)](https://pypi.org/project/langchain-tenki/#history)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/langchain-tenki)](https://pypi.org/project/langchain-tenki/)
[![PyPI - License](https://img.shields.io/pypi/l/langchain-tenki)](https://opensource.org/licenses/MIT)
[![CI](https://github.com/luxorlabs/langchain-tenki/actions/workflows/ci.yml/badge.svg)](https://github.com/luxorlabs/langchain-tenki/actions/workflows/ci.yml)

[Tenki](https://pypi.org/project/tenki-sandbox/) sandbox integration for
[Deep Agents](https://github.com/langchain-ai/deepagents). It lets a Deep Agent
run shell commands and manipulate files inside an isolated Tenki sandbox.

This is the Tenki counterpart to the official
[`langchain-daytona`](https://pypi.org/project/langchain-daytona/) package and
follows the same [sandbox backend
guide](https://docs.langchain.com/oss/python/integrations/sandboxes/daytona).

## Quick Install

```bash
pip install langchain-tenki
```

## Usage

```python
from tenki_sandbox import Sandbox

from langchain_tenki import TenkiSandbox

# Requires TENKI_API_KEY (or TENKI_AUTH_TOKEN) in the environment.
sandbox = Sandbox.create()
backend = TenkiSandbox(sandbox=sandbox, timeout=300)

result = backend.execute("echo hello")
print(result.output)  # "hello\n"
```

`TenkiSandbox` wraps an existing `tenki_sandbox.Sandbox` and implements the
deepagents `SandboxBackendProtocol`. It can be handed directly to a Deep Agent
as a filesystem/exec backend.

## 🤔 What is this?

`TenkiSandbox` implements three primitives on top of the `tenki-sandbox` SDK:

| Method             | Backed by                                 | Notes                                                                  |
| ------------------ | ----------------------------------------- | ---------------------------------------------------------------------- |
| `execute()`        | `Sandbox.shell()` (`bash -lc`)            | Combines stdout + stderr; a timeout returns exit code `124`.           |
| `upload_files()`   | `Sandbox.fs.mkdir()` + `fs.write_bytes()` | Partial success; rejects relative paths with `invalid_path`.           |
| `download_files()` | `Sandbox.fs.read_bytes()`                 | Partial success; maps missing files / directories / permission errors. |

Everything else — `ls`, `read`, `grep`, `glob`, `write`, `edit` and their
async variants — is inherited from
[`deepagents.backends.sandbox.BaseSandbox`](https://github.com/langchain-ai/deepagents),
which derives them from `execute()` and `upload_files()`.

## Configuration

| Argument  | Default      | Description                                                                      |
| --------- | ------------ | -------------------------------------------------------------------------------- |
| `sandbox` | _(required)_ | An existing `tenki_sandbox.Sandbox` instance to wrap.                            |
| `timeout` | `1800`       | Default command timeout in seconds when `execute()` gets no explicit `timeout`.  |

Authentication is handled by the `tenki-sandbox` SDK via the `TENKI_API_KEY`
(or `TENKI_AUTH_TOKEN`) environment variable.

## Development

```bash
pip install -e ".[test]"
pytest tests/unit_tests -q   # fully mocked, no network
ruff check .
ruff format --check .
```

Integration tests provision a real sandbox and are gated on credentials:

```bash
TENKI_API_KEY=... pytest tests/integration_tests -q
```

## 📕 Releases & Versioning

`langchain-tenki` tracks [Deep Agents](https://github.com/langchain-ai/deepagents)
and the [`tenki-sandbox`](https://pypi.org/project/tenki-sandbox/) SDK. See the
[CHANGELOG](CHANGELOG.md) for release notes.

## License

MIT — see [LICENSE](LICENSE).

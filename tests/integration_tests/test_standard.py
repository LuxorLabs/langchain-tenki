"""LangChain standard sandbox conformance suite, run against a real Tenki sandbox.

Subclasses `langchain_tests`' `SandboxIntegrationTests` — the canonical
conformance suite every deepagents sandbox backend is expected to pass before
being listed as a provider. Skipped unless `TENKI_API_KEY` (or
`TENKI_AUTH_TOKEN`) is set, since it provisions a real sandbox.

Run with::

    TENKI_API_KEY=... pytest tests/integration_tests/test_standard.py -q
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from langchain_tests.integration_tests import SandboxIntegrationTests
from tenki_sandbox import Sandbox

from langchain_tenki import TenkiSandbox

if TYPE_CHECKING:
    from collections.abc import Iterator

    from deepagents.backends.protocol import SandboxBackendProtocol

pytestmark = pytest.mark.skipif(
    not (os.getenv("TENKI_API_KEY") or os.getenv("TENKI_AUTH_TOKEN")),
    reason="Set TENKI_API_KEY (or TENKI_AUTH_TOKEN) to run the standard sandbox suite.",
)


class TestTenkiSandboxStandard(SandboxIntegrationTests):
    """Run the deepagents sandbox standard suite against `TenkiSandbox`."""

    @pytest.fixture(scope="class")
    def sandbox(self) -> Iterator[SandboxBackendProtocol]:
        """Provision a fresh sandbox for the suite and terminate it afterwards."""
        sandbox = Sandbox.create()
        backend = TenkiSandbox(sandbox=sandbox)
        try:
            yield backend
        finally:
            sandbox.terminate()

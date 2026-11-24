"""Sandbox runner integration tests: real Docker, pinned harmless workloads.

Proves the security model against a real daemon, not just the contract:
successful execution + output capture, workspace round-trip, wall-clock
timeout kill, memory cap, network isolation, read-only rootfs, and
environment isolation (host secrets cannot leak into the container).

Skips cleanly when Docker is unavailable (same pattern as the other
integration suites).
"""

import json
import os
import pathlib

import pytest

from app.integrations.sandbox import SandboxClient, SandboxResult, SandboxSpec

pytestmark = pytest.mark.integration

# A per-test unique canary: if the container ever sees this host-side env var,
# environment inheritance is broken (that would be a security regression).
LEAK_CANARY = "SANDBOX_ENV_LEAK_CANARY_DO_NOT_INHERIT"


@pytest.fixture
def sandbox_client(docker_available: bool) -> SandboxClient:
    if not docker_available:
        pytest.skip("Docker not available; skipping sandbox integration tests")
    os.environ[LEAK_CANARY] = "host-side-secret"
    try:
        yield SandboxClient()
    finally:
        del os.environ[LEAK_CANARY]


async def test_successful_run_captures_output_and_exit_code(
    sandbox_client: SandboxClient,
) -> None:
    result = await sandbox_client.run(
        SandboxSpec(command=["python", "-c", "print('hello sandbox'); raise SystemExit(3)"])
    )
    assert result.exit_code == 3
    assert "hello sandbox" in result.stdout
    assert result.timed_out is False


async def test_stderr_is_captured_separately(sandbox_client: SandboxClient) -> None:
    result = await sandbox_client.run(
        SandboxSpec(
            command=[
                "python",
                "-c",
                "import sys; print('to stderr', file=sys.stderr)",
            ]
        )
    )
    assert result.exit_code == 0
    assert "to stderr" in result.stderr
    assert result.stdout.strip() == ""


async def test_workspace_roundtrip_rw(
    sandbox_client: SandboxClient, tmp_path: pathlib.Path
) -> None:
    workspace = tmp_path / "wf"
    (workspace / "input").mkdir(parents=True, exist_ok=True)
    (workspace / "input" / "notes.txt").write_text("sandbox input", encoding="utf-8")
    result = await sandbox_client.run(
        SandboxSpec(
            command=[
                "python",
                "-c",
                "text = open('/workspace/input/notes.txt').read();"
                "open('/workspace/output.txt', 'w').write(text.upper())",
            ],
            workspace=workspace,
        )
    )
    assert result.exit_code == 0, result.stderr
    assert (workspace / "output.txt").read_text(encoding="utf-8") == "SANDBOX INPUT"


async def test_timeout_kills_long_run(sandbox_client: SandboxClient) -> None:
    result = await sandbox_client.run(
        SandboxSpec(
            # flush=True: Python block-buffers stdout when not a TTY, and an
            # unflushed buffer is lost on SIGKILL — that is expected sandbox
            # behavior, the test must emit before the kill.
            command=[
                "python",
                "-c",
                "import time; print('started', flush=True); time.sleep(60)",
            ],
            timeout_seconds=2.0,
        )
    )
    assert result.timed_out is True
    assert result.exit_code is None
    assert "started" in result.stdout  # output emitted before the kill
    assert result.duration_ms < 15_000  # the kill must be prompt


async def test_memory_limit_enforced(sandbox_client: SandboxClient) -> None:
    result = await sandbox_client.run(
        SandboxSpec(
            command=[
                "python",
                "-c",
                "a = bytearray(512 * 1024 * 1024)",  # 512 MB against a 64 MB cap
            ],
            memory_mb=64,
        )
    )
    assert result.exit_code != 0  # MemoryError or cgroup kill — either is the cap working


async def test_network_is_isolated(sandbox_client: SandboxClient) -> None:
    result = await sandbox_client.run(
        SandboxSpec(
            command=[
                "python",
                "-c",
                "import socket\n"
                "socket.setdefaulttimeout(5)\n"
                "socket.create_connection(('example.com', 80))\n",
            ]
        )
    )
    # With network_mode=none the connection must fail (no route, no DNS).
    assert result.exit_code != 0


async def test_root_filesystem_is_read_only(sandbox_client: SandboxClient) -> None:
    result = await sandbox_client.run(
        SandboxSpec(command=["python", "-c", "open('/etc/passwd', 'a').write('x')"])
    )
    assert result.exit_code != 0  # PermissionError: read-only rootfs


async def test_host_environment_cannot_leak(sandbox_client: SandboxClient) -> None:
    assert LEAK_CANARY in os.environ  # host-side precondition
    result = await sandbox_client.run(
        SandboxSpec(
            command=[
                "python",
                "-c",
                "import json, os; print(json.dumps(sorted(os.environ)))",
            ],
            env={"TASK_ID": "t1"},
        )
    )
    assert result.exit_code == 0, result.stderr
    env_keys: list[str] = json.loads(result.stdout)
    # Declared variables pass through; the host environment does not.
    assert "TASK_ID" in env_keys
    assert LEAK_CANARY not in env_keys
    # No host process variable may appear in the container, except the small
    # set of generic names the base image itself defines (PATH/HOME/...).
    image_generic = {
        "PATH",
        "HOME",
        "HOSTNAME",
        "LANG",
        "TERM",
        "PYTHON_VERSION",
        "PYTHON_PIP_VERSION",
        "PYTHON_SETUPTOOLS_VERSION",
        "PYTHON_GETPIP_URL",
        "PYTHON_GETPIP_SHA256",
        "GPG_KEY",
    }
    leaked = (set(os.environ) & set(env_keys)) - image_generic
    assert leaked == set(), leaked


async def test_process_is_not_root(sandbox_client: SandboxClient) -> None:
    result = await sandbox_client.run(
        SandboxSpec(command=["python", "-c", "import os; print(os.getuid())"])
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "65534"


async def test_result_carries_duration(sandbox_client: SandboxClient) -> None:
    result: SandboxResult = await sandbox_client.run(
        SandboxSpec(command=["python", "-c", "pass"])
    )
    assert result.duration_ms >= 0
    assert result.exit_code == 0

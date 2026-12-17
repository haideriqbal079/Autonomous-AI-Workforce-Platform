"""Sandbox runner unit tests: security hardening of the container contract.

The docker SDK is injected as a fake factory, so these tests verify what the
``SandboxClient`` actually passes to Docker — network isolation, read-only
rootfs, resource caps, empty environment — and the failure paths (timeout
kill, output capping, cleanup, unreachable daemon) without a real daemon.
"""

import asyncio
import pathlib

import pytest

from app.integrations import sandbox
from app.integrations.sandbox import (
    SANDBOX_USER,
    SandboxClient,
    SandboxResult,
    SandboxSpec,
    SandboxUnavailableError,
)

# ---------------------------------------------------------------------------
# Fake docker SDK (scripted)
# ---------------------------------------------------------------------------


class FakeContainer:
    def __init__(
        self,
        *,
        wait_result: dict[str, int] | None = None,
        wait_raises: bool = False,
        stdout: bytes = b"",
        stderr: bytes = b"",
    ) -> None:
        self.wait_result = wait_result or {"StatusCode": 0}
        self.wait_raises = wait_raises
        self._stdout = stdout
        self._stderr = stderr
        self.killed = False
        self.removed: str | None = None
        self.wait_timeout: float | None = None

    def wait(self, *, timeout: float) -> dict[str, int]:
        self.wait_timeout = timeout
        if self.wait_raises:
            raise TimeoutError("simulated wall-clock expiry")
        return self.wait_result

    def kill(self) -> None:
        self.killed = True

    def logs(self, *, stdout: bool, stderr: bool) -> bytes:
        # Mirror the real API: one call per requested stream.
        assert stdout != stderr
        return self._stdout if stdout else self._stderr

    def remove(self, *, force: bool) -> None:
        self.removed = f"force={force}"


class FakeImages:
    def __init__(self, present: bool = True) -> None:
        self.present = present
        self.pulled: list[str] = []

    def get(self, image: str) -> object:
        if not self.present:
            from docker.errors import ImageNotFound

            raise ImageNotFound(f"no such image: {image}")
        return object()

    def pull(self, image: str) -> object:
        self.pulled.append(image)
        return object()


class FakeContainers:
    """Mimics ``docker_client.containers.run(...)`` and records the kwargs."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def run(self, image: str, **kwargs: object) -> FakeContainer:
        self.calls.append({"image": image, **kwargs})
        return self._container  # type: ignore[no-any-return]

    _container: FakeContainer


class FakeDocker:
    def __init__(self, container: FakeContainer, images: FakeImages | None = None) -> None:
        self._container = container
        self.images = images or FakeImages()
        self.containers = FakeContainers()
        self.containers._container = container
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _fake_docker(
    container: FakeContainer, images: FakeImages | None = None
) -> FakeDocker:
    return FakeDocker(container, images)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

DEFAULT_SPEC = SandboxSpec(command=["python", "-c", "pass"])


def _run(factory: FakeDocker, spec: SandboxSpec | None = None) -> SandboxResult:
    """Drive the sync core with the injected fake (async wrapper not needed)."""
    client = SandboxClient(client_factory=lambda: factory)
    return client._run_sync(spec or DEFAULT_SPEC)


def _kwargs(factory: FakeDocker, spec: SandboxSpec | None = None) -> dict[str, object]:
    _run(factory, spec)
    return factory.containers.calls[0]


# ---------------------------------------------------------------------------
# Security contract: what SandboxClient passes to Docker
# ---------------------------------------------------------------------------


def test_run_enforces_isolation_and_resource_caps() -> None:
    capture = _fake_docker(FakeContainer())
    result = _run(
        capture,
        SandboxSpec(
            command=["python", "-c", "pass"],
            env={"TASK_ID": "t1"},
            cpus=0.5,
            memory_mb=128,
            timeout_seconds=7.5,
        ),
    )
    kwargs = _kwargs(capture)
    assert result is not None
    assert kwargs["image"] == (
        "python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
    )
    # Isolation: no network, no privileges, no capabilities, non-root.
    assert kwargs["network_mode"] == "none"
    assert kwargs["read_only"] is True
    assert kwargs["privileged"] is False
    assert kwargs["cap_drop"] == ["ALL"]
    assert kwargs["security_opt"] == ["no-new-privileges:true"]
    assert kwargs["user"] == SANDBOX_USER
    # Resources: per-spec overrides of the settings defaults.
    assert kwargs["mem_limit"] == "128m"
    assert kwargs["nano_cpus"] == int(0.5 * 1_000_000_000)
    assert kwargs["pids_limit"] == sandbox.get_settings().sandbox_pids_limit
    # Secrets: the environment is exactly what the spec declared — nothing
    # from the host process is inherited.
    assert kwargs["environment"] == {"TASK_ID": "t1"}
    # No workspace → no bind mounts; work happens in the tmpfs /tmp.
    assert kwargs["volumes"] == {}
    assert kwargs["working_dir"] == "/tmp"


def test_run_mounts_writable_workspace_and_sets_working_dir(tmp_path: pathlib.Path) -> None:
    capture = _fake_docker(FakeContainer())
    workspace = tmp_path / "wf"
    _run(capture, SandboxSpec(command=["ls"], workspace=workspace))
    kwargs = capture.containers.calls[0]
    assert kwargs["working_dir"] == "/workspace"
    assert kwargs["volumes"] == {
        str(workspace.resolve()): {"bind": "/workspace", "mode": "rw"}
    }
    # The workspace directory was created for the mount and made writable for
    # the container's non-root user.
    assert workspace.is_dir()


def test_workspace_writable_false_mounts_read_only(tmp_path: pathlib.Path) -> None:
    capture = _fake_docker(FakeContainer())
    workspace = tmp_path / "wf"
    _run(
        capture,
        SandboxSpec(command=["ls"], workspace=workspace, workspace_writable=False),
    )
    assert capture.containers.calls[0]["volumes"] == {
        str(workspace.resolve()): {"bind": "/workspace", "mode": "ro"}
    }


def test_explicit_image_override_and_no_pull_when_present() -> None:
    capture = _fake_docker(FakeContainer())
    _run(capture, SandboxSpec(command=["ls"], image="pinned:1.2.3"))
    assert capture.containers.calls[0]["image"] == "pinned:1.2.3"
    assert capture.images.pulled == []  # present locally → no pull


def test_missing_image_is_pulled_once() -> None:
    capture = _fake_docker(FakeContainer(), images=FakeImages(present=False))
    _run(capture)
    assert capture.images.pulled == [
        "python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
    ]


# ---------------------------------------------------------------------------
# Failure paths
# ---------------------------------------------------------------------------


def test_timeout_kills_container_and_reports_timed_out() -> None:
    container = FakeContainer(wait_raises=True, stdout=b"partial output")
    capture = _fake_docker(container)
    result = _run(
        capture,
        SandboxSpec(
            command=["sleep", "999"], timeout_seconds=0.01, max_output_bytes=1000
        ),
    )
    assert container.wait_timeout == 0.01
    assert container.killed is True  # SIGKILL on the wall clock
    assert container.removed == "force=True"  # cleaned up even after the kill
    assert result.timed_out is True
    assert result.exit_code is None
    assert result.stdout == "partial output"  # output emitted before the kill


def test_output_is_capped_per_stream() -> None:
    capture = _fake_docker(FakeContainer(stdout=b"x" * 300, stderr=b"y" * 300))
    result = _run(capture, SandboxSpec(command=["ls"], max_output_bytes=100))
    assert result.stdout == "x" * 100 + "\n... [truncated at 100 bytes]"
    assert result.stderr == "y" * 100 + "\n... [truncated at 100 bytes]"
    assert result.exit_code == 0
    assert result.timed_out is False


def test_success_captures_exit_code_and_cleans_up() -> None:
    container = FakeContainer(wait_result={"StatusCode": 3}, stdout=b"ok")
    capture = _fake_docker(container)
    result = _run(capture)
    assert result.exit_code == 3
    assert result.timed_out is False
    assert container.removed == "force=True"


def test_unreachable_docker_raises_sandbox_unavailable() -> None:
    def broken_factory() -> object:
        raise OSError("no docker socket")

    client = SandboxClient(client_factory=broken_factory)
    with pytest.raises(SandboxUnavailableError):
        client._run_sync(DEFAULT_SPEC)


def test_run_is_async_and_does_not_touch_the_loop() -> None:
    capture = _fake_docker(FakeContainer(stdout=b"hi"))
    client = SandboxClient(client_factory=lambda: capture)
    result = asyncio.run(client.run(SandboxSpec(command=["ls"])))
    assert result.stdout == "hi"


def test_process_wide_client_is_a_singleton() -> None:
    first = sandbox.get_sandbox_client()
    assert sandbox.get_sandbox_client() is first
    sandbox.close_sandbox_client()
    assert sandbox.get_sandbox_client() is not first
    sandbox.close_sandbox_client()

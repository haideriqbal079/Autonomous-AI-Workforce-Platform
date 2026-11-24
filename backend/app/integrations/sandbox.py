"""Docker sandbox runner: the hard execution boundary for untrusted code.

Generated code NEVER runs in-process or on the host. Every execution is a
fresh, hardened container (docs/ARCHITECTURE.md §2/§6, docs/TOOLS_AND_MCP.md):

- pinned image (config; default ``python:3.12-slim``), pulled on demand
- no network: ``network_mode="none"``
- read-only root filesystem + size-capped ``tmpfs`` ``/tmp``; only the
  per-execution workspace directory is bind-mounted (rw so generated code can
  write outputs — scoped to that one directory)
- non-root user (``65534:65534``), all capabilities dropped,
  ``no-new-privileges``
- CPU quota, memory cap, pids limit, wall-clock timeout (forced SIGKILL)
- empty environment: only explicitly-passed variables reach the container;
  host env (API keys, DB URLs) can never leak in
- stdout/stderr captured separately, byte-capped, returned with exit code
- container always removed (even on timeout or client error)

Agents only ever see ``SandboxClient.run(spec) -> SandboxResult``; the docker
SDK is imported lazily inside this module so nothing else imports it, and the
client itself is injectable for tests (``client_factory``).
"""

from __future__ import annotations

import asyncio
import logging
import os
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

WORKSPACE_MOUNT_POINT = "/workspace"
SANDBOX_USER = "65534:65534"  # nobody:nogroup inside the container


class SandboxError(RuntimeError):
    """The sandbox execution could not be performed (infrastructure failure)."""


class SandboxUnavailableError(SandboxError):
    """Docker is unreachable (daemon down, socket missing, SDK failure)."""


@dataclass(frozen=True)
class SandboxSpec:
    """One execution request. ``command`` is argv — never a shell string."""

    command: list[str]
    # Host directory bind-mounted at WORKSPACE_MOUNT_POINT (read-only rootfs
    # means generated code can only write inside this directory).
    workspace: Path | None = None
    workspace_writable: bool = True
    # Explicit environment variables ONLY; the host environment is never
    # inherited (secrets stay in the worker process).
    env: dict[str, str] = field(default_factory=dict)
    # Per-execution overrides of the settings defaults (None = use settings).
    image: str | None = None
    cpus: float | None = None
    memory_mb: int | None = None
    timeout_seconds: float | None = None
    max_output_bytes: int | None = None


@dataclass(frozen=True)
class SandboxResult:
    """Captured execution outcome. ``exit_code is None`` ⇒ killed on timeout."""

    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool
    duration_ms: int


class SandboxClient:
    """Runs hardened containers. One client per process; ``run`` is async
    (docker-py is sync and would otherwise block the worker's event loop)."""

    def __init__(self, client_factory: Callable[[], Any] | None = None) -> None:
        self._client_factory = client_factory
        self._client: Any | None = None

    async def run(self, spec: SandboxSpec) -> SandboxResult:
        return await asyncio.to_thread(self._run_sync, spec)

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    # -- synchronous core (runs in a worker thread) ---------------------------------

    def _docker(self) -> Any:
        if self._client is None:
            import docker  # lazy: only this module touches the docker SDK

            factory = self._client_factory or docker.from_env
            try:
                self._client = factory()
            except (OSError, ConnectionError) as exc:
                raise SandboxUnavailableError(f"Docker unavailable: {exc}") from exc
        return self._client

    def _run_sync(self, spec: SandboxSpec) -> SandboxResult:
        settings = get_settings()
        image = spec.image or settings.sandbox_image
        cpus = spec.cpus if spec.cpus is not None else settings.sandbox_cpus
        memory_mb = (
            spec.memory_mb if spec.memory_mb is not None else settings.sandbox_memory_mb
        )
        timeout = (
            spec.timeout_seconds
            if spec.timeout_seconds is not None
            else settings.sandbox_timeout_seconds
        )
        max_output_bytes = (
            spec.max_output_bytes
            if spec.max_output_bytes is not None
            else settings.sandbox_max_output_bytes
        )

        docker_client = self._docker()
        self._ensure_image(docker_client, image)
        container = docker_client.containers.run(
            image,
            command=list(spec.command),
            detach=True,
            # -- isolation: no network, no privileges, no capabilities ---------
            network_mode="none",
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            privileged=False,
            user=SANDBOX_USER,
            # -- filesystem: read-only rootfs, size-capped tmpfs, one workspace --
            read_only=True,
            tmpfs={"/tmp": "size=64m,noexec,nosuid,nodev"},
            volumes=self._workspace_volumes(spec),
            working_dir=WORKSPACE_MOUNT_POINT if spec.workspace is not None else "/tmp",
            # -- resources ------------------------------------------------------
            mem_limit=f"{memory_mb}m",
            nano_cpus=int(cpus * 1_000_000_000),
            pids_limit=settings.sandbox_pids_limit,
            # -- environment: explicit only, never inherited --------------------
            environment=dict(spec.env),
        )
        started = time.monotonic()
        try:
            exit_code, timed_out = self._wait(container, timeout)
            stdout, stderr = self._logs(container, max_output_bytes)
        finally:
            self._remove(container)
        result = SandboxResult(
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            timed_out=timed_out,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        logger.info(
            "sandbox execution finished",
            extra=log_extra(
                image=image,
                exit_code=result.exit_code,
                timed_out=timed_out,
                duration_ms=result.duration_ms,
            ),
        )
        return result

    def _ensure_image(self, docker_client: Any, image: str) -> None:
        """Pull the pinned image once if it is not present locally."""
        try:
            docker_client.images.get(image)
        except Exception:  # noqa: BLE001  # SDK raises several error types here
            logger.info("pulling sandbox image", extra=log_extra(image=image))
            try:
                docker_client.images.pull(image)
            except Exception as exc:  # noqa: BLE001
                raise SandboxUnavailableError(
                    f"sandbox image {image!r} unavailable: {exc}"
                ) from exc

    def _workspace_volumes(self, spec: SandboxSpec) -> dict[str, dict[str, str]]:
        if spec.workspace is None:
            return {}
        self._prepare_workspace(spec.workspace, writable=spec.workspace_writable)
        mode = "rw" if spec.workspace_writable else "ro"
        return {str(spec.workspace.resolve()): {"bind": WORKSPACE_MOUNT_POINT, "mode": mode}}

    @staticmethod
    def _prepare_workspace(workspace: Path, *, writable: bool) -> None:
        """Create the directory and, for writable workspaces, make it
        traversable/writable for the container's non-root user (uid 65534)."""
        workspace.mkdir(parents=True, exist_ok=True)
        if writable:
            try:
                current = stat.S_IMODE(os.stat(workspace).st_mode)
                os.chmod(workspace, current | stat.S_IRWXU | stat.S_IRWXG | stat.S_IRWXO)
            except OSError as exc:
                # Windows FAT/OneDrive quirks: bind mounts are permissive there.
                logger.warning(
                    "could not relax workspace permissions",
                    extra=log_extra(error=str(exc)),
                )

    @staticmethod
    def _wait(container: Any, timeout: float) -> tuple[int | None, bool]:
        """Wait for completion, SIGKILLing the container on wall-clock timeout.

        ``container.wait(timeout=...)`` surfaces the HTTP read-timeout as a
        request exception (docker-py does not type it narrowly), so any wait
        failure is treated as a timeout: the container is killed and the
        outcome is conservatively recorded as ``timed_out``. A kill of an
        already-dead container raises ``APIError`` and is swallowed (logged).
        """
        try:
            status = container.wait(timeout=timeout)
            return int(status.get("StatusCode", 0)), False
        except Exception as exc:  # noqa: BLE001  # see comment above
            logger.warning(
                "sandbox execution hit its wall clock; killing",
                extra=log_extra(timeout_seconds=timeout, error=str(exc)),
            )
            try:
                container.kill()
            except Exception as kill_exc:  # noqa: BLE001  # container already dead
                logger.warning(
                    "sandbox kill failed (container already gone?)",
                    extra=log_extra(error=str(kill_exc)),
                )
            return None, True

    @staticmethod
    def _logs(container: Any, max_output_bytes: int) -> tuple[str, str]:
        # Two calls: docker-py's `logs()` has no demux option (that's exec_run);
        # requesting each stream separately returns clean bytes per stream.
        stdout = container.logs(stdout=True, stderr=False)
        stderr = container.logs(stdout=False, stderr=True)
        return (
            SandboxClient._cap(stdout, max_output_bytes),
            SandboxClient._cap(stderr, max_output_bytes),
        )

    @staticmethod
    def _cap(data: Any, max_output_bytes: int) -> str:
        raw: bytes = data or b""
        truncated = raw[:max_output_bytes]
        text = truncated.decode("utf-8", errors="replace")
        if len(raw) > max_output_bytes:
            text += f"\n... [truncated at {max_output_bytes} bytes]"
        return text

    @staticmethod
    def _remove(container: Any) -> None:
        try:
            container.remove(force=True)
        except Exception as exc:  # noqa: BLE001  # best-effort cleanup
            logger.warning(
                "sandbox container cleanup failed",
                extra=log_extra(error=str(exc)),
            )


# -- process-wide client (mirrors the other integrations' lifecycle) --------------

_client: SandboxClient | None = None


def get_sandbox_client() -> SandboxClient:
    global _client
    if _client is None:
        _client = SandboxClient()
    return _client


def close_sandbox_client() -> None:
    """Drop the process-wide client (docker-py's close is synchronous)."""
    global _client
    if _client is not None:
        _client.close()
        _client = None

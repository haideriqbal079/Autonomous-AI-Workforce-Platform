"""``filesystem`` MCP server: scoped read/write inside the project workspace.

The scope is a hard boundary, not a convention: every path is resolved and must
remain under ``MCP_FILESYSTEM_ROOT`` (traversal, absolute paths and symlink
escapes are rejected). Writes are capped and create parent directories only
inside the root. The registry classifies ``write_file`` as
``approval_required``; this server enforces the path boundary regardless.
"""

from __future__ import annotations

import os
from pathlib import Path, PureWindowsPath
from typing import Any

from app.mcp_servers._stdio import ServerSpec, ServerTool, serve

DEFAULT_ROOT = "data/workspace"
MAX_READ_BYTES = 200_000
MAX_WRITE_BYTES = 200_000
MAX_LIST_ENTRIES = 200


def _root() -> Path:
    return Path(os.environ.get("MCP_FILESYSTEM_ROOT", DEFAULT_ROOT)).resolve()


def _resolve(relative: Any, *, allow_root: bool = False) -> tuple[Path, str]:
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("path must be a non-empty relative path")
    candidate_input = Path(relative)
    if (
        candidate_input.is_absolute()
        or candidate_input.drive
        # POSIX Path does not treat "C:/..." as absolute; reject Windows drives
        # explicitly so the scope check behaves the same on every host.
        or PureWindowsPath(relative).drive
        or relative.startswith("~")
    ):
        raise ValueError("absolute and home-relative paths are not allowed")
    root = _root()
    candidate = (root / candidate_input).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError("path escapes the workspace root")
    if candidate == root and not allow_root:
        raise ValueError("path must name a file inside the workspace")
    return candidate, candidate.relative_to(root).as_posix()


def read_file(arguments: dict[str, Any]) -> dict[str, Any]:
    path, relative = _resolve(arguments.get("path"))
    if not path.is_file():
        raise ValueError(f"not a file: {relative}")
    max_bytes = min(int(arguments.get("max_bytes", MAX_READ_BYTES)), MAX_READ_BYTES)
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    data = path.read_bytes()
    return {
        "path": relative,
        "content": data[:max_bytes].decode("utf-8", errors="replace"),
        "truncated": len(data) > max_bytes,
        "bytes": len(data),
    }


def write_file(arguments: dict[str, Any]) -> dict[str, Any]:
    path, relative = _resolve(arguments.get("path"))
    content = arguments.get("content")
    if not isinstance(content, str):
        raise ValueError("content must be a string")
    data = content.encode("utf-8")
    if len(data) > MAX_WRITE_BYTES:
        raise ValueError(f"content exceeds {MAX_WRITE_BYTES} bytes")
    created = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Re-check after mkdir: a symlinked parent could otherwise redirect the write.
    if not path.parent.resolve().is_relative_to(_root()):
        raise ValueError("path escapes the workspace root")
    path.write_bytes(data)
    return {"path": relative, "bytes": len(data), "created": created}


def list_dir(arguments: dict[str, Any]) -> dict[str, Any]:
    path, relative = _resolve(arguments.get("path", "."), allow_root=True)
    if not path.is_dir():
        raise ValueError(f"not a directory: {relative}")
    entries: list[dict[str, Any]] = []
    for child in sorted(path.iterdir(), key=lambda item: item.name):
        if len(entries) >= MAX_LIST_ENTRIES:
            break
        entries.append(
            {
                "name": child.name,
                "type": "dir" if child.is_dir() else "file",
                "size": child.stat().st_size if child.is_file() else None,
            }
        )
    return {"path": relative, "entries": entries, "truncated": len(entries) >= MAX_LIST_ENTRIES}


SERVER = ServerSpec(
    name="filesystem",
    version="0.1.0",
    tools=(
        ServerTool(
            name="read_file",
            description="Read a UTF-8 text file inside the project workspace.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_bytes": {"type": "integer", "minimum": 1},
                },
                "required": ["path"],
            },
            handler=read_file,
        ),
        ServerTool(
            name="write_file",
            description="Write a UTF-8 text file inside the project workspace.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
            handler=write_file,
        ),
        ServerTool(
            name="list_dir",
            description="List files and directories inside the project workspace.",
            input_schema={
                "type": "object",
                "properties": {"path": {"type": "string", "default": "."}},
            },
            handler=list_dir,
        ),
    ),
)


def main() -> None:
    serve(SERVER)


if __name__ == "__main__":
    main()

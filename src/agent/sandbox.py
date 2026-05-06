"""Docker-backed sandbox for running untrusted Python code.

The sandbox is a single persistent container per task. The agent calls
``run_python`` repeatedly; files written to ``/workspace`` survive between
calls (they live on the host as a bind mount). When the context manager
exits, the container is killed and removed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import docker
from docker.errors import APIError, ImageNotFound, NotFound
from docker.types import Ulimit


@dataclass
class FileInfo:
    name: str
    size: int
    mtime: float


@dataclass
class ExecutionResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool
    new_files: list[FileInfo] = field(default_factory=list)


_STDIO_LIMIT = 8000
_SCRIPT_NAME = "_run.py"


class SandboxError(RuntimeError):
    pass


class Sandbox:
    def __init__(
        self,
        image: str,
        workspace: Path,
        network: bool = False,
        mem_mb: int = 512,
        cpus: float = 1.0,
    ) -> None:
        self.image = image
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        # Make sure the in-container `agent` user (uid 1000) can write here.
        self.workspace.chmod(0o777)
        self.network = network
        self.mem_mb = mem_mb
        self.cpus = cpus
        self._client: Optional[docker.DockerClient] = None
        self._container = None
        self._snapshot: dict[str, float] = {}

    # ---- lifecycle -----------------------------------------------------

    def __enter__(self) -> "Sandbox":
        try:
            self._client = docker.from_env()
            self._client.ping()
        except Exception as e:
            raise SandboxError(
                "Cannot reach the Docker daemon. Is Docker running?"
            ) from e

        try:
            self._client.images.get(self.image)
        except ImageNotFound as e:
            raise SandboxError(
                f"Sandbox image {self.image!r} not found. Build it first "
                f"(see scripts/build_image.sh)."
            ) from e

        self._container = self._client.containers.run(
            self.image,
            command=["sleep", "infinity"],
            detach=True,
            network_mode="bridge" if self.network else "none",
            mem_limit=f"{self.mem_mb}m",
            memswap_limit=f"{self.mem_mb}m",
            nano_cpus=int(self.cpus * 1_000_000_000),
            pids_limit=128,
            read_only=True,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
            user="agent",
            tmpfs={"/tmp": "size=64m,mode=1777"},
            volumes={
                str(self.workspace): {"bind": "/workspace", "mode": "rw"},
            },
            working_dir="/workspace",
            ulimits=[Ulimit(name="nofile", soft=256, hard=256)],
            auto_remove=False,
        )
        self._snapshot_workspace()
        return self

    def __exit__(self, *exc) -> None:
        c = self._container
        self._container = None
        if c is None:
            return
        try:
            c.kill()
        except (APIError, NotFound):
            pass
        try:
            c.remove(force=True)
        except (APIError, NotFound):
            pass

    # ---- workspace helpers --------------------------------------------

    def _resolve_inside(self, relpath: str) -> Path:
        target = (self.workspace / relpath).resolve()
        try:
            target.relative_to(self.workspace)
        except ValueError as e:
            raise ValueError(f"Path escapes workspace: {relpath!r}") from e
        return target

    def _snapshot_workspace(self) -> None:
        snap: dict[str, float] = {}
        for p in self.workspace.rglob("*"):
            if p.is_file():
                snap[str(p.relative_to(self.workspace))] = p.stat().st_mtime
        self._snapshot = snap

    def _new_files_since_snapshot(self) -> list[FileInfo]:
        out: list[FileInfo] = []
        for p in self.workspace.rglob("*"):
            if not p.is_file():
                continue
            rel = str(p.relative_to(self.workspace))
            if rel == _SCRIPT_NAME:
                continue
            old = self._snapshot.get(rel)
            stat = p.stat()
            if old is None or stat.st_mtime > old + 1e-3:
                out.append(FileInfo(name=rel, size=stat.st_size, mtime=stat.st_mtime))
        return sorted(out, key=lambda f: f.name)

    @staticmethod
    def _truncate(s: str, limit: int) -> str:
        if len(s) <= limit:
            return s
        # Preserve the tail (where stack traces live). Keep ~25% from the head,
        # the rest from the tail.
        head_keep = limit // 4
        tail_keep = limit - head_keep - 60
        return (
            s[:head_keep]
            + f"\n... [truncated {len(s) - limit} chars] ...\n"
            + s[-tail_keep:]
        )

    # ---- public API ----------------------------------------------------

    def write_file(self, relpath: str, content: str | bytes) -> None:
        target = self._resolve_inside(relpath)
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            target.write_text(content)
        else:
            target.write_bytes(content)

    def list_workspace(self) -> list[FileInfo]:
        out: list[FileInfo] = []
        for p in self.workspace.rglob("*"):
            if p.is_file():
                rel = str(p.relative_to(self.workspace))
                if rel == _SCRIPT_NAME:
                    continue
                stat = p.stat()
                out.append(FileInfo(name=rel, size=stat.st_size, mtime=stat.st_mtime))
        return sorted(out, key=lambda f: f.name)

    def read_file(self, relpath: str, max_bytes: int = 200_000) -> bytes:
        target = self._resolve_inside(relpath)
        if not target.is_file():
            raise FileNotFoundError(relpath)
        with target.open("rb") as f:
            return f.read(max_bytes)

    def run_python(self, code: str, timeout: int = 30) -> ExecutionResult:
        if self._container is None or self._client is None:
            raise SandboxError("Sandbox is not started; use `with Sandbox(...) as sbx`")

        self._snapshot_workspace()
        (self.workspace / _SCRIPT_NAME).write_text(code)

        # `timeout` from coreutils is in python:3.11-slim. SIGTERM at the
        # deadline, SIGKILL 2s later if the process refuses to die.
        cmd = [
            "timeout",
            "--kill-after=2",
            "--signal=TERM",
            str(timeout),
            "python",
            f"/workspace/{_SCRIPT_NAME}",
        ]

        api = self._client.api
        exec_id = api.exec_create(
            self._container.id,
            cmd=cmd,
            stdout=True,
            stderr=True,
            workdir="/workspace",
        )["Id"]

        start = time.monotonic()
        host_deadline = start + timeout + 10  # belt-and-suspenders
        stdout_chunks: list[bytes] = []
        stderr_chunks: list[bytes] = []

        stream = api.exec_start(exec_id, stream=True, demux=True)
        try:
            for chunk in stream:
                if time.monotonic() > host_deadline:
                    break
                if not chunk:
                    continue
                out, err = chunk
                if out:
                    stdout_chunks.append(out)
                if err:
                    stderr_chunks.append(err)
        finally:
            close = getattr(stream, "close", None)
            if close:
                try:
                    close()
                except Exception:
                    pass

        duration = time.monotonic() - start

        # Wait briefly for docker to finalise the exit code.
        exit_code: Optional[int] = None
        for _ in range(20):
            info = api.exec_inspect(exec_id)
            if not info.get("Running", False):
                exit_code = info.get("ExitCode")
                break
            time.sleep(0.05)
        if exit_code is None:
            exit_code = -1

        # `timeout` exits 124 on SIGTERM, 137 on SIGKILL.
        timed_out = exit_code in (124, 137)

        stdout = b"".join(stdout_chunks).decode("utf-8", errors="replace")
        stderr = b"".join(stderr_chunks).decode("utf-8", errors="replace")
        stdout = self._truncate(stdout, _STDIO_LIMIT)
        stderr = self._truncate(stderr, _STDIO_LIMIT)

        return ExecutionResult(
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            duration_s=duration,
            timed_out=timed_out,
            new_files=self._new_files_since_snapshot(),
        )

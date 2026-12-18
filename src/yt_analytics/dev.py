"""Unified local development runner (`yt dev`) for Signal V3.1.

Manages FastAPI backend (`[API]`), React/Vite frontend (`[WEB]`), and optional ingestion
scheduler (`[SCHEDULER]`) from a single terminal with cross-platform graceful shutdown.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TextIO

from .api import validate_api_key_format
from .config import load_compliance_config, load_scheduler_config
from .db import DatabaseIsolationError, assert_db_mode, connect
from .demo import seed, seed_v3_trajectories, seed_v4_niches
from .niche_pipeline import run_niche_analysis


class DevStartupError(RuntimeError):
    """Raised when prerequisites, ports, or child processes fail during `yt dev` startup."""


@dataclass(frozen=True)
class DevOptions:
    db_path: Path
    demo: bool = False
    no_scheduler: bool = False
    no_browser: bool = False
    host: str = "127.0.0.1"
    api_port: int = 8000
    web_port: int = 5173
    startup_timeout_seconds: float = 30.0

    @property
    def run_scheduler(self) -> bool:
        return (not self.demo) and (not self.no_scheduler)

    @property
    def api_url(self) -> str:
        return f"http://{self.host}:{self.api_port}"

    @property
    def web_url(self) -> str:
        return f"http://{self.host}:{self.web_port}"


@dataclass(frozen=True)
class ProcessSpec:
    name: str
    cmd: list[str]
    cwd: Path
    env: dict[str, str]


def find_project_root(start: Path | None = None) -> Path:
    """Locate the Signal project root containing `frontend/package.json`."""
    candidates = []
    if start is not None:
        candidates.append(Path(start).resolve())
    candidates.append(Path(__file__).resolve().parents[2])
    candidates.append(Path.cwd().resolve())

    for base in candidates:
        if (base / "frontend" / "package.json").is_file():
            return base
        if (base / "yt-foundation" / "frontend" / "package.json").is_file():
            return base / "yt-foundation"
    return Path(__file__).resolve().parents[2]


def find_npm_executable() -> str | None:
    """Locate the npm executable cleanly across Windows, macOS, and Linux."""
    if sys.platform == "win32":
        return shutil.which("npm.cmd") or shutil.which("npm")
    return shutil.which("npm")


def is_port_in_use(host: str, port: int) -> bool:
    """Return True if a TCP listener is already bound to (host, port)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        if sock.connect_ex((host, port)) == 0:
            return True
    # Also test binding directly to catch wildcard/IPv4 listeners.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
            return False
        except OSError:
            return True


def resolve_dev_db_path(
    project_root: Path,
    explicit_db: str | None,
    *,
    demo: bool,
) -> Path:
    """Resolve and validate the SQLite database path for `yt dev`."""
    if explicit_db:
        raw = explicit_db
    elif demo:
        raw = "data/demo.sqlite"
    else:
        raw = os.getenv("YT_DATABASE_PATH", "data/youtube.sqlite")

    path = Path(raw)
    if not path.is_absolute():
        path = (project_root / path).resolve()

    if demo and "demo" not in path.stem.lower():
        raise DevStartupError(
            f"Demo mode requires a database filename containing 'demo' to keep synthetic data "
            f"isolated from live data (got: {path})."
        )
    if (not demo) and "demo" in path.stem.lower():
        raise DevStartupError(
            f"Live mode refuses to use a demo database filename ({path}). "
            "Pass --demo to run in isolated demo mode, or target a live database path."
        )
    return path


def ensure_demo_database(db_path: Path) -> bool:
    """Ensure the isolated synthetic V3 demo database exists without overwriting existing data.

    Returns True if newly seeded, False if an existing populated demo database was reused.
    """
    if "demo" not in db_path.stem.lower():
        raise DevStartupError(
            "Refusing to seed synthetic data into a non-demo database filename."
        )
    already_exists = db_path.exists()
    conn = connect(db_path, prune_expired=False)
    try:
        video_count = int(conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0])
        if already_exists and video_count > 0:
            return False
        seed(conn)
        seed_v3_trajectories(conn)
        seed_v4_niches(conn)
        run_niche_analysis(conn, allow_derived_metrics=True, trigger_source="demo")
        return True
    finally:
        conn.close()


def validate_prerequisites(
    project_root: Path,
    options: DevOptions,
    *,
    port_checker: Callable[[str, int], bool] = is_port_in_use,
    npm_finder: Callable[[], str | None] = find_npm_executable,
) -> str:
    """Validate Python/frontend dependencies, directories, and port availability.

    Returns the resolved npm executable path.
    """
    frontend_dir = project_root / "frontend"
    if not (frontend_dir / "package.json").is_file():
        raise DevStartupError(
            f"Frontend directory not found at {frontend_dir}. "
            "Run `yt dev` from the Signal repository or verify the frontend/ folder exists."
        )

    npm_bin = npm_finder()
    if not npm_bin:
        raise DevStartupError(
            "Node.js / npm was not found on PATH. Install Node.js 20+ and retry `yt dev`."
        )

    if not (frontend_dir / "node_modules").is_dir():
        raise DevStartupError(
            f"Frontend dependencies are not installed ({frontend_dir / 'node_modules'} missing). "
            f"Run: cd {frontend_dir} && npm install"
        )

    for module_name in ("fastapi", "uvicorn"):
        if importlib.util.find_spec(module_name) is None:
            raise DevStartupError(
                f"Python dependency '{module_name}' is missing in {sys.executable}. "
                'Run: python -m pip install -e ".[dev]"'
            )

    if port_checker(options.host, options.api_port):
        raise DevStartupError(
            f"Backend port {options.api_port} on {options.host} is already in use. "
            f"Stop the process using port {options.api_port} or pass --api-port <port>."
        )

    if port_checker(options.host, options.web_port):
        raise DevStartupError(
            f"Frontend port {options.web_port} on {options.host} is already in use. "
            f"Stop the process using port {options.web_port} or pass --web-port <port>."
        )

    return npm_bin


def build_process_specs(
    project_root: Path,
    options: DevOptions,
    *,
    npm_bin: str,
    python_exe: str | None = None,
    base_env: dict[str, str] | None = None,
) -> list[ProcessSpec]:
    """Construct ProcessSpec definitions for [API], [WEB], and optional [SCHEDULER]."""
    py = python_exe or sys.executable
    env_base = dict(os.environ if base_env is None else base_env)
    env_base["PYTHONUNBUFFERED"] = "1"
    # Keep database path consistent across all child processes.
    env_base["YT_DATABASE_PATH"] = str(options.db_path)

    api_cmd = [
        py,
        "-m",
        "signal_api",
        "--db",
        str(options.db_path),
        "--host",
        options.host,
        "--port",
        str(options.api_port),
    ]
    if options.demo:
        # Synthetic derived analytics are enabled ONLY in isolated demo mode.
        api_cmd.append("--allow-derived-metrics")

    api_env = dict(env_base)
    if options.demo:
        api_env["YT_ALLOW_DERIVED_METRICS"] = "true"

    web_cmd = [
        npm_bin,
        "run",
        "dev",
        "--",
        "--host",
        options.host,
        "--port",
        str(options.web_port),
        "--strictPort",
    ]
    web_env = dict(env_base)
    web_env["SIGNAL_API_TARGET"] = options.api_url

    specs = [
        ProcessSpec(name="API", cmd=api_cmd, cwd=project_root, env=api_env),
        ProcessSpec(name="WEB", cmd=web_cmd, cwd=project_root / "frontend", env=web_env),
    ]

    if options.run_scheduler:
        sched_cmd = [
            py,
            "-m",
            "yt_analytics",
            "--db",
            str(options.db_path),
            "schedule",
        ]
        specs.append(
            ProcessSpec(name="SCHEDULER", cmd=sched_cmd, cwd=project_root, env=dict(env_base))
        )

    return specs


def _url_is_ready(url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _popen_kwargs(spec: ProcessSpec) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "cwd": str(spec.cwd),
        "env": spec.env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "bufsize": 1,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return kwargs


def terminate_process_tree(proc: subprocess.Popen, *, timeout: float = 5.0) -> None:
    """Gracefully terminate a child process and its descendants without leaving orphans."""
    if proc.poll() is not None:
        return

    if sys.platform == "win32":
        try:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        except (OSError, ValueError):
            try:
                proc.terminate()
            except OSError:
                pass
        try:
            proc.wait(timeout=min(timeout, 2.0))
            return
        except subprocess.TimeoutExpired:
            pass
        # Ensure npm.cmd -> node.exe / uvicorn child trees are terminated cleanly.
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=5.0,
            )
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (OSError, ProcessLookupError):
            try:
                proc.terminate()
            except OSError:
                pass
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (OSError, ProcessLookupError):
                try:
                    proc.kill()
                except OSError:
                    pass
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                pass


class DevProcessManager:
    """Coordinates starting, log streaming, health checking, and stopping Signal processes."""

    def __init__(
        self,
        specs: list[ProcessSpec],
        options: DevOptions,
        *,
        demo_newly_seeded: bool = False,
        popen_factory: Callable[..., Any] = subprocess.Popen,
        url_checker: Callable[[str], bool] = _url_is_ready,
        browser_opener: Callable[[str], Any] = webbrowser.open,
        terminator: Callable[[Any], None] = terminate_process_tree,
        output: TextIO | None = None,
    ):
        self.specs = specs
        self.options = options
        self.demo_newly_seeded = demo_newly_seeded
        self._popen = popen_factory
        self._url_checker = url_checker
        self._browser_opener = browser_opener
        self._terminator = terminator
        self._output = output or sys.stdout
        self._print_lock = threading.Lock()
        self._procs: list[tuple[ProcessSpec, Any]] = []
        self._stop_event = threading.Event()
        self._shutting_down = False

    def _emit(self, prefix: str, line: str) -> None:
        with self._print_lock:
            self._output.write(f"[{prefix}] {line.rstrip()}\n")
            self._output.flush()

    def _stream_output(self, name: str, stream: Any) -> None:
        if stream is None:
            return
        try:
            for line in iter(stream.readline, ""):
                if not line:
                    break
                self._emit(name, line)
        except (OSError, ValueError):
            pass

    def _start_all(self) -> None:
        for spec in self.specs:
            try:
                proc = self._popen(spec.cmd, **_popen_kwargs(spec))
            except OSError as exc:
                self.shutdown()
                raise DevStartupError(f"Failed to start [{spec.name}]: {exc}") from exc
            self._procs.append((spec, proc))
            thread = threading.Thread(
                target=self._stream_output,
                args=(spec.name, getattr(proc, "stdout", None)),
                daemon=True,
            )
            thread.start()

    def _check_for_early_exit(self) -> None:
        for spec, proc in self._procs:
            code = proc.poll()
            if code is not None:
                raise DevStartupError(
                    f"[{spec.name}] exited unexpectedly during startup with exit code {code}."
                )

    def wait_until_ready(self) -> None:
        deadline = time.monotonic() + self.options.startup_timeout_seconds
        api_health_url = f"{self.options.api_url}/api/health"
        web_url = self.options.web_url
        api_ready = False
        web_ready = False

        while time.monotonic() < deadline and not self._stop_event.is_set():
            self._check_for_early_exit()
            if not api_ready and self._url_checker(api_health_url):
                api_ready = True
            if not web_ready and self._url_checker(web_url):
                web_ready = True
            if api_ready and web_ready:
                return
            time.sleep(0.25)

        if self._stop_event.is_set():
            return

        missing = []
        if not api_ready:
            missing.append(f"Backend ({api_health_url})")
        if not web_ready:
            missing.append(f"Frontend ({web_url})")
        raise DevStartupError(
            f"Timed out after {self.options.startup_timeout_seconds:.0f}s waiting for: "
            + ", ".join(missing)
        )

    def print_summary(self) -> None:
        mode_label = (
            "Demo (isolated synthetic V3)"
            if self.options.demo
            else "Live"
        )
        if self.options.demo:
            db_note = "newly seeded" if self.demo_newly_seeded else "reused existing"
            sched_label = "Disabled (demo mode)"
            compliance_label = "Synthetic demo derived analytics enabled (isolated)"
        else:
            db_note = "configured database"
            if self.options.run_scheduler:
                scfg = load_scheduler_config()
                sched_label = (
                    f"Running (refresh {scfg.refresh_interval_hours:g}h / "
                    f"discover {scfg.discover_interval_hours:g}h)"
                )
            else:
                sched_label = "Disabled (--no-scheduler)"
            comp = load_compliance_config()
            compliance_label = (
                f"Derived metrics {'enabled' if comp.allow_derived_metrics else 'disabled (default)'}, "
                f"retention {comp.effective_retention_days}d"
            )

        lines = [
            "",
            "============================================================",
            "  Signal V4.1 — Local Development Environment Ready",
            "============================================================",
            f"  Mode       : {mode_label}",
            f"  Frontend   : {self.options.web_url}",
            f"  Backend    : {self.options.api_url}",
            f"  Database   : {self.options.db_path} ({db_note})",
            f"  Scheduler  : {sched_label}",
            f"  Compliance : {compliance_label}",
            "  Press Ctrl+C to stop all services cleanly.",
            "============================================================",
            "",
        ]
        with self._print_lock:
            self._output.write("\n".join(lines) + "\n")
            self._output.flush()

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        self._stop_event.set()
        for spec, proc in reversed(self._procs):
            if proc.poll() is None:
                self._emit("SIGNAL", f"Stopping [{spec.name}]...")
                self._terminator(proc)

    def run(self) -> int:
        prev_signals: dict[int, Any] = {}
        if threading.current_thread() is threading.main_thread():
            def _handle_stop(_signum, _frame):
                self._stop_event.set()

            sig_list = [signal.SIGINT, signal.SIGTERM]
            if hasattr(signal, "SIGBREAK"):
                sig_list.append(signal.SIGBREAK)
            for sig in sig_list:
                try:
                    prev_signals[sig] = signal.getsignal(sig)
                    signal.signal(sig, _handle_stop)
                except (ValueError, OSError):
                    pass

        try:
            self._start_all()
            self.wait_until_ready()
            if self._stop_event.is_set():
                return 0

            self.print_summary()
            if not self.options.no_browser:
                try:
                    self._browser_opener(self.options.web_url)
                except Exception:
                    pass

            while not self._stop_event.is_set():
                for spec, proc in self._procs:
                    code = proc.poll()
                    if code is not None:
                        self._emit(
                            "SIGNAL",
                            f"[{spec.name}] exited unexpectedly with code {code}. Shutting down...",
                        )
                        return code if code != 0 else 1
                time.sleep(0.25)
            return 0
        except KeyboardInterrupt:
            return 0
        finally:
            self.shutdown()
            if threading.current_thread() is threading.main_thread():
                for sig, prev in prev_signals.items():
                    try:
                        signal.signal(sig, prev)
                    except (ValueError, OSError):
                        pass


def run_dev(
    *,
    explicit_db: str | None = None,
    demo: bool = False,
    no_scheduler: bool = False,
    no_browser: bool = False,
    host: str = "127.0.0.1",
    api_port: int = 8000,
    web_port: int = 5173,
    project_root: Path | None = None,
) -> int:
    """High-level entry point for `yt dev`."""
    root = find_project_root(project_root)
    db_path = resolve_dev_db_path(root, explicit_db, demo=demo)
    options = DevOptions(
        db_path=db_path,
        demo=demo,
        no_scheduler=no_scheduler,
        no_browser=no_browser,
        host=host,
        api_port=api_port,
        web_port=web_port,
    )

    npm_bin = validate_prerequisites(root, options)

    demo_newly_seeded = False
    if demo:
        demo_newly_seeded = ensure_demo_database(db_path)
    else:
        # Ensure live SQLite schema exists, enforce mode isolation, and validate credentials.
        try:
            conn = connect(db_path, prune_expired=False)
            try:
                assert_db_mode(conn, "live", db_path=db_path)
            finally:
                conn.close()
        except DatabaseIsolationError as exc:
            raise DevStartupError(str(exc)) from exc
        key_ok, key_err = validate_api_key_format(os.getenv("YOUTUBE_API_KEY"))
        if options.run_scheduler and not key_ok:
            print(
                f"[SCHEDULER] Warning: {key_err} "
                "Live collection will remain unavailable until YOUTUBE_API_KEY is configured "
                "(Signal will NOT fall back to demo data; use `yt dev --demo` for synthetic data)."
            )

    specs = build_process_specs(root, options, npm_bin=npm_bin)
    manager = DevProcessManager(specs, options, demo_newly_seeded=demo_newly_seeded)
    return manager.run()

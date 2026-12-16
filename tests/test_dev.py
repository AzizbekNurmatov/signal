"""Automated tests for V3.1 unified startup (`yt dev`): CLI args, process config, demo isolation,
prerequisite/port checks, startup failures, and graceful shutdown.
"""

from __future__ import annotations

import io
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from yt_analytics.cli import parser as build_cli_parser
from yt_analytics.db import connect
from yt_analytics.dev import (
    DevOptions,
    DevProcessManager,
    DevStartupError,
    build_process_specs,
    ensure_demo_database,
    resolve_dev_db_path,
    validate_prerequisites,
)


def _fake_project(tmp_path: Path, *, with_node_modules: bool = True) -> Path:
    frontend = tmp_path / "frontend"
    frontend.mkdir(parents=True)
    (frontend / "package.json").write_text('{"name":"signal-dashboard"}', encoding="utf-8")
    if with_node_modules:
        (frontend / "node_modules").mkdir()
    return tmp_path


class _FakeProcess:
    """Lightweight subprocess.Popen double for deterministic lifecycle tests."""

    def __init__(self, pid: int, lines: list[str] | None = None, exit_code: int | None = None):
        self.pid = pid
        self._exit_code = exit_code
        self.terminated = False
        self.stdout = io.StringIO("".join(f"{ln}\n" for ln in (lines or [])))

    def poll(self):
        return self._exit_code

    def crash(self, code: int = 1):
        self._exit_code = code


# --- 1. CLI Argument Parsing ---


def test_cli_parses_dev_command_and_flags():
    p = build_cli_parser()

    args = p.parse_args(["dev"])
    assert args.command == "dev"
    assert args.demo is False
    assert args.no_scheduler is False
    assert args.no_browser is False
    assert args.api_port == 8000
    assert args.web_port == 5173

    args2 = p.parse_args(
        ["--db", "data/custom_demo.sqlite", "dev", "--demo", "--no-scheduler", "--no-browser", "--api-port", "8010", "--web-port", "5180"]
    )
    assert args2.command == "dev"
    assert args2.db == "data/custom_demo.sqlite"
    assert args2.demo is True
    assert args2.no_scheduler is True
    assert args2.no_browser is True
    assert args2.api_port == 8010
    assert args2.web_port == 5180


# --- 2. Process Configuration & Compliance Safety ---


def test_process_specs_live_vs_no_scheduler_vs_demo(tmp_path):
    root = _fake_project(tmp_path)
    live_db = (root / "data" / "youtube.sqlite").resolve()
    clean_env = {"PATH": "/usr/bin"}

    # Live mode: API + WEB + SCHEDULER, all sharing same DB, derived metrics NEVER forced on
    live_opts = DevOptions(db_path=live_db, demo=False, no_scheduler=False)
    live_specs = build_process_specs(
        root, live_opts, npm_bin="npm.cmd", python_exe="/venv/python", base_env=clean_env
    )
    assert [s.name for s in live_specs] == ["API", "WEB", "SCHEDULER"]

    api_spec, web_spec, sched_spec = live_specs
    assert api_spec.cmd[:5] == ["/venv/python", "-m", "signal_api", "--db", str(live_db)]
    assert "--allow-derived-metrics" not in api_spec.cmd
    assert "YT_ALLOW_DERIVED_METRICS" not in api_spec.env
    assert api_spec.env["YT_DATABASE_PATH"] == str(live_db)

    assert web_spec.cmd[0] == "npm.cmd"
    assert web_spec.cwd == root / "frontend"
    assert "--strictPort" in web_spec.cmd
    assert web_spec.env["SIGNAL_API_TARGET"] == "http://127.0.0.1:8000"

    # Custom --api-port / --web-port propagates SIGNAL_API_TARGET to Vite proxy
    custom_opts = DevOptions(db_path=live_db, demo=False, no_scheduler=True, api_port=8015, web_port=5185)
    custom_specs = build_process_specs(
        root, custom_opts, npm_bin="npm", python_exe="/venv/python", base_env=clean_env
    )
    assert custom_specs[0].cmd[-2:] == ["--port", "8015"]
    assert custom_specs[1].env["SIGNAL_API_TARGET"] == "http://127.0.0.1:8015"
    assert "--port" in custom_specs[1].cmd and "5185" in custom_specs[1].cmd

    assert sched_spec.cmd == ["/venv/python", "-m", "yt_analytics", "--db", str(live_db), "schedule"]
    assert sched_spec.env["YT_DATABASE_PATH"] == str(live_db)

    # --no-scheduler mode: API + WEB only
    no_sched_opts = DevOptions(db_path=live_db, demo=False, no_scheduler=True)
    no_sched_specs = build_process_specs(
        root, no_sched_opts, npm_bin="npm", python_exe="/venv/python", base_env=clean_env
    )
    assert [s.name for s in no_sched_specs] == ["API", "WEB"]

    # --demo mode: API + WEB only, derived analytics enabled ONLY for isolated demo API
    demo_db = (root / "data" / "demo.sqlite").resolve()
    demo_opts = DevOptions(db_path=demo_db, demo=True)
    demo_specs = build_process_specs(
        root, demo_opts, npm_bin="npm", python_exe="/venv/python", base_env=clean_env
    )
    assert [s.name for s in demo_specs] == ["API", "WEB"]
    assert "--allow-derived-metrics" in demo_specs[0].cmd
    assert demo_specs[0].env["YT_ALLOW_DERIVED_METRICS"] == "true"


# --- 3. Demo Isolation & Non-Destructive Reuse ---


def test_demo_isolation_and_existing_demo_db_not_overwritten(tmp_path):
    root = _fake_project(tmp_path)

    # Refuses live/non-demo DB filename in --demo mode
    with pytest.raises(DevStartupError, match="containing 'demo'"):
        resolve_dev_db_path(root, "data/youtube.sqlite", demo=True)

    demo_path = resolve_dev_db_path(root, None, demo=True)
    assert demo_path == (root / "data" / "demo.sqlite").resolve()

    # First run seeds isolated synthetic V3 database
    assert ensure_demo_database(demo_path) is True
    conn = connect(demo_path, prune_expired=False)
    try:
        initial_count = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
        assert initial_count >= 30  # 24 V1/V2 demo + 10 V3 trajectory videos
        # Add a custom user watchlist note to verify reuse preserves existing demo state
        conn.execute(
            "INSERT INTO watchlist_videos (video_id, added_at, notes) VALUES ('syn_breakout', '2026-01-01T00:00:00Z', 'keep-me')"
        )
        conn.commit()
    finally:
        conn.close()

    # Second run MUST reuse existing demo DB without regenerating/overwriting
    assert ensure_demo_database(demo_path) is False
    conn = connect(demo_path, prune_expired=False)
    try:
        note = conn.execute(
            "SELECT notes FROM watchlist_videos WHERE video_id='syn_breakout'"
        ).fetchone()["notes"]
        assert note == "keep-me"
    finally:
        conn.close()


# --- 4. Prerequisite Validation & Port Conflict Detection ---


def test_validate_prerequisites_checks_frontend_npm_and_ports(tmp_path):
    # Missing frontend/package.json
    opts = DevOptions(db_path=tmp_path / "data" / "demo.sqlite", demo=True)
    with pytest.raises(DevStartupError, match="Frontend directory not found"):
        validate_prerequisites(tmp_path, opts, port_checker=lambda _h, _p: False, npm_finder=lambda: "npm")

    # Missing npm
    root = _fake_project(tmp_path / "proj1")
    with pytest.raises(DevStartupError, match="npm was not found"):
        validate_prerequisites(root, opts, port_checker=lambda _h, _p: False, npm_finder=lambda: None)

    # Missing node_modules
    root_no_nm = _fake_project(tmp_path / "proj2", with_node_modules=False)
    with pytest.raises(DevStartupError, match="npm install"):
        validate_prerequisites(root_no_nm, opts, port_checker=lambda _h, _p: False, npm_finder=lambda: "npm")

    # Occupied API port
    with pytest.raises(DevStartupError, match="Backend port 8000"):
        validate_prerequisites(
            root,
            opts,
            port_checker=lambda _h, port: port == 8000,
            npm_finder=lambda: "npm",
        )

    # Occupied Web port
    with pytest.raises(DevStartupError, match="Frontend port 5173"):
        validate_prerequisites(
            root,
            opts,
            port_checker=lambda _h, port: port == 5173,
            npm_finder=lambda: "npm",
        )

    # All clear
    assert (
        validate_prerequisites(root, opts, port_checker=lambda _h, _p: False, npm_finder=lambda: "npm")
        == "npm"
    )


# --- 5. Startup Failures, Browser Opening, Log Prefixing & Graceful Shutdown ---


def test_dev_manager_startup_summary_browser_and_graceful_shutdown(tmp_path):
    root = _fake_project(tmp_path)
    opts = DevOptions(
        db_path=root / "data" / "demo.sqlite",
        demo=True,
        no_browser=False,
        startup_timeout_seconds=5.0,
    )
    specs = build_process_specs(root, opts, npm_bin="npm", python_exe="python")

    procs = [
        _FakeProcess(101, lines=["Uvicorn running on http://127.0.0.1:8000"]),
        _FakeProcess(102, lines=["VITE ready in 250 ms"]),
    ]
    spawned = iter(procs)
    terminated_pids: list[int] = []

    def fake_terminate(proc):
        proc.terminated = True
        proc._exit_code = 0
        terminated_pids.append(proc.pid)

    browser_mock = Mock()
    out = io.StringIO()
    mgr = DevProcessManager(
        specs,
        opts,
        demo_newly_seeded=True,
        popen_factory=lambda *_a, **_kw: next(spawned),
        url_checker=lambda _url: True,
        browser_opener=browser_mock,
        terminator=fake_terminate,
        output=out,
    )

    # Trigger graceful stop shortly after startup completes
    def _stop_soon():
        time.sleep(0.15)
        mgr._stop_event.set()

    threading.Thread(target=_stop_soon, daemon=True).start()
    code = mgr.run()

    assert code == 0
    browser_mock.assert_called_once_with("http://127.0.0.1:5173")
    assert set(terminated_pids) == {101, 102}
    text = out.getvalue()
    assert "[API] Uvicorn running" in text
    assert "[WEB] VITE ready" in text
    assert "Demo (isolated synthetic V3)" in text
    assert "newly seeded" in text


def test_dev_manager_no_browser_and_early_crash_cleanup(tmp_path):
    root = _fake_project(tmp_path)
    opts = DevOptions(
        db_path=root / "data" / "youtube.sqlite",
        demo=False,
        no_scheduler=True,
        no_browser=True,
        startup_timeout_seconds=3.0,
    )
    specs = build_process_specs(root, opts, npm_bin="npm", python_exe="python")

    # API crashes immediately during startup; WEB must be terminated cleanly
    api_proc = _FakeProcess(201, exit_code=1)
    web_proc = _FakeProcess(202, exit_code=None)
    spawned = iter([api_proc, web_proc])
    terminated: list[int] = []

    def fake_terminate(proc):
        proc.terminated = True
        proc._exit_code = 0
        terminated.append(proc.pid)

    browser_mock = Mock()
    mgr = DevProcessManager(
        specs,
        opts,
        popen_factory=lambda *_a, **_kw: next(spawned),
        url_checker=lambda _url: False,
        browser_opener=browser_mock,
        terminator=fake_terminate,
        output=io.StringIO(),
    )

    with pytest.raises(DevStartupError, match=r"\[API\] exited unexpectedly"):
        mgr.run()

    browser_mock.assert_not_called()
    assert terminated == [202]


def test_dev_manager_stops_siblings_on_runtime_child_failure(tmp_path):
    root = _fake_project(tmp_path)
    opts = DevOptions(
        db_path=root / "data" / "youtube.sqlite",
        demo=False,
        no_scheduler=True,
        no_browser=True,
        startup_timeout_seconds=3.0,
    )
    specs = build_process_specs(root, opts, npm_bin="npm", python_exe="python")

    api_proc = _FakeProcess(301)
    web_proc = _FakeProcess(302)
    spawned = iter([api_proc, web_proc])
    terminated: list[int] = []

    def fake_terminate(proc):
        proc._exit_code = 0
        terminated.append(proc.pid)

    mgr = DevProcessManager(
        specs,
        opts,
        popen_factory=lambda *_a, **_kw: next(spawned),
        url_checker=lambda _url: True,
        browser_opener=Mock(),
        terminator=fake_terminate,
        output=io.StringIO(),
    )

    def _crash_web():
        time.sleep(0.15)
        web_proc.crash(2)

    threading.Thread(target=_crash_web, daemon=True).start()
    exit_code = mgr.run()

    assert exit_code == 2
    assert terminated == [301]

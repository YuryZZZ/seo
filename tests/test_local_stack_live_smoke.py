"""Real local HTTP live-process smoke & lifecycle tests for scripts/run_local_stack.py (TASK-150).

Launches real Search Silo (`uvicorn search_silo.api:app`) and Waterfall Content OS v2
(`run_local_waterfall_server.py`) child processes on ephemeral 127.0.0.1 ports using
isolated `tmp_path` storage — ZERO GCP, ZERO paid APIs, ZERO repo `.local_runtime` writes.

Also tests `wait_for_stack_ready(...)`, `terminate_processes(...)`, and the PowerShell
wrapper `scripts/Start-LocalSEOStack.ps1` (when present).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from typing import Any
import urllib.error
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
PS1_LAUNCHER_PATH = SCRIPTS_DIR / "Start-LocalSEOStack.ps1"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_local_stack as launcher  # noqa: E402

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_LIVE_BOOT_TIMEOUT_SECONDS = 90.0
_EVIL_ORIGIN = "https://evil.example"


def _allocate_distinct_ports(count: int = 3) -> list[int]:
    """Allocate `count` distinct free ephemeral TCP ports on 127.0.0.1."""
    sockets: list[socket.socket] = []
    ports: list[int] = []
    try:
        while len(ports) < count:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))
            port = int(sock.getsockname()[1])
            if port not in ports:
                sockets.append(sock)
                ports.append(port)
            else:
                sock.close()
    finally:
        for sock in sockets:
            sock.close()
    assert len(set(ports)) == count
    return ports


def _http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, str], bytes]:
    """Perform a direct localhost HTTP request without proxies, returning (status, lower_headers, body)."""
    req_headers = {"User-Agent": "local-stack-live-smoke/1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method=method)
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200))
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return status, hdrs, resp.read()
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        body = exc.read() if exc.fp is not None else b""
        return int(exc.code), hdrs, body


def _wait_for_port_released(host: str, port: int, *, timeout: float = 5.0) -> bool:
    """Wait until `host:port` can be bound cleanly (confirming the listener exited)."""
    deadline = time.monotonic() + timeout
    while True:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((host, port))
            return True
        except OSError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.1)
        finally:
            sock.close()


def _read_log_tail(log_path: Path, max_chars: int = 2000) -> str:
    if not log_path.is_file():
        return "<no log file>"
    try:
        content = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"<unable to read log: {exc}>"
    return content[-max_chars:] if len(content) > max_chars else content


def _find_powershell_executable() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


class TestLiveLocalStackSmoke:
    def test_live_search_silo_and_waterfall_v2_http_cors_preload_and_teardown(self, tmp_path: Path) -> None:
        runtime_dir = tmp_path / "live_runtime"
        logs_dir = tmp_path / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        repo_runtime_dir = REPO_ROOT / ".local_runtime"
        repo_runtime_existed_before = repo_runtime_dir.exists()

        root_port, silo_port, wf_port = _allocate_distinct_ports(3)
        config = launcher.parse_args(
            [
                "--serve",
                "--host",
                "127.0.0.1",
                "--root-port",
                str(root_port),
                "--search-silo-port",
                str(silo_port),
                "--waterfall-port",
                str(wf_port),
                "--runtime-dir",
                str(runtime_dir),
                "--timeout",
                "2.0",
            ],
            env={},
        )
        launcher.ensure_runtime_directories(runtime_dir)

        # Inject synthetic cloud/paid env vars to prove build_service_specs strips all of them
        poisoned_env = dict(os.environ)
        poisoned_env.update(
            {
                "GCP_PROJECT": "blocked-gcp-project",
                "GOOGLE_CLOUD_PROJECT": "blocked-gcp-project",
                "PROJECT_ID": "blocked-project-id",
                "VERTEX_PROJECT": "blocked-vertex-project",
                "GOOGLE_APPLICATION_CREDENTIALS": str(tmp_path / "nonexistent-sa.json"),
                "K_SERVICE": "blocked-cloud-run-service",
                "DATABASE_URL": "postgresql://blocked:blocked@127.0.0.1:5432/blocked",
                "WATERFALL_GCS_BUCKET": "blocked-waterfall-bucket",
                "OPENAI_API_KEY": "sk-blocked-test-value",
                "ANTHROPIC_API_KEY": "sk-ant-blocked-test-value",
                "GEMINI_API_KEY": "AIza-blocked-test-value",
                "SERPER_API_KEY": "serper-blocked-test-value",
            }
        )

        all_specs = launcher.build_service_specs(
            config,
            base_env=poisoned_env,
            python_executable=sys.executable,
        )
        spec_by_key = {spec.key: spec for spec in all_specs}
        silo_spec = spec_by_key["search_silo_studio"]
        wf_spec = spec_by_key["waterfall_v2_runner"]
        live_specs = [silo_spec, wf_spec]

        expected_root_url = f"http://127.0.0.1:{root_port}"
        expected_silo_url = f"http://127.0.0.1:{silo_port}"
        expected_wf_url = f"http://127.0.0.1:{wf_port}"
        for spec in live_specs:
            for blocked_key in launcher.BLOCKED_CLOUD_AND_PAID_ENV_VARS:
                assert blocked_key not in spec.env, f"{blocked_key} leaked into {spec.key}"
            assert spec.env["LOCAL_STACK_MODE"] == "1"
            assert spec.env["ROOT_SEO_LOCAL_URL"] == expected_root_url
            assert spec.env["SEARCH_SILO_LOCAL_URL"] == expected_silo_url
            assert spec.env["WATERFALL_LOCAL_URL"] == expected_wf_url

        procs: dict[str, subprocess.Popen[Any]] = {}
        log_files: list[Any] = []
        log_paths: dict[str, Path] = {}
        popen_kwargs = launcher._subprocess_creation_kwargs()

        try:
            for spec in live_specs:
                log_path = logs_dir / f"{spec.key}.log"
                log_paths[spec.key] = log_path
                fh = log_path.open("w", encoding="utf-8")
                log_files.append(fh)
                proc = subprocess.Popen(
                    list(spec.command),
                    cwd=str(spec.cwd),
                    env=spec.env,
                    stdout=fh,
                    stderr=subprocess.STDOUT,
                    **popen_kwargs,
                )
                procs[spec.key] = proc

            # 1. Wait for both live servers to report UP via wait_for_stack_ready(...)
            readiness = launcher.wait_for_stack_ready(
                live_specs,
                timeout=_LIVE_BOOT_TIMEOUT_SECONDS,
                poll_interval=0.25,
                procs=procs,
            )
            if not readiness["ready"]:
                diagnostics = {k: _read_log_tail(p) for k, p in log_paths.items()}
                pytest.fail(f"Live stack failed to become ready: {readiness}\nLogs: {diagnostics}")

            assert readiness["ready"] is True
            assert readiness["timed_out"] is False
            assert readiness["reason"] == "ready"
            assert readiness["exited_processes"] == {}
            for spec in live_specs:
                probe = readiness["services"][spec.key]
                assert probe["state"] == "UP"
                assert probe["up"] is True
                assert probe["http_status"] == 200

            # 2. Verify probe_service_health() and run_status() report HTTP 200 UP for both live servers
            silo_probe = launcher.probe_service_health(silo_spec, timeout=2.0)
            assert silo_probe["state"] == "UP"
            assert silo_probe["up"] is True
            assert silo_probe["http_status"] == 200
            assert silo_probe["health_status"] == "ok"

            wf_probe = launcher.probe_service_health(wf_spec, timeout=2.0)
            assert wf_probe["state"] == "UP"
            assert wf_probe["up"] is True
            assert wf_probe["http_status"] == 200
            assert wf_probe["health_status"] == "ok"

            status_report = launcher.run_status(config)
            assert status_report["mode"] == "status"
            assert status_report["services"]["search_silo_studio"]["state"] == "UP"
            assert status_report["services"]["search_silo_studio"]["http_status"] == 200
            assert status_report["services"]["waterfall_v2_runner"]["state"] == "UP"
            assert status_report["services"]["waterfall_v2_runner"]["http_status"] == 200
            assert status_report["services"]["root_seo_api"]["state"] == "DOWN"

            # 3. Verify live cross-origin localhost CORS headers over real HTTP
            allowed_origin = expected_root_url

            # 3a. Search Silo CORS (GET + OPTIONS preflight)
            code, hdrs, _ = _http_request(f"{silo_spec.base_url}/health", headers={"Origin": allowed_origin})
            assert code == 200
            assert hdrs.get("access-control-allow-origin") == allowed_origin

            code, hdrs, _ = _http_request(
                f"{silo_spec.base_url}/health",
                method="OPTIONS",
                headers={
                    "Origin": allowed_origin,
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert code == 200
            assert hdrs.get("access-control-allow-origin") == allowed_origin

            code, hdrs, _ = _http_request(f"{silo_spec.base_url}/health", headers={"Origin": _EVIL_ORIGIN})
            assert code == 200
            assert "access-control-allow-origin" not in hdrs

            code, hdrs, _ = _http_request(
                f"{silo_spec.base_url}/health",
                method="OPTIONS",
                headers={
                    "Origin": _EVIL_ORIGIN,
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert code in (400, 403)
            assert "access-control-allow-origin" not in hdrs

            # 3b. Waterfall Content OS v2 CORS (GET + OPTIONS preflight)
            code, hdrs, _ = _http_request(f"{wf_spec.base_url}/health", headers={"Origin": allowed_origin})
            assert code == 200
            assert hdrs.get("access-control-allow-origin") == allowed_origin

            code, hdrs, _ = _http_request(
                f"{wf_spec.base_url}/health",
                method="OPTIONS",
                headers={
                    "Origin": allowed_origin,
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert code == 204
            assert hdrs.get("access-control-allow-origin") == allowed_origin

            code, hdrs, _ = _http_request(f"{wf_spec.base_url}/health", headers={"Origin": _EVIL_ORIGIN})
            assert code == 200
            assert "access-control-allow-origin" not in hdrs

            code, hdrs, body = _http_request(
                f"{wf_spec.base_url}/health",
                method="OPTIONS",
                headers={
                    "Origin": _EVIL_ORIGIN,
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert code == 403
            assert "access-control-allow-origin" not in hdrs
            assert "rejected" in body.decode("utf-8", errors="replace").lower()

            # 4. Verify live Costs & Contracts preload on Search Silo
            silo_token = silo_spec.env["SEARCH_SILO_API_TOKEN"]
            dev_url = f"{silo_spec.base_url}/silo/site/{launcher.COSTS_CONTRACTS_DOMAIN}/developments"
            code, _hdrs, raw_body = _http_request(dev_url, headers={"X-Silo-Token": silo_token})
            assert code == 200
            dev_payload = json.loads(raw_body.decode("utf-8"))
            assert dev_payload["available"] is True
            assert dev_payload["site_domain"] == launcher.COSTS_CONTRACTS_DOMAIN
            dev_obj = dev_payload["developments"]
            assert dev_obj["available"] is True
            assert dev_obj["site"]["brand"] == "Costs & Contracts"
            assert len(dev_obj["roadmap"]) == 8
            assert dev_obj["documented_baseline"]["artifact_count"] == 11

            # 5. Verify live Waterfall v2 /health, /v2/studio, /v2/system-readiness, and /v2/dashboard
            code, _hdrs, raw_wf_health = _http_request(f"{wf_spec.base_url}/health")
            assert code == 200
            wf_health = json.loads(raw_wf_health.decode("utf-8"))
            assert wf_health["status"] == "ok"
            assert wf_health["runtime_mode"] == "local"
            assert wf_health["state_store"] == "LocalStateStore"
            assert int(wf_health["active_fields"]) >= 60
            assert Path(wf_health["local_state_dir"]).resolve() == (runtime_dir / "waterfall_state").resolve()

            code, hdrs, raw_studio = _http_request(f"{wf_spec.base_url}/v2/studio")
            assert code == 200
            assert "text/html" in hdrs.get("content-type", "")
            assert "Waterfall v2" in raw_studio.decode("utf-8", errors="replace")

            code, _hdrs, raw_readiness = _http_request(f"{wf_spec.base_url}/v2/system-readiness")
            assert code == 200
            wf_readiness = json.loads(raw_readiness.decode("utf-8"))
            assert wf_readiness["status"] == "ok"
            assert wf_readiness["wiring_audit_passed"] is True
            assert int(wf_readiness["endpoint_count"]) >= 28

            dash_started = time.perf_counter()
            code, hdrs, raw_dash = _http_request(f"{wf_spec.base_url}/v2/dashboard")
            dash_elapsed = time.perf_counter() - dash_started
            assert code == 200
            assert "text/html" in hdrs.get("content-type", "")
            assert len(raw_dash) > 200
            assert dash_elapsed < 5.0, f"/v2/dashboard took {dash_elapsed:.2f}s (possible metadata stall)"

            # 6. Verify terminate_processes() cleanly shuts down all child processes & releases ports
            exit_codes = launcher.terminate_processes(procs, grace_seconds=5.0)
            assert set(exit_codes.keys()) == {"search_silo_studio", "waterfall_v2_runner"}
            for key, proc in procs.items():
                assert exit_codes[key] is not None
                assert proc.poll() is not None, f"Process {key} (pid={proc.pid}) did not exit"

            assert _wait_for_port_released("127.0.0.1", silo_port, timeout=5.0), (
                f"Search Silo port {silo_port} was not released after terminate_processes()"
            )
            assert _wait_for_port_released("127.0.0.1", wf_port, timeout=5.0), (
                f"Waterfall v2 port {wf_port} was not released after terminate_processes()"
            )
            assert launcher.probe_service_health(silo_spec, timeout=0.5)["up"] is False
            assert launcher.probe_service_health(wf_spec, timeout=0.5)["up"] is False

            # Confirm zero repo .local_runtime contamination
            if not repo_runtime_existed_before:
                assert not repo_runtime_dir.exists()
        finally:
            if procs:
                launcher.terminate_processes(procs, grace_seconds=3.0)
            for fh in log_files:
                try:
                    fh.close()
                except OSError:
                    pass


class TestLifecycleHelpers:
    def test_wait_for_stack_ready_fast_fails_on_premature_process_exit(self, tmp_path: Path) -> None:
        (unused_port,) = _allocate_distinct_ports(1)
        dummy_spec = launcher.ServiceSpec(
            key="dummy_crash_service",
            name="Dummy Crash Service",
            host="127.0.0.1",
            port=unused_port,
            base_url=f"http://127.0.0.1:{unused_port}",
            health_url=f"http://127.0.0.1:{unused_port}/health",
            ui_url=f"http://127.0.0.1:{unused_port}/",
            server_type="dummy",
            command=(sys.executable, "-c", "import sys; sys.exit(42)"),
            cwd=tmp_path,
            data_dir=tmp_path,
            env={},
        )

        proc = subprocess.Popen(
            list(dummy_spec.command),
            cwd=str(tmp_path),
            **launcher._subprocess_creation_kwargs(),
        )
        try:
            started = time.monotonic()
            result = launcher.wait_for_stack_ready(
                [dummy_spec],
                timeout=30.0,
                poll_interval=0.1,
                procs={dummy_spec.key: proc},
            )
            wall_s = time.monotonic() - started

            assert result["ready"] is False
            assert result["timed_out"] is False
            assert result["reason"] == "process_exited"
            assert result["exited_processes"] == {"dummy_crash_service": 42}
            assert wall_s < 10.0, f"Expected fast-fail well below 30s timeout, took {wall_s:.2f}s"
        finally:
            launcher.terminate_processes({"dummy_crash_service": proc}, grace_seconds=2.0)

    def test_terminate_processes_accepts_tuple_list_and_escalates_stubborn_process(self, tmp_path: Path) -> None:
        class _StubbornFakeProc:
            def __init__(self) -> None:
                self.pid = 999999
                self.terminated = False
                self.killed = False
                self._rc: int | None = None

            def poll(self) -> int | None:
                return self._rc

            def terminate(self) -> None:
                self.terminated = True

            def wait(self, timeout: float | None = None) -> int:
                if self._rc is None:
                    raise subprocess.TimeoutExpired(cmd="fake", timeout=timeout or 0.0)
                return self._rc

            def kill(self) -> None:
                self.killed = True
                self._rc = -9

        fake_proc = _StubbornFakeProc()
        spec = launcher.ServiceSpec(
            key="stubborn_svc",
            name="Stubborn Service",
            host="127.0.0.1",
            port=19999,
            base_url="http://127.0.0.1:19999",
            health_url="http://127.0.0.1:19999/health",
            ui_url="http://127.0.0.1:19999/",
            server_type="dummy",
            command=("python",),
            cwd=tmp_path,
            data_dir=tmp_path,
            env={},
        )

        res = launcher.terminate_processes([(spec, fake_proc)], grace_seconds=0.05)  # type: ignore[list-item]
        assert fake_proc.terminated is True
        assert fake_proc.killed is True
        assert res == {"stubborn_svc": -9}


class TestWindowsPowerShellLauncher:
    def test_start_local_seo_stack_ps1_parses_cleanly_with_ast_parser(self) -> None:
        if not PS1_LAUNCHER_PATH.is_file():
            pytest.skip(f"PowerShell launcher not present: {PS1_LAUNCHER_PATH}")
        pwsh = _find_powershell_executable()
        if pwsh is None:
            pytest.skip("PowerShell (pwsh/powershell) is not available on PATH")

        ps_cmd = (
            "$tokens = $null; $errors = $null; "
            f"$ast = [System.Management.Automation.Language.Parser]::ParseFile('{str(PS1_LAUNCHER_PATH)}', [ref]$tokens, [ref]$errors); "
            "$params = @($ast.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath }); "
            "$out = [ordered]@{ error_count = @($errors).Count; errors = @($errors | ForEach-Object { $_.Message }); params = $params }; "
            "$out | ConvertTo-Json -Depth 4 -Compress"
        )
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"PowerShell AST check failed: {proc.stderr}"
        parsed = json.loads(proc.stdout.strip())
        assert parsed["error_count"] == 0, f"PowerShell syntax errors: {parsed['errors']}"

        expected_params = {
            "Mode",
            "BridgeCheck",
            "Json",
            "HostAddress",
            "RootPort",
            "SearchSiloPort",
            "WaterfallPort",
            "RuntimeDir",
        }
        assert expected_params.issubset(set(parsed["params"]))

    def test_start_local_seo_stack_ps1_status_json_on_unused_ports(self, tmp_path: Path) -> None:
        if not PS1_LAUNCHER_PATH.is_file():
            pytest.skip(f"PowerShell launcher not present: {PS1_LAUNCHER_PATH}")
        pwsh = _find_powershell_executable()
        if pwsh is None:
            pytest.skip("PowerShell (pwsh/powershell) is not available on PATH")

        p_root, p_silo, p_wf = _allocate_distinct_ports(3)
        proc = subprocess.run(
            [
                pwsh,
                "-NoProfile",
                "-File",
                str(PS1_LAUNCHER_PATH),
                "-Mode",
                "Status",
                "-RootPort",
                str(p_root),
                "-SearchSiloPort",
                str(p_silo),
                "-WaterfallPort",
                str(p_wf),
                "-RuntimeDir",
                str(tmp_path / "rt"),
                "-Json",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert proc.returncode == 1, f"Expected exit 1 on unused ports, got {proc.returncode}: {proc.stderr}"
        report = json.loads(proc.stdout)
        assert report["mode"] == "status"
        assert report["all_up"] is False
        assert report["status"] == "down"
        assert set(report["services"].keys()) == {
            "root_seo_api",
            "search_silo_studio",
            "waterfall_v2_runner",
        }

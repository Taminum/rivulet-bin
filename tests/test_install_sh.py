from __future__ import annotations

import hashlib
import http.server
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = REPO_ROOT / "install.sh"
INSTALL_SHA256 = REPO_ROOT / "install.sh.sha256"
README_EN = REPO_ROOT / "README.md"
README_RU = REPO_ROOT / "README.ru.md"
GUIDE = REPO_ROOT / "docs" / "guide.md"
CHANGELOG = REPO_ROOT / "CHANGELOG.md"

RELEASE_URL = "https://github.com/Taminum/rivulet-bin/releases/download/v1.0.1"
SPECIAL_PASSWORD = "p@ss:w#rd $HOME ${VAR} $$ % ! & = ? / + \" ' \\ ` ~ \tspace "
REQUIRED_UTILITIES = [
    "bash",
    "od",
    "tr",
    "awk",
    "sed",
    "grep",
    "mktemp",
    "chmod",
    "stat",
    "id",
    "mkdir",
    "rm",
    "mv",
    "sleep",
    "tail",
    "cat",
]

STUB_DOCKER = r"""#!/usr/bin/env bash
set -u
log="${STUB_DOCKER_LOG:-/dev/null}"
printf '%s\n' "$*" >> "$log"
real_docker="${STUB_REAL_DOCKER:-}"
if [ "${1:-}" = "info" ]; then
  if [ "${STUB_INFO_FAIL:-0}" = "1" ]; then
    echo "Cannot connect to the Docker daemon" >&2
    exit 1
  fi
  echo "Server Version: stub"
  exit 0
fi
if [ "${1:-}" = "inspect" ]; then
  echo "healthy"
  exit 0
fi
if [ "${1:-}" = "compose" ]; then
  shift
  case "${1:-}" in
    version)
      if [ "${STUB_COMPOSE_VERSION_FAIL:-0}" = "1" ]; then
        echo "docker: 'compose' is not a docker command." >&2
        exit 1
      fi
      echo "Docker Compose version v2.29.0-stub"
      exit 0
      ;;
    config)
      if [ -n "$real_docker" ] && [ -x "$real_docker" ]; then
        exec "$real_docker" compose "$@"
      fi
      exit 0
      ;;
    pull)
      if [ "${STUB_PULL_FAIL:-0}" = "1" ]; then
        echo "stub pull failure" >&2
        exit 1
      fi
      echo "pulled"
      exit 0
      ;;
    up)
      if [ "${STUB_UP_FAIL:-0}" = "1" ]; then
        echo "stub up failure" >&2
        exit 1
      fi
      if [ -n "${STUB_UP_MARKER:-}" ]; then
        printf 'up\n' > "$STUB_UP_MARKER"
      fi
      echo "started"
      exit 0
      ;;
    ps)
      case "$*" in
        *"-q app"*)
          echo "stub-app-container-id"
          ;;
        *"-q db"*)
          echo "stub-db-container-id"
          ;;
        *)
          echo "NAME                 STATUS"
          echo "rivulet-bin-app-1    Up (healthy)"
          echo "rivulet-bin-db-1     Up (healthy)"
          ;;
      esac
      exit 0
      ;;
    logs)
      echo "stub app log line"
      exit 0
      ;;
    down)
      echo "stub down called"
      exit 0
      ;;
    *)
      exit 0
      ;;
  esac
fi
exit 0
"""


def _find_bash() -> str | None:
    candidates: list[str] = []
    env_bash = os.environ.get("RIVULET_TEST_BASH")
    if env_bash:
        candidates.append(env_bash)
    if os.name == "nt":
        for path in (
            r"C:\Program Files\Git\usr\bin\bash.exe",
            r"C:\Program Files\Git\bin\bash.exe",
        ):
            if Path(path).is_file():
                candidates.append(path)
    which = shutil.which("bash")
    if which:
        candidates.append(which)
    for candidate in candidates:
        try:
            result = subprocess.run(
                [candidate, "-c", "echo rivulet-bash-ok"],
                capture_output=True,
                text=True,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0 and "rivulet-bash-ok" in result.stdout:
            return candidate
    return None


BASH = _find_bash()


def _require_bash() -> str:
    if BASH is None:
        pytest.skip("bash is not available")
    return BASH


def _real_docker() -> str | None:
    docker = shutil.which("docker")
    if not docker:
        return None
    try:
        result = subprocess.run([docker, "compose", "version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return docker


def _posix_path(path: str | Path) -> str:
    return Path(path).as_posix()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _make_stub_docker(tmp_path: Path) -> tuple[Path, Path]:
    stub_dir = tmp_path / "stub_bin"
    stub_dir.mkdir()
    stub = stub_dir / "docker"
    stub.write_text(STUB_DOCKER, encoding="utf-8", newline="\n")
    os.chmod(stub, 0o755)
    log_path = tmp_path / "stub-docker.log"
    return stub_dir, log_path


def _installer_env(stub_dir: Path, log_path: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["PATH"] = f"{stub_dir}{os.pathsep}{env.get('PATH', '')}"
    env["STUB_DOCKER_LOG"] = _posix_path(log_path)
    real_docker = _real_docker()
    if real_docker:
        env["STUB_REAL_DOCKER"] = _posix_path(real_docker)
    if extra:
        env.update(extra)
    return env


def _run_installer(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    stdin: str | None = None,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    bash = _require_bash()
    return subprocess.run(
        [bash, _posix_path(INSTALL_SH), *args],
        cwd=str(cwd),
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator:
            continue
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            inner = value[1:-1]
            out: list[str] = []
            index = 0
            while index < len(inner):
                char = inner[index]
                if char == "\\" and index + 1 < len(inner):
                    out.append(inner[index + 1])
                    index += 2
                else:
                    out.append(char)
                    index += 1
            value = "".join(out)
        values[key] = value
    return values


def _compose_config(install_dir: Path, real_docker: str) -> dict[str, object]:
    env = os.environ.copy()
    for name in (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "DATABASE_URL",
        "SECRET_SALT",
        "PUBLIC_BASE_URL",
        "FORWARDED_ALLOW_IPS",
        "ENABLE_API_DOCS",
        "ENABLE_TITLE_FETCH",
        "RIVULET_VERSION",
        "RIVULET_BIND",
        "RIVULET_PORT",
        "COMPOSE_PROJECT_NAME",
        "COMPOSE_FILE",
        "COMPOSE_ENV_FILES",
    ):
        env.pop(name, None)
    env["MSYS_NO_PATHCONV"] = "1"
    result = subprocess.run(
        [real_docker, "compose", "config", "--format", "json"],
        cwd=str(install_dir),
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _unescape_compose_config_value(value: str) -> str:
    return value.replace("$$", "$")


class _HealthServer:
    def __init__(self, port: int) -> None:
        self.requests: list[str] = []
        requests = self.requests

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                requests.append(self.path)
                if self.path == "/healthz":
                    body = b'{"status":"ok"}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, fmt: str, *args: object) -> None:
                return

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def _minimal_bin_dir(tmp_path: Path, *, exclude: tuple[str, ...] = ()) -> Path | None:
    bin_dir = tmp_path / "minimal_bin"
    bin_dir.mkdir()
    for utility in [*REQUIRED_UTILITIES, "env"]:
        if utility in exclude:
            continue
        source = shutil.which(utility)
        if source is None:
            return None
        try:
            os.symlink(source, bin_dir / utility)
        except OSError:
            return None
    return bin_dir


def _run_full_install(
    tmp_path: Path,
    install_dir: Path,
    port: int,
    password: str,
    *,
    extra_args: list[str] | None = None,
    extra_env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path, _HealthServer | None]:
    bash = _require_bash()
    stub_dir, log_path = _make_stub_docker(tmp_path)
    marker = tmp_path / "up.marker"
    env = _installer_env(
        stub_dir,
        log_path,
        {"STUB_UP_MARKER": _posix_path(marker), "RIVULET_INSTALL_TIMEOUT": "20"},
    )
    if extra_env:
        env.update(extra_env)
    args = [
        "--non-interactive",
        "--dir",
        _posix_path(install_dir),
        "--port",
        str(port),
        "--password-stdin",
    ]
    if extra_args:
        args.extend(extra_args)
    password_file = tmp_path / "password.stdin"
    password_file.write_text(password + "\n", encoding="utf-8", newline="\n")
    server: _HealthServer | None = None
    with password_file.open("r", encoding="utf-8") as stdin_handle:
        proc = subprocess.Popen(
            [bash, _posix_path(INSTALL_SH), *args],
            cwd=str(tmp_path),
            env=env,
            stdin=stdin_handle,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 30
        try:
            while time.monotonic() < deadline:
                if marker.exists():
                    server = _HealthServer(port)
                    server.start()
                    break
                if proc.poll() is not None:
                    break
                time.sleep(0.05)
            stdout, stderr = proc.communicate(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()
                stdout, stderr = proc.communicate()
            if server is not None:
                server.stop()
    return subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr), log_path, server


def test_install_sh_syntax_help_version_and_checksum():
    bash = _require_bash()
    syntax = subprocess.run([bash, "-n", _posix_path(INSTALL_SH)], capture_output=True, text=True, timeout=30)
    assert syntax.returncode == 0, syntax.stderr

    content = INSTALL_SH.read_text(encoding="utf-8")
    assert content.startswith("#!/usr/bin/env bash\n")
    assert "set -euo pipefail" in content
    assert "\r" not in content

    help_result = _run_installer(["--help"], cwd=REPO_ROOT, env=os.environ.copy())
    assert help_result.returncode == 0
    for option in (
        "--dir",
        "--port",
        "--bind",
        "--public-url",
        "--version",
        "--non-interactive",
        "--password-stdin",
        "--dry-run",
        "docs/guide.md",
    ):
        assert option in help_result.stdout

    version_result = _run_installer(["--version"], cwd=REPO_ROOT, env=os.environ.copy())
    assert version_result.returncode == 0
    assert "1.0.1" in version_result.stdout

    assert INSTALL_SHA256.is_file()
    checksum_lines = [line for line in INSTALL_SHA256.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(checksum_lines) == 1
    expected_hash = hashlib.sha256(INSTALL_SH.read_bytes()).hexdigest()
    assert checksum_lines[0] == f"{expected_hash}  install.sh"


def test_install_sh_requires_docker(tmp_path):
    bash = _require_bash()
    install_dir = tmp_path / "install"
    env = os.environ.copy()
    if os.name == "nt":
        env["PATH"] = "/usr/bin:/bin"
    else:
        bin_dir = _minimal_bin_dir(tmp_path)
        if bin_dir is None:
            pytest.skip("cannot create a minimal PATH with symlinks")
        env["PATH"] = str(bin_dir)
    probe = subprocess.run([bash, "-c", "command -v docker"], env=env, capture_output=True, text=True, timeout=30)
    if probe.returncode == 0:
        pytest.skip("docker is present in the restricted PATH")
    result = _run_installer(
        [
            "--dry-run",
            "--non-interactive",
            "--dir",
            _posix_path(install_dir),
            "--port",
            str(_free_port()),
            "--password-stdin",
        ],
        cwd=tmp_path,
        env=env,
        stdin="secret\n",
    )
    assert result.returncode != 0
    output = (result.stdout + result.stderr).lower()
    assert "docker" in output
    assert "not installed" in output or "not in path" in output
    assert not install_dir.exists()


def test_install_sh_requires_docker_daemon(tmp_path):
    stub_dir, log_path = _make_stub_docker(tmp_path)
    install_dir = tmp_path / "install"
    env = _installer_env(stub_dir, log_path, {"STUB_INFO_FAIL": "1"})
    result = _run_installer(
        [
            "--dry-run",
            "--non-interactive",
            "--dir",
            _posix_path(install_dir),
            "--port",
            str(_free_port()),
            "--password-stdin",
        ],
        cwd=tmp_path,
        env=env,
        stdin="secret\n",
    )
    assert result.returncode != 0
    output = (result.stdout + result.stderr).lower()
    assert "docker daemon" in output
    assert log_path.read_text(encoding="utf-8").splitlines() == ["info"]
    assert not install_dir.exists()


def test_install_sh_requires_compose_v2(tmp_path):
    stub_dir, log_path = _make_stub_docker(tmp_path)
    install_dir = tmp_path / "install"
    env = _installer_env(stub_dir, log_path, {"STUB_COMPOSE_VERSION_FAIL": "1"})
    result = _run_installer(
        [
            "--dry-run",
            "--non-interactive",
            "--dir",
            _posix_path(install_dir),
            "--port",
            str(_free_port()),
            "--password-stdin",
        ],
        cwd=tmp_path,
        env=env,
        stdin="secret\n",
    )
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "Compose v2" in output
    assert log_path.read_text(encoding="utf-8").splitlines() == ["info", "compose version"]
    assert not install_dir.exists()


def test_install_sh_requires_utilities(tmp_path):
    if os.name == "nt":
        pytest.skip("symlink-based restricted PATH is POSIX-only in this test")
    bin_dir = _minimal_bin_dir(tmp_path, exclude=("od",))
    if bin_dir is None:
        pytest.skip("cannot create a minimal PATH with symlinks")
    stub_dir, log_path = _make_stub_docker(tmp_path)
    install_dir = tmp_path / "install"
    env = os.environ.copy()
    env["PATH"] = f"{stub_dir}{os.pathsep}{bin_dir}"
    env["STUB_DOCKER_LOG"] = _posix_path(log_path)
    result = _run_installer(
        [
            "--dry-run",
            "--non-interactive",
            "--dir",
            _posix_path(install_dir),
            "--port",
            str(_free_port()),
            "--password-stdin",
        ],
        cwd=tmp_path,
        env=env,
        stdin="secret\n",
    )
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "Missing required utilities" in output
    assert "od" in output
    assert not install_dir.exists()


def test_install_sh_refuses_foreign_and_partial_directories(tmp_path):
    stub_dir, log_path = _make_stub_docker(tmp_path)
    env = _installer_env(stub_dir, log_path)

    foreign = tmp_path / "foreign"
    foreign.mkdir()
    keep = foreign / "keep.txt"
    keep.write_text("precious", encoding="utf-8")
    result = _run_installer(
        ["--dry-run", "--non-interactive", "--dir", _posix_path(foreign), "--password-stdin"],
        cwd=tmp_path,
        env=env,
        stdin="secret\n",
    )
    assert result.returncode != 0
    assert "not empty" in result.stderr
    assert "refusing" in result.stderr
    assert keep.read_text(encoding="utf-8") == "precious"
    assert sorted(path.name for path in foreign.iterdir()) == ["keep.txt"]

    env_only = tmp_path / "env_only"
    env_only.mkdir()
    existing_env = env_only / ".env"
    existing_env.write_text('SECRET_SALT="keep-me"\n', encoding="utf-8")
    result = _run_installer(
        ["--dry-run", "--non-interactive", "--dir", _posix_path(env_only), "--password-stdin"],
        cwd=tmp_path,
        env=env,
        stdin="secret\n",
    )
    assert result.returncode != 0
    assert ".env" in result.stderr
    assert "refusing" in result.stderr
    assert existing_env.read_text(encoding="utf-8") == 'SECRET_SALT="keep-me"\n'
    assert not (env_only / "docker-compose.yml").exists()

    partial = tmp_path / "partial"
    partial.mkdir()
    existing_compose = partial / "docker-compose.yml"
    existing_compose.write_text("# Generated by Rivulet Bin install.sh\nservices: {}\n", encoding="utf-8")
    result = _run_installer(
        ["--dry-run", "--non-interactive", "--dir", _posix_path(partial), "--password-stdin"],
        cwd=tmp_path,
        env=env,
        stdin="secret\n",
    )
    assert result.returncode != 0
    assert "partial installation" in result.stderr
    assert existing_compose.read_text(encoding="utf-8") == "# Generated by Rivulet Bin install.sh\nservices: {}\n"
    assert not (partial / ".env").exists()


def test_install_sh_rejects_busy_port_before_creating_files(tmp_path):
    stub_dir, log_path = _make_stub_docker(tmp_path)
    env = _installer_env(stub_dir, log_path)
    install_dir = tmp_path / "install"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(5)
        port = listener.getsockname()[1]
        result = _run_installer(
            [
                "--dry-run",
                "--non-interactive",
                "--dir",
                _posix_path(install_dir),
                "--port",
                str(port),
                "--password-stdin",
            ],
            cwd=tmp_path,
            env=env,
            stdin="secret\n",
        )
    assert result.returncode != 0
    assert "Port" in result.stderr
    assert "already in use" in result.stderr
    assert not install_dir.exists()


def test_install_sh_dry_run_generates_files_without_pull_or_up(tmp_path):
    stub_dir, log_path = _make_stub_docker(tmp_path)
    env = _installer_env(stub_dir, log_path)
    install_dir = tmp_path / "install"
    port = _free_port()
    password = "dry-run-secret-42"
    result = _run_installer(
        [
            "--dry-run",
            "--non-interactive",
            "--dir",
            _posix_path(install_dir),
            "--port",
            str(port),
            "--password-stdin",
        ],
        cwd=tmp_path,
        env=env,
        stdin=password + "\n",
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "Dry run complete" in result.stdout
    assert _posix_path(install_dir) in result.stdout
    assert "docker compose pull && docker compose up -d" in result.stdout
    assert f"http://localhost:{port}" in result.stdout
    assert "No images were pulled and no containers were started." in result.stdout

    stub_calls = log_path.read_text(encoding="utf-8").splitlines()
    assert stub_calls[:3] == ["info", "compose version", "compose config"]
    assert not any(line.startswith(("compose pull", "compose up", "compose down")) for line in stub_calls)

    env_path = install_dir / ".env"
    compose_path = install_dir / "docker-compose.yml"
    assert env_path.is_file()
    assert compose_path.is_file()
    if os.name != "nt":
        assert stat.S_IMODE(env_path.stat().st_mode) == 0o600

    values = _parse_env(env_path)
    assert set(values) == {
        "SECRET_SALT",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "DATABASE_URL",
        "RIVULET_VERSION",
        "RIVULET_BIND",
        "RIVULET_PORT",
        "PUBLIC_BASE_URL",
        "FORWARDED_ALLOW_IPS",
        "ENABLE_API_DOCS",
        "ENABLE_TITLE_FETCH",
    }
    assert re.fullmatch(r"[0-9a-f]{64}", values["SECRET_SALT"])
    assert values["POSTGRES_USER"] == "rivulet"
    assert values["POSTGRES_PASSWORD"] == password
    assert values["DATABASE_URL"] == f"postgresql+psycopg://rivulet:{password}@db:5432/rivulet"
    assert values["RIVULET_VERSION"] == "1.0.1"
    assert values["RIVULET_BIND"] == "127.0.0.1"
    assert values["RIVULET_PORT"] == str(port)
    assert values["PUBLIC_BASE_URL"] == ""
    assert values["FORWARDED_ALLOW_IPS"] == "127.0.0.1"
    assert values["ENABLE_API_DOCS"] == "0"
    assert values["ENABLE_TITLE_FETCH"] == "1"

    for secret in (password, values["SECRET_SALT"], values["DATABASE_URL"]):
        assert secret not in output
        assert secret not in log_path.read_text(encoding="utf-8")

    compose_text = compose_path.read_text(encoding="utf-8")
    assert "Generated by Rivulet Bin install.sh" in compose_text
    assert "name: rivulet-bin" in compose_text
    assert "image: ghcr.io/taminum/rivulet-bin:${RIVULET_VERSION}" in compose_text
    assert "postgres:16-alpine" in compose_text
    assert "container_name" not in compose_text
    assert "condition: service_healthy" in compose_text
    assert "postgres_data:/var/lib/postgresql/data" in compose_text
    assert "healthcheck:" in compose_text
    assert "/healthz" in compose_text
    assert "pg_isready" in compose_text
    assert '${RIVULET_BIND:-127.0.0.1}:${RIVULET_PORT:-15212}:15212' in compose_text
    assert "ENABLE_API_DOCS: ${ENABLE_API_DOCS:-0}" in compose_text
    assert "ENABLE_TITLE_FETCH: ${ENABLE_TITLE_FETCH:-1}" in compose_text
    assert "restart: unless-stopped" in compose_text


def test_install_sh_special_password_roundtrips_through_compose_config(tmp_path):
    real_docker = _real_docker()
    if real_docker is None:
        pytest.skip("docker compose CLI is not available")
    stub_dir, log_path = _make_stub_docker(tmp_path)
    env = _installer_env(stub_dir, log_path)
    install_dir = tmp_path / "install"
    port = _free_port()
    result = _run_installer(
        [
            "--dry-run",
            "--non-interactive",
            "--dir",
            _posix_path(install_dir),
            "--port",
            str(port),
            "--password-stdin",
        ],
        cwd=tmp_path,
        env=env,
        stdin=SPECIAL_PASSWORD + "\n",
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    env_path = install_dir / ".env"
    values = _parse_env(env_path)
    encoded_password = quote(SPECIAL_PASSWORD, safe="-._~")
    expected_url = f"postgresql+psycopg://rivulet:{encoded_password}@db:5432/rivulet"
    assert values["POSTGRES_PASSWORD"] == SPECIAL_PASSWORD
    assert values["DATABASE_URL"] == expected_url
    assert re.fullmatch(r"[0-9a-f]{64}", values["SECRET_SALT"])

    config = _compose_config(install_dir, real_docker)
    services = config["services"]
    assert isinstance(services, dict)
    app = services["app"]
    db = services["db"]
    assert config["name"] == "rivulet-bin"
    assert app["image"] == "ghcr.io/taminum/rivulet-bin:1.0.1"
    assert db["image"] == "postgres:16-alpine"
    assert "ports" not in db
    app_ports = app["ports"]
    assert len(app_ports) == 1
    assert app_ports[0]["host_ip"] == "127.0.0.1"
    assert app_ports[0]["published"] == str(port)
    assert app_ports[0]["target"] == 15212

    app_env = app["environment"]
    db_env = db["environment"]
    assert _unescape_compose_config_value(db_env["POSTGRES_PASSWORD"]) == SPECIAL_PASSWORD
    assert _unescape_compose_config_value(app_env["POSTGRES_PASSWORD"]) == SPECIAL_PASSWORD
    assert _unescape_compose_config_value(app_env["DATABASE_URL"]) == expected_url
    assert db_env["POSTGRES_USER"] == "rivulet"
    assert db_env["POSTGRES_DB"] == "rivulet"
    assert app_env["ENVIRONMENT"] == "production"
    assert app_env["SECRET_SALT"] == values["SECRET_SALT"]
    assert app_env["PUBLIC_BASE_URL"] == ""
    assert app_env["ENABLE_API_DOCS"] == "0"
    assert app_env["ENABLE_TITLE_FETCH"] == "1"
    assert app_env["FORWARDED_ALLOW_IPS"] == "127.0.0.1"
    assert app["command"] == [
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        "15212",
        "--proxy-headers",
        "--forwarded-allow-ips",
        "127.0.0.1",
    ]
    assert app["depends_on"]["db"]["condition"] == "service_healthy"
    assert app["restart"] == "unless-stopped"
    assert db["restart"] == "unless-stopped"
    assert "/healthz" in " ".join(app["healthcheck"]["test"])
    assert "pg_isready" in " ".join(db["healthcheck"]["test"])
    db_volumes = db["volumes"]
    assert db_volumes[0]["source"] == "postgres_data"
    assert db_volumes[0]["target"] == "/var/lib/postgresql/data"
    assert config["volumes"]["postgres_data"]["name"] == "rivulet-bin_postgres_data"

    for secret in (SPECIAL_PASSWORD, encoded_password, values["SECRET_SALT"], expected_url):
        assert secret not in output
        assert secret not in log_path.read_text(encoding="utf-8")


def test_install_sh_bind_warning_public_url_and_version_override(tmp_path):
    real_docker = _real_docker()
    if real_docker is None:
        pytest.skip("docker compose CLI is not available")
    stub_dir, log_path = _make_stub_docker(tmp_path)
    env = _installer_env(stub_dir, log_path)
    install_dir = tmp_path / "install"
    port = _free_port()
    result = _run_installer(
        [
            "--dry-run",
            "--non-interactive",
            "--dir",
            _posix_path(install_dir),
            "--port",
            str(port),
            "--bind",
            "0.0.0.0",
            "--public-url",
            "https://rivulet.example.com/",
            "--version",
            "1.0.2",
        ],
        cwd=tmp_path,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "WARNING" in result.stderr
    assert "HTTPS" in result.stderr
    assert "docs/guide.md" in result.stderr
    values = _parse_env(install_dir / ".env")
    assert values["RIVULET_BIND"] == "0.0.0.0"
    assert values["PUBLIC_BASE_URL"] == "https://rivulet.example.com"
    assert values["RIVULET_VERSION"] == "1.0.2"
    assert re.fullmatch(r"[0-9a-f]{48}", values["POSTGRES_PASSWORD"])
    assert values["POSTGRES_PASSWORD"] not in result.stdout + result.stderr
    config = _compose_config(install_dir, real_docker)
    app = config["services"]["app"]
    assert app["image"] == "ghcr.io/taminum/rivulet-bin:1.0.2"
    assert app["ports"][0]["host_ip"] == "0.0.0.0"
    assert app["environment"]["PUBLIC_BASE_URL"] == "https://rivulet.example.com"


def test_install_sh_full_run_and_idempotent_rerun(tmp_path):
    install_dir = tmp_path / "install"
    port = _free_port()
    password = "full-run-password-42"
    result, log_path, server = _run_full_install(tmp_path, install_dir, port, password)
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "is installed and healthy" in result.stdout
    assert f"http://localhost:{port}" in result.stdout
    assert _posix_path(install_dir) in result.stdout
    assert "1.0.1" in result.stdout
    assert "create your Rivulet Bin account" in result.stdout
    assert "docs/guide.md" in result.stdout
    assert server is not None
    assert "/healthz" in server.requests

    stub_calls = log_path.read_text(encoding="utf-8").splitlines()
    assert "compose pull" in stub_calls
    assert "compose up -d" in stub_calls
    assert "compose ps -q app" in stub_calls
    assert "compose ps -q db" in stub_calls
    assert sum(1 for line in stub_calls if line.startswith("inspect ")) >= 2
    assert not any(line.startswith(("compose down", "compose rm", "system prune", "rm ")) for line in stub_calls)

    env_path = install_dir / ".env"
    compose_path = install_dir / "docker-compose.yml"
    values = _parse_env(env_path)
    for secret in (password, values["SECRET_SALT"], values["DATABASE_URL"]):
        assert secret not in output
        assert secret not in log_path.read_text(encoding="utf-8")

    before = {
        ".env": hashlib.sha256(env_path.read_bytes()).hexdigest(),
        "docker-compose.yml": hashlib.sha256(compose_path.read_bytes()).hexdigest(),
    }
    before_entries = sorted(path.name for path in install_dir.iterdir())
    calls_before_rerun = len(stub_calls)

    rerun_env = _installer_env(stub_dir=tmp_path / "stub_bin", log_path=log_path)
    rerun = _run_installer(
        ["--non-interactive", "--dir", _posix_path(install_dir)],
        cwd=tmp_path,
        env=rerun_env,
        timeout=60,
    )
    assert rerun.returncode == 0, rerun.stderr
    rerun_output = rerun.stdout + rerun.stderr
    assert "already installed" in rerun.stdout
    assert _posix_path(install_dir) in rerun.stdout
    assert "Nothing was changed" in rerun.stdout
    assert "docker compose ps" in rerun.stdout
    assert "docker compose logs -f app" in rerun.stdout
    assert "docker compose pull && docker compose up -d" in rerun.stdout
    assert "Health check:" in rerun.stdout
    for secret in (password, values["SECRET_SALT"], values["DATABASE_URL"]):
        assert secret not in rerun_output
    assert hashlib.sha256(env_path.read_bytes()).hexdigest() == before[".env"]
    assert hashlib.sha256(compose_path.read_bytes()).hexdigest() == before["docker-compose.yml"]
    assert sorted(path.name for path in install_dir.iterdir()) == before_entries
    rerun_calls = log_path.read_text(encoding="utf-8").splitlines()[calls_before_rerun:]
    assert "compose ps" in rerun_calls
    assert not any(line.startswith(("compose pull", "compose up", "compose down")) for line in rerun_calls)


def test_install_sh_interactive_prompts_and_generated_password(tmp_path):
    stub_dir, log_path = _make_stub_docker(tmp_path)
    env = _installer_env(stub_dir, log_path)

    install_dir = tmp_path / "interactive"
    port = _free_port()
    result = _run_installer(
        ["--dry-run"],
        cwd=tmp_path,
        env=env,
        stdin=f"{_posix_path(install_dir)}\n{port}\nfirst-pass\ndifferent-pass\nfinal-pass\nfinal-pass\n",
    )
    assert result.returncode == 0, result.stderr
    assert "Passwords do not match" in result.stderr
    assert "final-pass" not in result.stdout + result.stderr
    values = _parse_env(install_dir / ".env")
    assert values["POSTGRES_PASSWORD"] == "final-pass"
    assert values["RIVULET_PORT"] == str(port)
    assert values["RIVULET_BIND"] == "127.0.0.1"

    generated_dir = tmp_path / "generated"
    generated_port = _free_port()
    result = _run_installer(
        ["--dry-run"],
        cwd=tmp_path,
        env=env,
        stdin=f"{_posix_path(generated_dir)}\n{generated_port}\n\n",
    )
    assert result.returncode == 0, result.stderr
    values = _parse_env(generated_dir / ".env")
    assert re.fullmatch(r"[0-9a-f]{48}", values["POSTGRES_PASSWORD"])
    assert values["POSTGRES_PASSWORD"] not in result.stdout + result.stderr
    assert "random PostgreSQL password was generated" in result.stdout


def test_install_sh_password_stdin_empty_generates_password(tmp_path):
    stub_dir, log_path = _make_stub_docker(tmp_path)
    env = _installer_env(stub_dir, log_path)
    install_dir = tmp_path / "install"
    result = _run_installer(
        [
            "--dry-run",
            "--non-interactive",
            "--dir",
            _posix_path(install_dir),
            "--port",
            str(_free_port()),
            "--password-stdin",
        ],
        cwd=tmp_path,
        env=env,
        stdin="\n",
    )
    assert result.returncode == 0, result.stderr
    values = _parse_env(install_dir / ".env")
    assert re.fullmatch(r"[0-9a-f]{48}", values["POSTGRES_PASSWORD"])
    assert values["POSTGRES_PASSWORD"] not in result.stdout + result.stderr
    assert "random PostgreSQL password was generated" in result.stdout


def test_install_sh_pull_failure_diagnostics_without_secrets(tmp_path):
    install_dir = tmp_path / "install"
    port = _free_port()
    password = "pull-failure-secret"
    result, log_path, _ = _run_full_install(
        tmp_path,
        install_dir,
        port,
        password,
        extra_env={"STUB_PULL_FAIL": "1"},
    )
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "pull failed" in output
    assert "Diagnostics" in output
    assert "stub pull failure" in output
    values = _parse_env(install_dir / ".env")
    for secret in (password, values["SECRET_SALT"], values["DATABASE_URL"]):
        assert secret not in output
        assert secret not in log_path.read_text(encoding="utf-8")
    calls = log_path.read_text(encoding="utf-8").splitlines()
    assert "compose pull" in calls
    assert "compose ps" in calls
    assert "compose logs --tail=40 app db" in calls
    assert not any(line.startswith(("compose up", "compose down")) for line in calls)


def _markdown_links(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [match.group(1) for match in re.finditer(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text)]


def _heading_slug(heading: str) -> str:
    slug = heading.strip().lower()
    slug = re.sub(r"`([^`]*)`", r"\1", slug)
    slug = re.sub(r"[^\w\s-]", "", slug, flags=re.UNICODE)
    slug = re.sub(r"\s+", "-", slug)
    return slug


def _markdown_anchors(path: Path) -> set[str]:
    anchors: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^#{1,6}\s+(.*)$", line)
        if match:
            anchors.add(_heading_slug(match.group(1)))
    return anchors


def test_readmes_and_guide_are_synchronized_and_links_resolve():
    assert README_EN.is_file()
    assert README_RU.is_file()
    en = README_EN.read_text(encoding="utf-8")
    ru = README_RU.read_text(encoding="utf-8")
    guide = GUIDE.read_text(encoding="utf-8")

    assert en.splitlines()[0].strip() == "English | [Русский](README.ru.md)"
    assert ru.splitlines()[0].strip() == "[English](README.md) | Русский"
    assert (
        "Самостоятельно разворачиваемый сервис для обмена кодом, Markdown и ссылками — "
        "с шифрованием, историей изменений и совместным редактированием"
    ) in ru
    assert "Self-hosted service for sharing code, Markdown and links" in en

    for readme in (en, ru):
        assert f"curl -fsSL -o rivulet-install.sh {RELEASE_URL}/install.sh && bash rivulet-install.sh" in readme
        assert f"{RELEASE_URL}/install.sh" in readme
        assert f"{RELEASE_URL}/install.sh.sha256" in readme
        assert "sha256sum -c install.sh.sha256" in readme
        assert "http://localhost:15212" in readme
        assert "docs/guide.md" in readme
        assert "docs/screenshots/manifest.json" in readme
        assert "docs/security.md" in readme
        assert "CHANGELOG.md" in readme
        assert "AGPL-3.0" in readme
        for forbidden in ("pip install", "python -m venv", "docker-compose.dev.yml", "## Local run", "## Configuration"):
            assert forbidden not in readme

    for document in (README_EN, README_RU, GUIDE):
        anchors_cache: dict[Path, set[str]] = {}
        for target in _markdown_links(document):
            if target.startswith(("http://", "https://", "mailto:", "#", "drive://")):
                continue
            file_part, _, anchor = target.partition("#")
            target_path = (document.parent / file_part).resolve()
            assert target_path.exists(), f"{document.name}: broken link {target}"
            if anchor:
                if target_path not in anchors_cache:
                    anchors_cache[target_path] = _markdown_anchors(target_path)
                assert anchor in anchors_cache[target_path], f"{document.name}: missing anchor {target}"

    for expected in (
        "install.sh",
        "--password-stdin",
        "--dry-run",
        ".env.example",
        "pg_dump",
        "docker compose pull && docker compose up -d",
        "HTTPS and Reverse Proxy",
        "Windows/macOS",
        "postgres_data",
        "docker compose ps",
        "docker compose logs",
        "docker compose down",
    ):
        assert expected in guide, expected

    changelog = CHANGELOG.read_text(encoding="utf-8")
    assert "## [1.0.1] — 2027-01-01" in changelog
    for keyword in ("install.sh", "install.sh.sha256", "README.ru.md", "docs/guide.md", "GitHub topics"):
        assert keyword in changelog

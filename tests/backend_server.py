import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STARTUP_TIMEOUT_SECONDS = 30


def install_backend(directory):
    """Copy the Python and PHP backends into a disposable directory.

    Backends write transcripts to `<directory>/data`, and api.php is served
    from `<directory>/public`.
    """
    directory = Path(directory)
    shutil.copy(ROOT / "main.py", directory)
    shutil.copytree(ROOT / "static", directory / "static", dirs_exist_ok=True)
    (directory / "public").mkdir(exist_ok=True)
    shutil.copy(ROOT / "api.php", directory / "public")


class BackendServer:
    """A spawned backend (`python` or `php`) listening on a free local port.

    The port is kept across `stop()` and `start()` so a restarted backend is
    reachable at the same URL. Inherited `TRANSCRIPT_*` variables are removed
    so the caller's shell cannot change the access policy under test.
    """

    def __init__(self, backend, directory, env=None, root_path=None):
        self.backend = backend
        self.directory = Path(directory)
        self.process = None
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.log_path = self.directory / f"backend-{self.port}.log"
        self.url = self.base_url + ("/api.php" if backend == "php" else "/api")
        self.env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("TRANSCRIPT_") and key != "PHP_CLI_SERVER_WORKERS"
        }
        self.env["TZ"] = "UTC"
        self.env["TRANSCRIPT_DATA_DIR"] = str(self.directory / "data")
        self.env.update(env or {})
        if backend == "php":
            self.command = [
                "php",
                "-d",
                "date.timezone=UTC",
                "-S",
                f"127.0.0.1:{self.port}",
                "-t",
                str(self.directory / "public"),
            ]
        else:
            self.command = [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
            ]
            if root_path:
                self.command.extend(["--root-path", root_path])

    def start(self):
        with open(self.log_path, "wb") as log:
            self.process = subprocess.Popen(
                self.command,
                cwd=self.directory,
                env=self.env,
                stdout=subprocess.DEVNULL,
                stderr=log,
            )
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.1):
                    return
            except OSError:
                if self.process.poll() is not None:
                    output = self.read_log()
                    self.stop()
                    raise RuntimeError("Backend exited before startup: " + output)
                time.sleep(0.05)
        output = self.read_log()
        self.stop()
        raise RuntimeError(
            f"Backend did not accept connections within {STARTUP_TIMEOUT_SECONDS}s: "
            + output
        )

    def read_log(self):
        return self.log_path.read_text(errors="replace")

    def stop(self):
        if self.process is not None:
            self.process.terminate()
            self.process.wait(timeout=10)
            self.process = None

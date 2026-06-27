from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def python_exe() -> str:
    return sys.executable


def npm_exe() -> str:
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise RuntimeError("npm bulunamadi. Node.js kurulu olmali.")
    return npm


def stream_output(name: str, proc: subprocess.Popen[str]) -> None:
    assert proc.stdout is not None
    for line in proc.stdout:
        text = f"[{name}] {line}"
        encoding = sys.stdout.encoding or "utf-8"
        safe = text.encode(encoding, errors="replace").decode(encoding, errors="replace")
        print(safe, end="", flush=True)


def wait_url(name: str, url: str, seconds: int = 45) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    print(f"{name}: OK -> {url}")
                    return True
        except Exception:
            time.sleep(1)
    print(f"{name}: HATA -> {url}")
    return False


def stop_process(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main() -> int:
    print("Hinsig SaaS baslatiliyor...", flush=True)
    print("Bu pencere acik kaldigi surece localhost calisir.", flush=True)
    print("", flush=True)

    frontend_cmd = [npm_exe(), "run", "dev"]

    def run_backend() -> None:
        sys.path.insert(0, str(BACKEND))
        try:
            import uvicorn

            uvicorn.run(
                "app.main:app",
                host="127.0.0.1",
                port=8001,
                log_level="info",
            )
        except Exception as exc:
            print(f"[backend] {exc}")

    backend_thread = threading.Thread(target=run_backend, daemon=True)
    backend_thread.start()

    try:
        frontend = subprocess.Popen(
            frontend_cmd,
            cwd=FRONTEND,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )
    except Exception as exc:
        print(f"Frontend baslatilamadi: {exc}", flush=True)
        return 1

    threading.Thread(target=stream_output, args=("frontend", frontend), daemon=True).start()

    backend_ok = wait_url("Backend", "http://127.0.0.1:8001/health")
    frontend_ok = wait_url("Frontend", "http://127.0.0.1:3001")

    print("")
    if backend_ok and frontend_ok:
        print("Hazir.")
        print("Panel   : http://127.0.0.1:3001")
        print("API docs: http://127.0.0.1:8001/docs")
    else:
        print("Bir servis acilmadi. Yukaridaki hata satirina bak.")

    print("")
    print("Kapatmak icin bu pencerede Ctrl+C yap veya pencereyi kapat.")

    frontend_ended_reported = False
    try:
        while True:
            if frontend.poll() is not None:
                if not frontend_ok:
                    print("Frontend kapandi.")
                    return frontend.returncode or 1
                if not frontend_ended_reported:
                    print("Frontend sureci kapandi ama http://127.0.0.1:3001 zaten cevap veriyor.")
                    frontend_ended_reported = True
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nKapatiliyor...")
        stop_process(frontend)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

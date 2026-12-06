# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import signal
import socket
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / 'backend'
FRONTEND = ROOT / 'frontend'


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex(('127.0.0.1', port)) == 0


def run_step(title: str, cmd: list[str], cwd: Path, timeout: int | None = None) -> None:
    print(f'[{title}] running: {" ".join(cmd)}')
    try:
        proc = subprocess.run(cmd, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f'[{title}] timed out after {timeout}s, continuing startup')
        return
    except Exception as exc:
        print(f'[{title}] failed to start: {exc}')
        return
    if proc.returncode != 0:
        print(f'[{title}] failed with exit code {proc.returncode}, continuing startup')


def stream_output(name: str, proc: subprocess.Popen[str]) -> None:
    assert proc.stdout is not None
    for line in proc.stdout:
        print(f'[{name}] {line}', end='')


def main() -> int:
    print('============================================')
    print('  NewsDigest - 智能新闻聚合工具')
    print('============================================')
    print()

    run_step('backend-deps', [sys.executable, '-m', 'pip', 'install', '-r', 'requirements.txt', '-q'], BACKEND)

    frontend_node_modules = FRONTEND / 'node_modules'
    if frontend_node_modules.exists():
        print('[frontend-deps] node_modules already exists, skipping npm install')
    else:
        run_step('frontend-deps', ['cmd', '/c', 'npm', 'install', '-q'], FRONTEND, timeout=300)

    backend_cmd = [sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '8000', '--reload']
    frontend_cmd = ['cmd', '/c', 'npm', 'run', 'dev', '--', '--host', '0.0.0.0']

    backend = None
    if port_in_use(8000):
        print('[backend] port 8000 is already in use, reusing existing backend')
    else:
        backend = subprocess.Popen(
            backend_cmd,
            cwd=BACKEND,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1,
        )
        print('[backend] started')

    frontend = None
    if port_in_use(5173):
        print('[frontend] port 5173 is already in use, reusing existing frontend')
    else:
        frontend = subprocess.Popen(
            frontend_cmd,
            cwd=FRONTEND,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1,
        )
        print('[frontend] started')

    print('Backend:  http://localhost:8000')
    print('API docs: http://localhost:8000/docs')
    print('Frontend: http://localhost:5173')
    print()

    threads = []
    for name, proc in (('backend', backend), ('frontend', frontend)):
        if proc is not None:
            threads.append(threading.Thread(target=stream_output, args=(name, proc), daemon=True))
    for thread in threads:
        thread.start()

    try:
        while True:
            backend_code = backend.poll() if backend is not None else None
            frontend_code = frontend.poll() if frontend is not None else None
            if backend is not None and backend_code is not None:
                print(f'[backend] exited with code {backend_code}')
                backend = None
            if frontend is not None and frontend_code is not None:
                print(f'[frontend] exited with code {frontend_code}')
                if backend is not None:
                    backend.terminate()
                return frontend_code
            threading.Event().wait(0.5)
    except KeyboardInterrupt:
        print('\nShutting down...')
    finally:
        procs = [p for p in (backend, frontend) if p is not None]
        for proc in procs:
            if proc.poll() is None:
                try:
                    proc.send_signal(signal.CTRL_BREAK_EVENT)
                except Exception:
                    proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

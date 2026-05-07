from __future__ import annotations

import socket
import sys
import time


def wait_for(host: str, port: int, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    last_error: Exception | None = None

    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=2):
                print(f"ready: {host}:{port}")
                return
        except OSError as exc:
            last_error = exc
            time.sleep(1)

    raise TimeoutError(f"Timed out waiting for {host}:{port}: {last_error}")


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: wait-for-services.py host:port [host:port ...]", file=sys.stderr)
        return 2

    for target in argv[1:]:
        host, raw_port = target.rsplit(":", 1)
        wait_for(host, int(raw_port))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

"""Health check of the mail catcher: `python -m sudoo.mailcatcher.health` exits 0 when it answers on its port. Only
the standard library, so the check every half minute costs little (`sudoo.sh mailcatcher --check` does the same, but
loads the whole command line)."""

from __future__ import annotations

import socket
import sys

from sudoo.mailcatcher import PORT


def answers(port: int = PORT) -> bool:
    """True when the catcher greets on its port."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
            banner = sock.recv(512)
            sock.sendall(b"QUIT\r\n")
            return banner.startswith(b"220 ")
    except OSError:
        return False


if __name__ == "__main__":
    sys.exit(0 if answers() else 1)

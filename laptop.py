"""Forward an owner-authorized session over an existing SSH login."""

import argparse
import os
import re
import secrets
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="SSH alias of the gateway host")
    parser.add_argument("profile")
    parser.add_argument("peer")
    a = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_@.-]*", a.host) or not all(
        re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", x) for x in (a.profile, a.peer)
    ):
        parser.error("Use an SSH host alias and two local profile names")
    os.umask(0o077)
    config = Path.home() / ".config" / "heurekai"
    config.mkdir(parents=True, exist_ok=True)
    local = config / "active.sock"
    if local.exists() or local.is_symlink():
        parser.error(f"{local} is occupied. Close the other session first.")
    remote = "/run/heurekai-" + secrets.token_hex(12) + ".sock"
    command = f'uid=$(id -u); if [ "$uid" = 0 ]; then prefix=""; else prefix=sudo; fi; exec $prefix /opt/heurekai/session {a.profile} {a.peer} {remote} "$uid"'
    try:
        return subprocess.call(
            [
                "ssh",
                "-t",
                "-o",
                "ExitOnForwardFailure=yes",
                "-o",
                "ControlPath=none",
                "-L",
                f"{local}:{remote}",
                a.host,
                command,
            ]
        )
    finally:
        if local.is_socket():
            local.unlink()


if __name__ == "__main__":
    raise SystemExit(main())

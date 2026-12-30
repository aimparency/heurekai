"""Public directory hint plus an independent owner-side authorization."""

import hashlib
import json
import os
import tempfile
from pathlib import Path


def authorization(state, root):
    return state / ".directories" / hashlib.sha256(os.fsencode(root)).hexdigest()


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps(data).encode() + b"\n")
    os.replace(tmp.name, path)


def select(state, name, peer, load):
    root = Path.cwd().resolve()
    data = load(name)
    if not data.get("token"):
        raise ValueError("Registration incomplete")
    contact = data["contacts"].get(peer)
    if peer and (not contact or contact["status"] != "connected"):
        raise ValueError("Select an approved, connected peer")
    folder = root / ".heurekai"
    if folder.is_symlink():
        raise ValueError("Refusing a linked .heurekai directory")
    folder.mkdir(mode=0o700, exist_ok=True)
    file = folder / "identity.json"
    if file.is_symlink():
        raise ValueError("Refusing a linked identity file")
    auth = authorization(state, root)
    auth.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write(file, {"profile": name})
    write(
        auth,
        {
            "profile": name,
            "identity": data["user"],
            "peer": peer,
            "contact": contact["user"] if contact else None,
            "room": contact["room"] if contact else None,
        },
    )


def discover(state, load):
    start = Path.cwd().resolve()
    for root in (start, *start.parents):
        folder = root / ".heurekai"
        if folder.is_symlink():
            break
        if folder.exists():
            file = folder / "identity.json"
            auth = authorization(state, root)
            if file.is_symlink() or not file.is_file() or not auth.is_file():
                break
            info = json.loads(auth.read_text())
            if file.stat().st_size > 512 or json.loads(file.read_text()) != {
                "profile": info["profile"]
            }:
                break
            data = load(info["profile"])
            if data["user"] != info["identity"]:
                break
            if info["peer"]:
                contact = data["contacts"].get(info["peer"], {})
                if (
                    contact.get("user") != info["contact"]
                    or contact.get("room") != info["room"]
                ):
                    break
            return info
        if (root / ".git").exists() or (root / ".bowman").exists():
            break
    raise ValueError(
        "No authorized identity here. Run heurekai use NAME [PEER] in the intended directory."
    )


def unlink(state):
    authorization(state, Path.cwd().resolve()).unlink(missing_ok=True)

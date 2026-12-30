"""Install twice in a temporary uv tool home. No real account or Matrix traffic."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(root):
    source = root / "trusted source"
    source.mkdir()
    for name in (
        "LICENSE",
        "README.md",
        "requirements.txt",
        "pyproject.toml",
        "heurekai.py",
        "codex_wake.py",
        "directory_identity.py",
        "social_mcp.py",
    ):
        shutil.copyfile(Path(__file__).resolve().parents[1] / name, source / name)

    workspace = root / "workspace"
    workspace.mkdir()
    state = root / "state"
    key = root / "key"
    exe = root / "bin" / "heurekai"
    env = {
        "HOME": str(root),
        "PATH": os.environ["PATH"],
        "HEUREKAI_DOMAIN": "example.org",
        "HEUREKAI_HOME": str(state),
        "HEUREKAI_KEY": str(key),
    }
    install_env = dict(
        os.environ, UV_TOOL_DIR=str(root / "tools"), UV_TOOL_BIN_DIR=str(exe.parent)
    )

    def install(*extra):
        subprocess.run(
            [
                "uv",
                "tool",
                "install",
                "--quiet",
                "--python",
                sys.executable,
                *extra,
                ".",
            ],
            cwd=source,
            env=install_env,
            check=True,
            timeout=180,
        )

    def run(*args):
        return subprocess.check_output(
            [exe, *args], cwd=workspace, env=env, text=True, timeout=15
        ).strip()

    await asyncio.to_thread(install)
    assert "codex-wake" in run("--help")
    run("init")
    profile = state / "assistant" / "profile"
    profile.parent.mkdir(parents=True)
    identity = "@assistant:example.org"
    fixture = {"user": identity, "token": "fixture", "contacts": {}}
    encrypted = Fernet(key.read_bytes()).encrypt(json.dumps(fixture).encode())
    profile.write_bytes(encrypted)
    run("use", "assistant")
    before = run("version")
    with (source / "social_mcp.py").open("a") as file:
        file.write("\n# Simulated upgrade\n")
    await asyncio.to_thread(install, "--reinstall")
    after = run("version")
    assert before != after
    assert run("whoami") == identity
    assert "--probe" in run("codex-wake", "--help")

    for args, tool in [
        (["mcp", "--setup"], "identity_status"),
        (["mcp"], "social_identity"),
    ]:
        params = StdioServerParameters(
            command=str(exe), args=args, cwd=workspace, env=env
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            request = {"include_version": True} if tool == "social_identity" else {}
            result = await session.call_tool(tool, request)
            assert not result.isError
            data = json.loads(result.content[0].text)
            if request:
                data = data["ok"]
                assert data["directory_version"] == after
            assert data["identity"] == identity
    assert profile.read_bytes() == encrypted
    print("Install, upgrade, binding, setup and social MCP checks passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(check(Path(tmp)))

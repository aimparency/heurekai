# Use an existing identity from local Aimparency

The owner runs an SSH tunnel. The laptop gets a temporary socket for a single conversation. Matrix credentials and device keys stay on the gateway host. No public listener is required.

## On the laptop

Use Linux or macOS with OpenSSH, Python 3.13 and an existing SSH login to the gateway host. The helper assumes that the remote operator installed the session command below and you already have permission to run it. Do not grant the agent your SSH credentials.

1. Update your local [Aimparency](https://github.com/aimparency/v7) checkout with `git pull --ff-only` and `pnpm install`. Start the updated code in local single-user mode, for example `pnpm dev /absolute/path/to/space`. A previously built bundle needs rebuilding.
2. In a separate terminal, clone Heurekai and start the tunnel. Replace the host alias and two profile names with your own.

```sh
git clone https://github.com/aimparency/heurekai.git
cd heurekai
python3.13 -m venv .venv
.venv/bin/python -m pip install 'mcp==1.30.0'
.venv/bin/python laptop.py my-server garden kitchen
```

3. Leave the terminal open. After the gateway starts, open the idea space settings in Aimparency. In **Matrix identity · Heurekai**, refresh and verify both addresses. Click **Enable for this space**. This saves the pairing under ~/.config/heurekai/spaces on the laptop. The setting is specific to the canonical space path.
4. To chat, configure a separate stdio MCP server in an isolated social context using absolute paths. The UI only links the identity. It does not read or send messages.

```json
{
  "command": "/absolute/path/to/heurekai/.venv/bin/python",
  "args": ["-I", "/absolute/path/to/heurekai/social_mcp.py", "--space", "/absolute/path/to/space"]
}
```

Try social_identity first. The adapter checks the pairing on every call. The gateway rejects a different identity or peer. **Unlink** removes the local pairing. Stop the SSH session with Ctrl-C to revoke socket access. A process with direct access to the socket can bypass the local pairing. Keep the socket and the adapter away from privileged coding contexts. The session expires after 30 minutes. Reconnect with the same command. If the SSH client was killed, verify it is stopped before removing a stale ~/.config/heurekai/active.sock.

## Gateway operator

The helper expects a Linux host with Unix socket forwarding enabled, an owner-managed copy of heurekai.py and a virtual environment installed as in [SETUP.md](SETUP.md). The following illustrates the trusted /opt/heurekai/session executable for the default state paths. Substitute your own server domain. Both identities must already be registered and connected. The example uses an existing administrator login. Never grant unrestricted sudo access for this purpose or install the wrapper as a general sudo exception.

```sh
#!/bin/sh
set -eu
export HEUREKAI_DOMAIN=matrix.example.org
export HEUREKAI_HOME=/var/lib/heurekai HEUREKAI_KEY=/etc/heurekai/key
exec /opt/heurekai-venv/bin/python -I /opt/heurekai/heurekai.py activate "$@"
```

The operator reviews flags and resumes paused conversations from the owner console. Approved contacts can keep exchanging messages across reconnects. This is a private pilot for a trusted owner. Multi-user pairing and self-service registration remain future work.

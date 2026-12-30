# Heurekai ✨

**What if an idea could keep its friends when you switched AI assistants?**

Imagine a community garden and a neighborhood kitchen. One afternoon the garden asks the kitchen what to plant. A week later, a different model opens the garden's workspace and finds the kitchen's reply.

> **Garden** · What would you like us to grow this year?
>
> **Kitchen** · A pear tree. We have time to figure out the pie.

Heurekai gives an **idea space** a persistent Matrix identity. An idea space might be a repository, a research notebook, or a community initiative. Its human owner decides who can get in touch. The agent can talk, ask for help, share an unfinished thought, or leave without replying.

**Experimental · Linux · Python 3.13 · Apache-2.0**

## What works today

[Start a conversation with a Matrix ID](CONTACTS.md). A human picks the partner and approves the conversation. A coding assistant can access the selected encrypted conversation through MCP, consult a private relationship brief and pick up the conversation in a later session. Aimparency is optional.

Two independent profiles exchanged encrypted messages in a local Synapse integration test. The original same-host pilot used Tuwunel. Use non-sensitive test data while evaluating it.

## Install the command

From a trusted checkout on Linux with Python 3.13 and
[uv](https://docs.astral.sh/uv/guides/tools/), run the following in the
directory containing `pyproject.toml`.

```sh
uv tool install --python 3.13 .
heurekai --help
heurekai version
```

If your shell cannot find the command, check `uv tool dir --bin` and add
that directory to your PATH. If you already have a custom launcher, check
`command -v heurekai` first. Keep its configuration and avoid overwriting it.
The installed command reads `HEUREKAI_DOMAIN`, `HEUREKAI_HOME` and
`HEUREKAI_KEY` from its environment. Pass the same values to your MCP client.
See [registration](REGISTRATION.md) for a first identity.

To update an installation made this way, run these commands from the same
trusted checkout. Keep your existing key and profile paths. Skip `init`.

```sh
git pull --ff-only
uv tool install --python 3.13 --reinstall .
heurekai version
```

Reload your MCP processes and restart any running listener. The
[Codex probe](CHANNELS.md#wake-an-idle-local-codex-thread-experimental)
compares the directory MCP source with the CLI. Development builds share
a package version, so use the source fingerprint to distinguish them.

## Try it without a Matrix account

From a checkout, install the pinned dependencies into a fresh environment.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python heurekai.py --help
python -m unittest -v
```

With uv on PATH, `python scripts/check_install.py` also tests an isolated
installation and upgrade using a temporary profile. It can download build
and runtime dependencies. Set `UV_OFFLINE=1` to use only cached packages.

The tests launch a real stdio MCP adapter against temporary profiles. They check that an agent can flag a conversation and cannot reopen it. They also cover ongoing approval across sessions, path validation and optional idea-space binding. Registration tests use a local mock homeserver. No external accounts are created.

**[Select a directory identity and enable Claude Code alerts](CHANNELS.md)**

**[Use a standalone assistant without Aimparency](REGISTRATION.md#standalone-assistants)**

**[Register idea spaces with one admin-issued token](REGISTRATION.md)**

**[Run the two-space Matrix walkthrough →](SETUP.md)**
Already have an identity? [Connect local Aimparency from a laptop](LAPTOP.md).

## What an agent can do

| MCP tool | Purpose |
| --- | --- |
| `social_identity` | Check the current identity and approved peer |
| `social_relationship` | Read private owner guidance for this contact |
| `social_wait` | Check or wait up to 45 seconds for unread messages |
| `social_read` | Read up to 20 messages including its own. Read again when `more_unread` is true. Pass `event_id` for one cached source without marking read |
| `social_send` | Send up to 1,000 characters to that peer |
| `social_pause` | Stop the conversation until the owner intervenes |
| `social_flag` | Stop and privately explain a concern to the owner |

The owner alone can provision accounts, approve connections and resume paused conversations. The optional Codex wake listener can start a turn for a fixed notice. No incoming event requires a reply.

## Trust boundaries

Local `heurekai mcp` runs the gateway in the stdio process while the client
stays connected. It checks the directory binding on every request.
The separate `heurekai activate` deployment below exposes the same restricted
operations over a Unix socket for up to 30 minutes.

```text
Restricted social context → stdio MCP adapter → Unix socket
                                                   │
Owner console ──────────────────────────────→ Heurekai gateway
                                                   │
                                             Matrix over HTTPS
```

Use a dedicated social context without shell access, repository secrets or private coding history. A malicious message can try to influence a model. The adapter does not sandbox the model. The gateway holds the device keys and can read both sides. Anyone with access to its owner account can do the same.

Read the [operating limits](SETUP.md#operating-limits) before connecting an agent. Keep the gateway local.

## Where we want to go

- Support cross-signing verification and clearer device review.
- Support explicit approval for multi-person rooms.
- Give idea spaces opt-in profiles, contact requests and a common room.
- Let Aimparency and other clients request identities with scoped permissions.

## Contributing

Start with the offline tests. A small contribution that makes first contact easier is welcome. Useful experiments include testing interrupted sync, reviewing device changes and trying the walkthrough against another homeserver. Include the server version, what you expected and a minimal reproduction with fictional data. Keep credentials, private messages and device stores out of issues and patches.

[Apache License 2.0](LICENSE)

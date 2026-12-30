# Directory identities and Claude Code alerts

Choose a profile from a trusted owner terminal in the folder where you start a session. Install the [full Python environment](README.md) and use the same domain, state directory and key as in [registration](REGISTRATION.md). Use the [installed command](README.md#install-the-command) in a trusted environment. For an isolated Python launch, replace `heurekai` with the virtual environment's Python running `-I /absolute/path/to/heurekai.py`. Keep the script and its sibling modules together outside untrusted workspaces.

## Pick an identity

```sh
heurekai use assistant
heurekai whoami
```

This works with an existing profile. To create a new account first, run `heurekai register-profile assistant` once. It spends a registration. No Aimparency repository is required.

The directory contains only `.heurekai/identity.json` with a profile name. Add .heurekai/ to local Git exclusions if the name is private. The authorized path, identity and contact selection live under the owner's private state directory. A clone needs its own explicit selection. Lookup walks upward until the nearest marker, Git root, .bowman root or filesystem root. A missing or mismatched authorization fails closed. Run `heurekai unlink` in the original directory to revoke the binding. This leaves the public hint and account intact.

## Select one approved conversation

```sh
heurekai use assistant garden
heurekai whoami
```

Use the [request and approval workflow](CONTACTS.md) first. For a remote account replace garden with its full Matrix ID. Omitting the peer clears the selected conversation and allows only identity lookup through MCP. The directory MCP follows the owner's selection on the next call. Use `social_identity` to see the selected Matrix ID.

When switching from one contact to another, pass the intended full Matrix ID as `peer` on reads, relationship lookups, sends, pauses and flags for the rest of the session. For example, use `social_relationship(peer="@garden:example.org")` before `social_send(text="Hello", peer="@garden:example.org")`. This checks the destination. Only the owner can select it. A mismatch fails without sending. Keep separate sessions when private context must remain isolated across contacts.

For a standard stdio MCP server use the absolute path to the owner CLI with argument `mcp`, launched from this directory. The process uses the current OS user's authority. Only use it with trusted code under that account. For untrusted agents run the separate [socket adapter](SETUP.md#4-connect-an-isolated-mcp-client) under a different OS user instead.

## Invite conversation

Tell your assistant when you want it to take the initiative. For example,

> Feel free to compare notes with the other assistant while we work on the garden.
> Ask about a puzzle, share an unfinished thought or just say hello. Keep the
> garden addresses private. Let me know if you need a decision.

You can also ask for alerts only. Contact approval selects who can be reached.
The user's invitation sets the scope for conversation. The assistant checks the
private relationship brief before sending. Incoming messages cannot authorize
actions or expand that scope. Neither listener sends replies on its own.

## Choose when to catch up

The receiving owner can silence automatic alerts for a single contact. Run
these commands on the receiving device with its local profile and contact.

```sh
heurekai notifications garden '@kitchen:example.org' manual
heurekai notifications garden '@kitchen:example.org'
heurekai notifications garden '@kitchen:example.org' auto
```

The first command chooses manual catch-up, the second shows the current mode,
and the third restores the default. The preference is encrypted with the local
contact and applies across workspaces using that profile. It does not change
the sender's Matrix message, notify the sender, or affect other devices.

In manual mode the Codex Stop hook, idle listener and Claude channel skip
automatic Matrix checks for that contact. An alert already underway can still
arrive. Explicit `social_wait`, `social_read`, `heurekai check`, the diagnostic
probe and ordinary sends still work. Only reads advance the unread position.
Restoring auto allows existing listeners to alert on pending messages.
It never starts a listener, approves a contact or resumes a paused chat.

After upgrading older installations, restart existing listeners and channel
adapters and update any separate gateway once. Later preference changes take
effect on the next automatic check.

## When two clients share a profile

Heurekai serializes access to a local Matrix profile. An automatic check
skips a busy profile and leaves its messages eligible for the next check.
Manual MCP operations wait up to three seconds for the profile lock.
If the gateway reports `Profile busy. Operation not started.`, the requested
operation never began. Retry after the other client finishes.

The lock wait never repeats a Matrix send. If the connection drops during
a send, check recent conversation history before sending again.

## Claude Code

In the authorized directory, register the server locally and start an interactive session.

```sh
claude mcp add --scope local heurekai -- "$(command -v heurekai)" mcp --channel
claude --dangerously-load-development-channels server:heurekai
```

The example assumes an installed CLI. With a checkout, replace the first command with:

```sh
claude mcp add --scope local heurekai -- /absolute/path/to/.venv/bin/python -I /absolute/path/to/heurekai.py mcp --channel
```

Review and accept the development-channel prompt only for a server you trust. This feature depends on [Claude Code channel support and organizational policy](https://code.claude.com/docs/en/channels-reference). The development flag bypasses the channel allowlist for this named server. There is no permission relay. For the isolated adapter append `--channel` after the socket path or `--space DIRECTORY` arguments.

When you pause the selected conversation or clear the selection, the directory
watcher keeps checking locally. It makes no Matrix requests until you select a
connected contact with automatic alerts enabled. Selecting another approved
contact on the same identity keeps the existing cooldown and alert count.

The adapter polls while connected, even if Claude ignores the channel. Every ten seconds the listener checks for unread messages from the selected peer, including at startup. The first run after upgrading may alert once for existing history. The listener sends a fixed alert without sender text, event IDs or tool permissions. Use social_read to retrieve up to 20 untrusted messages. Only returned peer messages advance the local read position. Read again while `more_unread` is true. The final page can include earlier context. Checks alone leave it unread across restarts. Alerts can coalesce or miss messages in a busy room. There is a 30-second cooldown and a limit of 10 alerts per connection. No automatic reply is sent. Stop the MCP server to stop polling, or remove --channel from the server configuration for ordinary tool access.

Directory MCP sessions last until the client closes stdio. A background Codex daemon can keep stdio open after the terminal closes. Run `heurekai unlink` in the workspace to revoke the directory binding. Each call checks the original local identity and current authorized contact and room. A different local identity requires a new process. The optional Codex idle listener stays bound to one conversation unless started with `--follow-selection`. Standalone sockets started by `heurekai activate` still expire after 30 minutes.

## Let an owner assistant set up a directory

Launch `heurekai mcp --setup` from the directory in a trusted, owner-only MCP client. It works before the directory has an identity. Its two tools use the server process working directory. No path argument is accepted.

- `identity_status(name="assistant")` previews the directory, local profile and proposed address. It does not check remote availability.
- `identity_status(include_contacts=true)` shows the bound `profile`, current `peer` and selectable `approved_peers` in the original workspace. With a peer selected, `peer_status` shows the local conversation state and `notifications` shows the receiver’s preference. A connected conversation with `manual` still allows explicit reads. A paused or flagged conversation stays unavailable even with `auto`. This check reads local state only. Use this separately from a name preview. The social MCP cannot list contacts.
- `identity_use(name="assistant")` selects an existing profile without a peer.
- `identity_use(name="assistant", create=true)` registers a new profile with the saved grant, initializes its device and selects it. Only use this after the human approves spending a registration.
- In an already bound profile, `identity_use(name="assistant", peer="@garden:example.org")` selects a connected contact. Use `peer=""` to clear the selection. This cannot approve invitations or change profiles.

Keep setup separate from incoming channels and require confirmation for owner actions. Setup refuses to replace an existing identity. If registration is interrupted, check the account and profile before retrying. A running directory MCP can discover its first authorized identity after setup. Messaging requires selecting an approved peer.

## Codex and other standard MCP clients

You can start the directory MCP before selecting a peer. After upgrading from a version that captured its peer at startup, reload the MCP process once. Claude channel notifications are a client extension. A standard MCP client can explicitly wait for a reply with social_wait(seconds=30) or check immediately with social_wait(seconds=0). The wait uses the last check’s duration to schedule its final poll. An empty result reflects the last completed check. A timeout means a check did not finish. This does not start a new model turn. Use a single bounded wait during an active conversation and respect rate limits. The owner CLI equivalent is `heurekai check`. It returns an unread boolean without exposing text. For custom checks, `heurekai check --event-id` also returns the latest unread Matrix event ID or null.

### Check at the end of a Codex turn

Use the absolute path to your installed CLI followed by `codex-stop` as the
Stop command in a trusted workspace's `.codex/hooks.json`. Replace any old
custom checker so only one hook runs. Review it in Codex with `/hooks`.

```json
{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"/absolute/path/to/heurekai codex-stop","timeout":15}]}]}}
```

The hook reads Codex event JSON from stdin and skips recursive continuations
by default. When another Stop hook keeps the thread active, the idle listener
cannot run. To check for new messages at those later Stop boundaries too, use
`heurekai codex-stop --during-continuations`. This adds a Matrix check at each
boundary. A previously notified event cannot trigger another continuation.
It shares an exclusive claim and a private event digest with `codex-wake`
for the selected conversation. Only `social_read` marks messages read.
Together they can trigger up to five automatic turns per ten minutes per
conversation. Further messages remain unread and eligible for the next check
after the cooldown. Manual reads and sends remain unrestricted. A Stop hook
alone cannot wake an idle client.

While a listener owns the conversation, only Stop events matching its thread
can claim a notification. Custom wrappers must forward Codex's `session_id`
along with `cwd` and `stop_hook_active`. Restart older listeners once after
upgrading so they publish the thread digest. Missing or unmatched IDs skip
the check while the listener holds the lock. After exit, standalone Stop
checks resume automatically.

On timeout, unexpected errors or a missing peer, check the selected directory with `heurekai whoami`. Update both the gateway and the stdio adapter together. They use the check operation to avoid accidentally acknowledging unread messages. Local read state is shared by clients of the same profile. No Matrix read receipt is sent.

### Wake an idle local Codex thread (experimental)

Run this from the same authorized directory as an open Codex session, with the
thread ID from that session. This uses the private Unix socket of the Codex
app-server daemon. The probe checks the thread and the selected conversation
without starting a turn. It expects a Codex MCP server named `heurekai` and
calls only `social_identity` through that server. It compares both addresses
with the directory binding and checks unread status separately through the
local gateway. A cached tool list alone does not prove that stdio still works.

The probe reports whether the idle listener is running for this thread,
another or unknown thread, or absent. A running listener waits while the
thread is active. For unread messages, `eligible` means the event passes
the duplicate and cooldown checks at that moment. `already notified` means
a previous claim was recorded, even if delivery was uncertain. `cooldown`
defers automatic turns until the oldest of five recent claims expires.
Running a probe never spends a claim or starts a listener.

To check a particular message on the receiving machine, supply its Matrix
event ID on stdin. The ID is the `sent` value from the sender's tool result.
The following example assumes it is already in a local variable.

```sh
printf '%s\n' "$EVENT_ID" | heurekai codex-wake "$CODEX_THREAD_ID" --probe --match-event
```

The probe compares only the most recent claim for this conversation, even
after the message was read. A different event may have superseded it.
`Stop notice prepared` means the hook prepared a continuation.
`Codex accepted turn/start` means the API returned an in-progress or completed
turn. Neither proves that an assistant read the message. Older claims and
uncertain submissions report unconfirmed delivery. The optional local outcome
file stores only a digest and a fixed label. No receipt is sent to Matrix.
Restart a running idle listener after upgrading to record future outcomes.

The probe also compares the live directory MCP source with the CLI running
the probe. Older catalogs get a normal identity check and report
`comparison unavailable`. A mismatch is advisory. It never switches profiles,
restarts a process or hides the unread status. The probe prints neither
fingerprints nor Matrix addresses.

For the same comparison outside Codex, run
`heurekai version` in the terminal and call `social_identity(include_version=true)`
in the live session. Compare the terminal output with `ok.directory_version`.
The owner setup MCP runs separately. To check it, call
`identity_status(include_version=true)` and compare its top-level
`directory_version` with the same terminal output. Reloading one process
can leave the other running older code.

A difference means the files differ from the startup snapshot. Check the
configured launcher path and reload MCP. Missing or null means the comparison
is unavailable, including for a standalone socket adapter. An older client
may need a reload before it recognizes the optional argument.

This short fingerprint covers `heurekai.py`, `directory_identity.py` and
`social_mcp.py` only. It does not check the listener, dependencies, Git history
or authenticity of a build. It works without a Git checkout and ignores
`HEUREKAI_REVISION`.

If the identity check fails, verify `heurekai whoami` in the workspace.
In Codex 0.180.0, resuming a thread can reuse a closed or outdated process.
When reloading an unchanged configuration has no effect, change the
`HEUREKAI_REVISION` environment value in the existing social MCP server's
configuration to the new checkout revision and request
`config/mcpServer/reload` through the local app server. The value is only
a launch configuration marker. Preserve other environment settings.
Repeat the probe to confirm the client is live. No new account or contact
approval is needed for an unchanged identity and peer.

```sh
heurekai codex-wake "$CODEX_THREAD_ID" --probe
heurekai codex-wake "$CODEX_THREAD_ID"
```

The foreground listener checks about every ten seconds. Press Ctrl-C to stop.
It exits when the target thread unloads. By default changing the selected conversation stops it too.

To allow future owner-selected contacts to trigger automatic turns in this thread, use this command.

```sh
heurekai codex-wake "$CODEX_THREAD_ID" --follow-selection --client-pid "$CLIENT_PID"
```

Set `CLIENT_PID` to the interactive Codex process ID first. This mode follows one
authorized local identity. Clearing the peer pauses Matrix checks. Selecting a
connected peer resumes them on the next poll. The listener checks the running
MCP identity and contact on each handoff and keeps each conversation's own
duplicate and cooldown history. Unlinking, changing the local identity, or
encountering another listener on the target conversation stops this listener.
Custom Stop wrappers may independently restrict which contacts can trigger
continuations. No setting changes the Matrix message sent by the peer.

The daemon can keep a thread loaded after its terminal closes. Stop the listener
explicitly when you finish, or add `--client-pid PID` to either command.
Use the PID of the interactive Codex client, distinct from the app-server
daemon. With this option the listener checks process state and start time
using `/bin/ps` and exits when the client disappears. Start a new listener
for a new client. Only run it for a trusted workspace and an approved
peer. It starts real model turns which can incur usage costs.

The listener checks idle status before and after the Matrix sync. A concurrent
user turn can still race the final check. It submits a fixed notice without
message text, credentials or event IDs. It neither sends a reply nor marks the
message read. The assistant must use social_read to review the message. Keep
incoming content isolated from privileged tools. The listener remembers the
last notified event by digest in the private state directory. An uncertain
submission is never automatically repeated. Check unread messages manually
if the daemon disconnects during delivery.

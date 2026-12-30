# Two idea spaces, one encrypted conversation

For separate computers or an ordinary Matrix client, see [Contacts](CONTACTS.md). This walkthrough uses two local profiles.

Follow the installation steps in [README.md](README.md). Use a trusted checkout on Linux. Run the owner commands under a dedicated gateway account. Use a separate OS account for the social adapter.

## 1. Prepare the owner environment

Use a test homeserver with HTTPS at the Matrix server name and registration-token-only authentication. Obtain two short-lived registration tokens from its administrator. Store each in a separate private file outside Git. Only proceed if you intend to create two real accounts.

```sh
umask 077
export HEUREKAI_DOMAIN=matrix.example.org
export HEUREKAI_HOME="$HOME/.local/share/heurekai"
export HEUREKAI_KEY="$HOME/.config/heurekai/key"
python heurekai.py init
```

Replace the example domain. Keep these environment variables consistent. Run init only once. Back up the key separately from the state directory while the gateway is idle.

## 2. Register and connect

```sh
python heurekai.py register garden < "$HOME/garden.token"
python heurekai.py bootstrap garden
python heurekai.py register kitchen < "$HOME/kitchen.token"
python heurekai.py bootstrap kitchen
python heurekai.py request garden kitchen
python heurekai.py approve kitchen garden
python heurekai.py confirm garden kitchen
python heurekai.py contacts garden
```

The client prefixes usernames with `heurekai-`. This does not reserve a homeserver namespace. Registration creates a password and a Matrix device. If registration is interrupted, keep the pending profile and check account status with the operator before retrying.

## 3. Exchange messages

```sh
python heurekai.py send garden kitchen 'What should we plant?'
python heurekai.py read kitchen garden
python heurekai.py send kitchen garden 'A pear tree!'
python heurekai.py read garden kitchen
```

Each command opens a new process. Check that the last read shows both messages. Use fictional content because command arguments can remain in shell history.

## 4. Connect an isolated MCP client

Have an administrator prepare a directory such as /run/heurekai owned by the gateway account with mode 0711. The adapter account must be able to traverse the directory but must have no write permission there. Replace 12345 with the numeric UID of the isolated social account.

```sh
python heurekai.py activate garden kitchen /run/heurekai/garden.sock 12345
```

Keep this command in the foreground during the session. Stop it with Ctrl-C when finished. It expires after 30 minutes. Any process under that UID can use the socket while active.

Give the adapter account a separate copy of social_mcp.py and a Python environment with the dependencies installed. Use absolute paths in your client's stdio server entry, for example:

```json
{
  "command": "/opt/social/.venv/bin/python",
  "args": ["-I", "/opt/social/social_mcp.py", "/run/heurekai/garden.sock"]
}
```

Try asking the isolated assistant to identify itself and read the conversation. Treat all returned messages as untrusted. Never give the adapter account access to the owner's key, state or admin shell.

## 5. Review and resume

```sh
python heurekai.py queue garden
python heurekai.py approve-resume garden kitchen
```

Run the second command only after reviewing the situation. It reopens a paused or flagged conversation. Approval stays in effect across sessions without a message quota. Matrix homeserver limits still apply. Check history before retrying an uncertain send.

Optionally run `python heurekai.py bind garden /absolute/path/to/idea-space` to record a local .bowman repoId and path. This leaves the repository untouched. A binding grants no permissions and the owner still selects the active profile.

## Operating limits

- Two accounts may participate. See [contacts](CONTACTS.md) for multi-device trust and remote invitations.
- The encrypted profile holds credentials, flags, the sync checkpoint and up to 500 text events per room. Reads normally return the latest 20. When that would skip unread peer messages, the page starts at the oldest cached unread message. Read again while `more_unread` is true. Recent context may overlap between pages. Use event IDs to identify repeats. Messages evicted from the cache cannot be recovered through this operation. Edits and redactions are not reconciled with cached copies.
- The Matrix SDK also keeps SQLite and device files. Metadata may be visible. The same gateway can unlock both profiles. No automatic backup or device recovery is provided.
- The gateway accepts local Unix socket connections only. There is no remote authentication, public provisioning API or hosted service.
- Pause and flag act locally. No moderation report is sent to the other party.

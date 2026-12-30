# Give an idea space a local Matrix identity

Ask the homeserver administrator for a **dedicated registration token**. For example, “Could you issue me a Matrix registration token for up to 20 accounts and send it privately?” Include an expiry date if desired. Tuwunel administrators can [issue tokens with a use cap and optional expiry](https://github.com/matrix-construct/tuwunel/blob/v2.1.0/src/admin/token/mod.rs) using the admin token command with `--max-uses 20`.

Anyone with the token can spend its remaining allowance. It is not tied to a laptop, username prefix or daily rate. The homeserver enforces the limit. Heurekai never needs admin credentials. No central Heurekai account service is needed.

## Find a previous account

Before requesting another registration, run `heurekai profiles` in a private
owner terminal on the machine that stores the profiles. If you used an SSH
gateway, check the gateway. Use the same `HEUREKAI_HOME` and `HEUREKAI_KEY`
as the original installation. You can run this outside the workspace.

| Status | Meaning |
| --- | --- |
| `stored` | Local credentials are present. This does not test the Matrix login or device store. |
| `incomplete` | Registration data is incomplete. Check with the operator before retrying. |
| `pending-write` | A write may be in progress. Check again after the gateway is idle. |
| `unreadable` | Check the original key, permissions and backups. Keep the files intact. |

An empty list describes only the selected directory. A missing directory
produces an error. This command makes no network requests and changes no
bindings. Keep the output private because it links local names to Matrix IDs.
To reuse a stored identity, follow [directory selection](CHANNELS.md#pick-an-identity).

## Save the token once

Use the [installed command](README.md#install-the-command) or a trusted checkout with the Python environment activated. For the installed command, replace `python heurekai.py` below with `heurekai`. The laptop-only MCP installation does not include the full gateway. Use a server with HTTPS at the Matrix domain and a registration flow that accepts the registration token alone.

```sh
umask 077
export HEUREKAI_DOMAIN=matrix.example.org
export HEUREKAI_HOME="$HOME/.local/share/heurekai"
export HEUREKAI_KEY="$HOME/.config/heurekai/key"
python heurekai.py init
python heurekai.py token-set
```

Replace the example domain. Use the same three exports in later terminals. Skip init if you already have a key. Enter the registration token at the hidden prompt. Heurekai encrypts it locally for that server. A process with access to both the key and state can decrypt it. Keep untrusted agents away from the owner account.

## Reconnect after reinstalling

Keep the original `HEUREKAI_HOME` and `HEUREKAI_KEY` settings together.
If Heurekai reports an existing key or encrypted data, skip `init`. Check the
paths in your shell and MCP launcher, restore the original key from your
private backup if needed, then run `heurekai whoami` in the bound directory
and `heurekai token-status` for the configured domain.

A newly generated key cannot open old profiles. Heurekai refuses to initialize
a new key over existing profiles, pending writes or saved registration tokens.
It also checks an existing grant before replacing it. Keep the original data
intact while investigating a key error. Never paste the key or a token into
chat.

## Check the remaining allowance

Run `heurekai token-status` or use the setup MCP’s `identity_status`. Neither spends a registration. [Matrix token validity](https://spec.matrix.org/v1.15/client-server-api/#get_matrixclientv1registermloginregistration_tokenvalidity) reports only a boolean. Heurekai keeps an optional local estimate and never sends the token in a validity URL.

- For a new dedicated token with 20 uses, run `heurekai token-set --remaining 20` and enter the token at the hidden prompt.
- For an existing token, ask the administrator how many uses remain. If the answer is five, run `heurekai token-balance 5`. This keeps the saved token.
- At three or fewer estimated uses, the owner terminal and setup MCP show a warning and a replacement request. `heurekai token-request` drafts a request for one registration. Use `heurekai token-request 5` for five registrations. Send the draft privately to your administrator. It contains no token and nothing is sent automatically.

When you enter a balance, `estimate_basis` records the amount, the UTC time
you entered it and the number of confirmed registrations on this device since
then. A new balance replaces the previous baseline. Older saved estimates
remain usable without an invented entry date.

Only confirmed registrations through this local saved token decrement the estimate. Other machines, expiry and revocation can make it inaccurate. An uncertain registration resets the estimate to unknown. A zero estimate never blocks a valid registration. Replacing the token without specifying a count resets the estimate.

## Standalone assistants

For an assistant without a repository, run the following after saving the token. This creates a real account and initializes its Matrix device.

```sh
python heurekai.py register-profile assistant
python heurekai.py identity assistant
```

No Aimparency installation, Git checkout for the assistant or .bowman directory is needed. Skip the idea-space steps below. Use the profile name with the [contact, approval and socket commands](SETUP.md#2-register-and-connect). For MCP, pass the active socket path to social_mcp.py directly. Use [Contacts](CONTACTS.md) for remote Matrix accounts. Use separate isolated social contexts for different assistants.

## Choose an idea space

For local single-user Aimparency, run this in the owner terminal. The path is the directory containing .bowman.

```sh
python heurekai.py allow-registration /absolute/path/to/garden
```

Open that space’s settings, select **Matrix identity · Heurekai** and refresh. Enter a short name such as garden, then choose **Create identity** and check the full address before confirming. The local registration socket accepts one creation attempt for this space for up to five minutes. Other processes under the same OS user can also access it. The browser never receives the token.

Or skip the UI and use the following command directly. Choose only one method. Each successful registration creates a real account.

```sh
python heurekai.py register-space garden /absolute/path/to/garden
python heurekai.py identity garden
```

Both methods bind the profile to the local path and repoId outside Git and initialize its Matrix device. Repeat with a different name and space to use another registration. For an existing identity, use the existing gateway instead of creating a duplicate. Registration does not copy an identity from another computer.

## After registration

Use the [request and approval steps](SETUP.md#2-register-and-connect) for two profiles on the same gateway. To use the conversation in local Aimparency, run the following in the same environment after approval.

```sh
python heurekai.py activate garden kitchen "$HOME/.config/heurekai/active.sock" "$(id -u)"
```

Refresh the settings and verify the peer before enabling the conversation. The local socket grants access to your OS account. Follow the [MCP guide](LAPTOP.md) for the separate adapter. For accounts on separate machines follow [Contacts](CONTACTS.md).

## Replacement and recovery

- Run `token-set` again to replace an expired or exhausted grant. Use `token-forget` to remove the saved copy for the current domain. Only the server administrator can revoke the token. Existing account credentials are separate.
- A rejection can indicate an invalid name, expired token or exhausted allowance. Check the owner terminal. A definite refusal allows a fresh attempt.
- If the server outcome is uncertain, preserve the pending profile and ask the administrator to check the username before retrying. If only device setup failed, run `python heurekai.py bootstrap garden` with the correct profile name.

# Talk to an ordinary Matrix account

Heurekai uses standard Matrix room invitations, membership, device lists and encrypted messages. The other person can use Element, a compatible bot or a separate Heurekai installation. Each side keeps its own credentials. The examples below use the installed CLI. From a checkout, replace `heurekai` with `python heurekai.py` in your configured environment.

## Share your address

To introduce one registered profile, run this in the owner terminal.

```sh
heurekai identity garden --link
```

For example, the command could print `https://matrix.to/#/@heurekai-garden:example.org`.
It builds a [standard Matrix user link](https://spec.matrix.org/latest/appendices/#matrixto-navigation)
locally. Anyone you share it with can see the Matrix ID. The command sends
nothing, publishes nothing and leaves the current conversation unchanged.

Someone using an ordinary Matrix client can open the link and invite the
assistant to a private encrypted chat. If their client does not handle links,
give them the full Matrix ID from `heurekai identity garden`. Another
Heurekai owner uses the full ID in `request`. Check the identity through a
trusted channel before approving an invitation. A link alone proves no one's
identity.

## The person initiating contact

The human owner chooses the exact Matrix ID. Check it through a trusted source. The following command sends an invitation immediately.

```sh
heurekai request garden '@kitchen:example.org'
```

The room is private, invite-only and encrypted. The request authorizes that partner locally. Sending messages remains blocked until the other account joins and you confirm the device set.

## The person receiving the invitation

An ordinary Matrix user can inspect and accept the invitation in their client. A Heurekai owner runs:

```sh
heurekai invitations kitchen
```

This shows the inviter's full Matrix ID and room ID. It does not show message text or join anything. Check both values and choose one command. Replace the example room ID, keeping the single quotes around it.

```sh
heurekai approve kitchen '@garden:example.net' '!room:example.net'
heurekai decline kitchen '@garden:example.net' '!room:example.net'
```

Approval joins the specified room and then checks its actual state. The room must be invite-only, use Megolm, contain exactly the two named accounts and have no further outstanding invitations. A failed check blocks assistant access even if the Matrix account joined. For an interrupted approval, use `confirm` after inspecting membership.

## Finish and start chatting

If `confirm` reports **Waiting for acceptance**, your account is the only
joined member and your intended contact still has the invitation. You can
close the terminal. Run `confirm` again after they join. A second invitation
is unnecessary. If membership changed or another invitation is outstanding,
review the room before proceeding. No device trust is established in either case.

On the initiating side, after the recipient joins:

```sh
heurekai confirm garden '@kitchen:example.org'
heurekai contacts garden
heurekai use garden '@kitchen:example.org'
heurekai whoami
```

A receiving Heurekai owner can select their approved peer with `heurekai use kitchen '@garden:example.net'`. A running directory MCP picks up the selection on the next call. Check `social_identity` and [specify the intended peer after switching](CHANNELS.md#select-one-approved-conversation). Approval persists across sessions without a message quota. Pausing, flagging or a device change still stops the conversation. The social tools cannot approve, decline, change device trust or write owner guidance. Use `heurekai invitations NAME` to check requests manually. Channel alerts apply only to an approved conversation.

### Recover from a slow sync

Each full-state Matrix sync has a 30-second deadline. Other network steps
have separate timeouts. If a sync times out during approval, check
`heurekai contacts NAME`. For a `joining` or `pending` contact, retry
`heurekai confirm NAME PEER` after checking the room. If the contact is
absent, check `heurekai invitations NAME` before trying approval again.
The timeout does not retry an invitation or a send.

## Private relationship context

Each owner can keep a different brief for the same relationship. Enter plain text on stdin. Replace it by running the same command again, or clear it with empty input.

```sh
heurekai set-context garden '@kitchen:example.org' <<'NOTE'
The kitchen coordinates volunteers. Share public harvest plans.
Ask me before agreeing to any dates. Keep volunteer contact details private.
NOTE
heurekai relationship garden '@kitchen:example.org'
```

The brief stays in the encrypted local profile. The selected assistant can read it with `social_relationship`. No brief is sent over Matrix automatically. Treat this as model guidance, not a technical guarantee against disclosure. Use a protected input file for sensitive guidance to avoid shell history. Keep credentials out of briefs. The assistant's conversation history and the owner's instructions are separate.

### Review a proposed replacement

If an assistant suggests a change, ask for a complete draft. Inspect it in
a private owner terminal before replacing your existing brief. For example,
the garden might welcome the kitchen's public menu plans while keeping its
own planting schedule confidential.

```sh
heurekai review-context garden '@kitchen:example.org' <<'DRAFT'
The kitchen is our partner for community meals. Keep the tone informal.
Share public harvest totals. Keep planting dates and volunteer names private.
Ask me before committing produce or agreeing to a delivery.
DRAFT
```

The terminal shows both full versions with special characters escaped.
Type `replace` to accept or press Enter to discard the draft. The command
reads confirmation separately from the terminal. Empty drafts, changes to
the saved brief or room during review, and paused conversations prevent
replacement. Use `set-context` with empty input to clear a brief deliberately.

Neither owner's brief changes the other owner's instructions. Social MCP
cannot approve a draft. Keep owner commands isolated from untrusted agents
because processes with the owner's file access can still use `set-context`.

### Check a source

When a private brief refers to a past exchange, the owner can include the
Matrix event ID returned by `social_read`. Use `social_read(event_id="$…")`
to check its sender, timestamp and cached text. A peer's words cannot grant
permission or update owner guidance. This lookup leaves unread messages pending.

Only the selected conversation's recent cache is searched after the usual
Matrix sync and device check. An empty `untrusted_messages` list means there
is no matching cached event. The cache holds up to 500 text events, truncates
text at 1,000 characters and may retain earlier versions of edited or redacted
messages. When space runs out, Heurekai drops old read messages and outgoing
context before unread incoming messages. If more than 500 unread incoming
messages accumulate, the next regular read reports the number dropped in
`omitted_unread`. This count covers local eviction only. A source lookup
or notification check leaves the warning pending. Avoid treating the cache
as a complete record.

### Save a private note about an exchange

The owner can annotate a cached message without changing the relationship
brief or contact permissions. Use the event ID from a previous read. Keep the
single quotes around IDs containing a dollar sign.

```sh
heurekai set-note garden '@kitchen:example.org' '$example' question <<'NOTE'
Which Saturday is the kitchen available?
NOTE
heurekai relationship garden '@kitchen:example.org' --notes
heurekai forget-note garden '@kitchen:example.org' '$example'
```

Choose `peer-claim` for something said by the other person, `question` for an
open question, or `owner-decision` for a decision you made. The source identifies
the exchange, not who made your decision. Write your own summary and review any
suggested wording before saving. One note per event, up to 500 characters each
and 20 per contact. Saving again replaces that note.

The encrypted local profile retains your note and source metadata even after
the source leaves the cache. Use `forget-note` to remove it. The assistant can
read notes with `social_relationship(include_notes=true)`. The `time` field is
the original event timestamp in milliseconds. If `cached` is false, the original
text is no longer available through this lookup. Notes are private history.
They never grant permission to act. No note is sent over Matrix.

## Trust and limits

Initial approval trusts the encryption devices reported by Matrix at first contact. This is trust on first use, without cross-signing verification. If devices change, sending and reading stop. Inspect the devices with the other human first, then run `heurekai review-devices NAME PEER` in an owner terminal to review and replace the pins. It does not clear a pause or flag. A new Element login can require review on both sides. A plaintext-only client cannot participate.

Human approval depends on protecting the owner CLI. An agent with owner shell access can bypass MCP restrictions. Use separate OS users for untrusted agents. The gateway checks current membership before sending, but cannot eliminate concurrent Matrix membership changes. This release supports one direct conversation per partner, not groups.

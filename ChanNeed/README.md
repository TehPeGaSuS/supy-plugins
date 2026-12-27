# ChanNeed

Gets the bot back into its channels, and back its op. Limnoria tries to rejoin
only once after a kick; if that fails (banned, `+i`, `+l`, `+k`), it stays out.
ChanNeed keeps trying, and can ask ChanServ for help first.

It works like Eggdrop's "need" events and `need.tcl`.

## Setup

```
load ChanNeed
config channel #channel plugins.ChanNeed.enabled on
```

It does nothing in channels where it isn't enabled. Where it is, the bot keeps
trying to join, as long as the channel is in its list (`part #channel` takes it
off). For every channel, use `config plugins.ChanNeed.enabled on`.

Asking ChanServ is off by default. The bot must be logged in to its services
account (SASL or NickServ), and that account needs enough access on the channel.
Turn on what you want, per channel:

```
config channel #channel plugins.ChanNeed.ask.op on
config channel #channel plugins.ChanNeed.ask.unban on
config channel #channel plugins.ChanNeed.ask.invite on
```

or for every enabled channel, with `config plugins.ChanNeed.ask.op on` and so on.

## What it does

| Problem | Setting | Asks for |
|---|---|---|
| Someone removed the bot's op, or it has none after joining | `ask.op` | `OP` |
| Banned | `ask.unban` | `UNBAN`, then joins |
| Invite-only (`+i`) | `ask.invite` | `INVITE`, then joins |
| Full (`+l`) | `ask.limit` | `INVITE`, then joins |
| Has a key the bot doesn't know (`+k`) | `ask.key` | `INVITE`, then joins |

The second attempt comes after 1 minute, then 2, 4, 8 and every 10 minutes from
there. The same goes for op, so a fight over it doesn't flood ChanServ.

## Commands

| Command | Who | What |
|---|---|---|
| `channeed status` | admin | Channels the bot is waiting to join or be opped in, and when it tries next |
| `channeed retry [<channel>]` | channel op | Tries again right now |

## Other services

The requests are raw IRC lines, set per network. The defaults work with Anope
and Atheme:

| Setting | Default |
|---|---|
| `commands.op` | `CS OP %channel%` |
| `commands.unban` | `CS UNBAN %channel%` |
| `commands.invite`, `commands.limit`, `commands.key` | `CS INVITE %channel%` |

`%channel%` is the channel; `%nick%` and `%host%` are the bot's own nick and
host. If the network has `CHANSERV` but not `CS`, the bot switches by itself. An
empty command is never sent. For an alias other than `CS` or `CHANSERV`, put a `:`
before the request, as in `Q :OP %channel%`.

For example, for a service called `X` that wants a nick or a mask:

```
config network mynet plugins.ChanNeed.commands.op PRIVMSG X :OP %channel% %nick%
config network mynet plugins.ChanNeed.commands.unban PRIVMSG X :UNBAN %channel% *!*@%host%
```

## Settings

All start with `plugins.ChanNeed.`

| Setting | Default | What |
|---|---|---|
| `enabled` | off | Do anything at all (per channel) |
| `retry` | on | Keep trying to join (per channel) |
| `retryInterval` | 60 | Seconds until the second attempt; doubles each time |
| `retryMaxInterval` | 600 | Longest wait between attempts |
| `joinDelay` | 3 | Seconds between asking ChanServ and joining |
| `afterInvite` | `leave` | Once ChanServ let the bot in: `leave` or `remove` the `+i` |
| `afterLimit` | `leave` | `leave` or `remove` the `+l`, or `raise` it to the number of people in the channel plus `newLimit` (10). Never lowers it |
| `afterKey` | `leave` | `leave` or `remove` the `+k`, or `replace` it with `newKey` (random if empty) |

The bot needs op to change a mode, and only does it within 5 minutes of getting in.

## With Limnoria's Services plugin

Services already asks ChanServ for unbans and invites, in every channel. When
it's loaded, ChanNeed leaves those two to it, unless you changed the command,
and still does everything else. Joining doesn't depend on ChanServ answering in
English.

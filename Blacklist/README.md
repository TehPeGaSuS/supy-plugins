A nifty channel kick and ban plugin.

Written especially for me, by a username named Kaya on IRC. Extended with a
network-wide blacklist, stable ban IDs, exemption lists, restart-safe timers,
Eggdrop-style ban enforcement, and a few management commands.

### Extended bans (extbans)

Modern ircds (UnrealIRCd, InspIRCd, Solanum/Libera, etc.) support "extended
bans" -- `~account:name`, `$a:name`, `z:fingerprint` and dozens more,
matching on account name, certificate fingerprint, GeoIP country, ASN, other
channels, and more, depending on the ircd/module. Syntax is **not**
standardized across ircds (different prefix characters, different letter
codes for the same concept, InspIRCd doesn't even use a prefix character at
all), and several selectors depend on server-side state (GeoIP, oper class,
live channel membership) this plugin has no way to evaluate locally.

This plugin makes **zero** attempt to parse or interpret extban syntax. By
default, anything that doesn't look like a plain hostmask is left completely
alone (see `trackExtbans` below to store them):
- `add`/`timer`/`net add`/`net timer`: a mask that starts with `~` or `$`,
  has a `:` anywhere before its first `@`, or a `#` after it, is rejected with
  an explicit error -- set it directly via `/mode` instead.
- Manually-set `+b`/`-b` (the `addManualBans` auto-sync): a mask with no `@`,
  a `:` before its first `@`, or a `#` after it, is silently ignored -- no DB
  entry, no expiry
  timer, no bot-issued unban, ever.

A `:` *after* the `@` (e.g. an IPv6 host like `*!*@2001:db8::1`) is fine and
never flagged -- only a `:` before the `@` triggers this.

A `#` after the `@` catches the ban forms that look like a plain mask with a
channel glued on: InspIRCd's banredirect (`nick!user@host#channel`) and
Solanum's forward ban (`nick!user@host$#channel`). No real host contains `#`.

With `trackExtbans` on (and `addManualBans`), extbans set on the channel are
stored exactly as they are, including those already there when the bot joins or
is opped. They never expire and never kick anyone; the ircd decides who they
match. If one is missing when the bot is opped, it is set again, and when an op
removes it (`-b`) it is forgotten. `list` leaves them out; `search extban` shows
them, with the ID to use with `delete`.

Between them these two rules cover every extban form in UnrealIRCd 6,
InspIRCd 4, Solanum and Ergo (`m:`), named or lettered, inverted (`!account:`)
or stacked (`~time:60:~join:~country:BD`), plus whatever third-party modules
add, as long as they follow the `name:` / `X:` convention.

### Mask arguments

`add`/`timer`/`net add`/`net timer` take `<nick|mask>`. For example:

| You type | What gets banned |
|---|---|
| `bob`, if the bot can see that nick | `*!*@bobs.host`, their real host |
| `bob`, if it can't | `bob!*@*` |
| `bob*` | `bob*!*@*` |
| `carol?` | `carol?!*@*` |
| `*!*@bad.host.com` | `*!*@bad.host.com`, as typed |
| `*!baduser@*.isp.net` | `*!baduser@*.isp.net`, as typed |
| `user@host`, `bob!user`, `1.2.3.4` | nothing: refused, with an example of a full mask |

- The mask for a nick the bot can see follows the banmask template
  (`maskNumber`/`netMaskNumber`, default 2 = `*!*@host`).
- Only nicks are completed, with or without `*` and `?`. Anything with a `!` or
  an `@` must be a full `nick!user@host`; the bot doesn't guess the rest.
- Masks must be plain ASCII. Networks case-map nicks in US-ASCII only, so a
  ban containing non-ASCII characters can't match reliably and is rejected.

## Channel blacklist

| Command | Does |
|---|---|
| `blacklist add [<channel>] [--force] <nick\|mask> [<reason>]` | Ban and kick. The entry is permanent; its `+b` is lifted after `banlistExpiry` minutes and set again when a match joins |
| `blacklist timer [<channel>] [--force] <nick\|mask> [<minutes>] [<reason>]` | Temporary ban: `+b` and entry both go when it ends (`banTimerExpiry` minutes if none given) |
| `blacklist delete [<channel>] <mask\|ID>` | Remove a ban |
| `blacklist list [<channel>]` | List the bans, with their numbers |
| `blacklist search [<channel>] <text>` | List the bans with `<text>` in the mask, the reason or who set them |
| `blacklist reason [<channel>] <mask\|ID> <reason>` | Change the reason |
| `blacklist extend [<channel>] <mask\|ID> <minutes>` | Make a ban end `<minutes>` from now, `+b` and entry both |
| `blacklist stats [<channel>]` | How many bans there are, how many never caught anyone, and how full the channel's ban list is |
| `blacklist stale [<channel>] [<days>]` | Bans that caught nobody in `<days>` days (default 30), oldest first: the candidates to delete |
| `blacklist clear <channel> confirm` | Delete every entry and lift its ban. The word `confirm` is required |
| `blacklist kick [<channel>] <nick> [<reason>]` | Kick only |
| `blacklist bantype` | Show the banmask types for `maskNumber` |

`<channel>` can be left out when the command is sent in the channel.

`add` and `timer` refuse a new mask (unless you pass `--force`) when:
- it matches more people in the channel than `maxBanMatches` (default 5), so
  a typo like `*!*@*.com` can't empty the channel;
- an existing entry already covers it (`*!*@foo.isp.net` when
  `*!*@*.isp.net` is stored), since it would only waste a ban list slot. A
  timed entry only counts as covering one that expires no later.

Adding a wider mask that makes existing entries redundant is fine; the reply
names them (`It also covers [3] *!*@a.isp.net, [5] *!*@b.isp.net; delete them
to free ban list slots.`).

`list` shows each entry's number, which `delete`, `reason` and `extend` take in
place of the mask (`delete 3`). An entry keeps its number for as long as it
exists; once it is deleted or expires, the next new ban takes the lowest free
number, so check `list` before deleting by number.

Each entry counts the people it has caught (kicked on `add`/`timer`, on join,
on a nick or host change, or on a resync) and when it last did, like
Eggdrop's "last used" on bans. `list` shows it (`3 hits, last 2d ago`). For
`stale`, an entry that never caught anyone counts from when it was added.

Manual bans set directly on IRC (not via the bot) are picked up automatically
if `addManualBans` is on: they become entries tagged "manual". What happens to
them next is up to `manualBans`:

| `manualBans` | After `banlistExpiry` minutes | An op's `-b` |
|---|---|---|
| `forget` (default) | `+b` lifted, entry dropped (Eggdrop's dynamicbans on a user's ban) | drops the entry |
| `remember` | `+b` lifted, entry kept and re-applied on a matching join, like `add` | only lifts it; use `delete` |
| `keep` | never lifted | drops the entry |

An entry added with `add` or `timer` is kept (marked lifted) when an op removes
its `+b`, and comes back when a matching mask joins; a `timer` one still expires
on time. Turn on `deleteOnManualUnban` to have any `-b` delete the entry for
good instead, however it was added (network entries aren't affected).

Lists (`list`, `search`, `stale`, the exempt lists and their `net` versions) show
people's hosts, so they go by notice to whoever asked. Turn off `listsByNotice`
to have them where the command was used.

Anyone with ops on IRC can do this; only users with `#channel,op` on the bot
can use the commands.

### Per-channel exemptions

| Command | Does |
|---|---|
| `blacklist exempt add [<channel>] [<name>] <hostmask>` | Protect a hostmask, optionally filed under a name |
| `blacklist exempt remove [<channel>] <name> [<hostmask>]` | Remove one of that name's masks, or all of them |
| `blacklist exempt remove [<channel>] <hostmask>` | Remove a single mask |
| `blacklist exempt list [<channel>] [<name>]` | List the protected masks, or just one name's |

Masks are appended one at a time, never replaced. An optional name (usually
the person's nick) groups several masks under one person, so
`exempt add Mimi *!*@a.host` followed by `exempt add Mimi *!*@b.host` leaves
both. `list` shows `Mimi: *!*@a.host, *!*@b.host | Bob: bob!*@*`, or just one
name. Names are case-insensitive and ASCII, and masks must be plain ASCII too. Lists made
before names existed keep working, with their masks shown unnamed.

Like the ban list, a list longer than `maxInlineEntries` masks is uploaded to
the configured paste service (`pastebinUrl`/`pastebinField`) and answered with
the link; a single name's masks usually fit inline. With `maxInlineEntries` at 0,
every list is uploaded, however short.

Hostmasks on this list can never be added to the channel's blacklist, whether
via `add`/`timer` or auto-detected manual bans. Checked against the *real*
hostmask being banned, not the ban mask pattern, so `exempt add nick!*@*`
protects that user regardless of which `maskNumber` template generated the
ban. The list is the bot's own: it doesn't set `+e` on the channel, so it
stops the *bot* from banning or kicking these users, not the ircd from
enforcing a ban someone else set.

## Network-wide blacklist

A second blacklist, independent of any one channel, enforced in every channel
that has `enforceGlobal` on. Requires the `admin` capability (not just
channel op), since it affects every channel the bot is in.

| Command | Does |
|---|---|
| `blacklist net add [--force] <nick\|mask> [<reason>]` | Permanent ban in every channel with `enforceGlobal` on |
| `blacklist net timer [--force] <nick\|mask> [<minutes>] [<reason>]` | The same, but temporary (`netTimerExpiry` minutes if none given) |
| `blacklist net delete <mask\|ID>` | Remove a network ban |
| `blacklist net list` | List the network bans, with their numbers |
| `blacklist net search <text>` | Search them |
| `blacklist net stale [<days>]` | Network bans that caught nobody in `<days>` days (default 30) |
| `blacklist net clear confirm` | Delete every network ban |
| `blacklist net exemptadd [<name>] <hostmask>` | Protect a hostmask in every channel |
| `blacklist net exemptremove <name> [<hostmask>]` or `<hostmask>` | Remove that protection |
| `blacklist net exemptlist [<name>]` | List who is protected |

`net add` is permanent and bans/kicks the target immediately in every
enforcing channel; `net timer` is the temporary version. Joins are checked
against the network blacklist before the channel's own list. `net add` and
`net timer` take `--force` and refuse too-broad or already-covered masks the
same way `add` does, checking `maxBanMatches` in each enforcing channel.

The reply says where the ban actually landed, for example `Added to the
network blacklist. Banned in #a, #d. I'm not op in #c, #e, so it won't be
applied there.` Where the bot has no op the ban is queued but the server will
refuse it, so those channels get their own sentence; if that is every channel
the ban applies to, it says `I'm not op in any channel, so it won't be applied
anywhere.` Channels with `enforceGlobal` off aren't mentioned, unless that
leaves the ban enforced nowhere: then it says `Not enforced anywhere yet` and
how many channels have it off.

## Enforcement (Eggdrop-style)

- **A ban kicks everyone it matches.** `add`, `timer`, `net add` and `net
  timer` kick every member whose hostmask matches the mask (Eggdrop's
  `enforce-bans`), not just the nick you named. The bot itself and exempt
  hostmasks are never kicked.
- **Exempts override bans on join.** A joiner on the channel's exempt list
  (or the network exempt list) is not banned or kicked even if a stored mask
  matches. Network bans honour only the network exempt list.
- **The bot never bans itself.** `add`, `timer`, `net add` and `net timer`
  refuse any mask that matches the bot ("I'm not going to ban myself."). A
  manual `+b` on the channel that matches the bot is removed again at once
  (Eggdrop's `got_ban`) and never recorded; this needs ops. With
  `kickOnSelfBan` on, the person is also dealt with: an IRC op with no account
  on the bot is kicked with `kickOnSelfBanReason`, while a user who has
  `#channel,op` (or `admin`) on the bot is not kicked and just gets that
  message in the channel (or in the command's reply). Server-set modes are
  only undone. "Has the capability" means an explicit capability for a
  hostmask the bot recognises, not Limnoria's default-allow rule.
- **Nick changes are re-checked.** A member who changes into a nick that
  matches a stored mask is banned and kicked, the same as on join. That is
  what makes nick bans like `blacklist add *cunt*` (stored as `*cunt*!*@*`)
  useful. Exempts are honoured here too.
- **Lost bans are re-applied when the bot is opped.** When the bot gains ops
  (or finishes joining already opped), any stored ban that is missing from the
  channel's ban list is set again and its matching members are kicked, like
  Eggdrop's `recheck_bans`. This covers a channel that emptied and was
  recreated, or a ban added while the bot wasn't opped. The network blacklist
  is synced the same way in channels with `enforceGlobal` on.
- **Lifted bans stay lifted until the next join.** An entry whose `+b` was
  lifted by `banlistExpiry`, or removed by an op with `-b`, is marked lifted
  and is *not* re-applied by that resync; it comes back when a matching mask
  joins, as before.

## ircd limits

- **Mode stacking follows ISUPPORT `MODES`.** Re-applied bans (resync) and
  lifted ones (`clear`, `net clear`) go out as many per `MODE` line as the
  server allows: 12 on UnrealIRCd, 20 on InspIRCd, 4 on Solanum, 3 if the
  server doesn't say. Lines are also kept well under 512 bytes.
- **Ban list size follows ISUPPORT `MAXLIST`** (or ircu's older `MAXBANS`).
  When the list is full, `rotateBans` (default on) lifts the least recently
  active ban this plugin set to make room, and the reply says which. A
  permanent entry stays in the blacklist and comes back on a matching join; a
  timed one (`timer`, or a manual ban with an expiry) is released early, entry
  and all, as if for good behaviour. A network entry is only lifted in that
  channel. Bans set outside the plugin are never touched. If nothing can be lifted, the `+b` is
  skipped: the entry is stored, matching users are still kicked, and the reply
  says the list is full. A resync that can't fit everything re-applies the
  most recently active entries first.
- Only `+b` is counted. Some ircds share one pool between lists (Solanum's
  `MAXLIST=bqeI:100`), and Limnoria doesn't track `+e`/`+I`/`+q`, so the
  server can still refuse a ban. That `478` (ban list full) reply marks the
  entry lifted, the same as above.
- **Host changes are re-checked.** With IRCv3 `CHGHOST`, a member who gets
  (or loses) a vhost or cloak and now matches a stored mask is banned and
  kicked, like a nick change. Without the cap the server shows a quit and
  rejoin instead, which the join check already covers.

## Restart-safe timers

Every timed ban (`timer`, `add`'s IRC-only lift, manual-ban auto-expiry, `net
timer`) is recorded in the database with its firing time, and re-armed when
the plugin loads. A bot restart no longer leaves a temporary ban stuck
forever — anything that should already have expired by the time the bot comes
back up is lifted immediately on load, everything else is rescheduled for its
original expiry time.

## Languages

Replies, lists, command help and the default kick reasons can be in Portuguese, per channel:

```
config channel #channel plugins.Blacklist.language pt
```

A reply is in the language of the channel the command was sent in or, in
private, of the channel it names; a kick is in the language of its own channel.
Set `config plugins.Blacklist.language pt` for the default everywhere. Your own
reasons and settings are used as you wrote them. Command names stay in English,
and so do the descriptions of the settings and Limnoria's own messages, such as
permission errors.

To add a language, add its tables to `messages.py`. Tests check that nothing was
forgotten.

## Configuration

```
###
# Sets whether to enable the blacklist database in a channel.
#
# Default value: False
###
supybot.plugins.Blacklist.enabled: True
```
Needs to be `True` for the channel blacklist (`add`/`timer`/`doJoin`
enforcement) to do anything in that channel.

```
###
# Sets whether to watch for channel bans directly added by users (not
# using the bot) to the database.
#
# Default value: True
###
supybot.plugins.Blacklist.addManualBans: True
```

```
###
# Sets what happens to a ban an op sets directly on IRC (needs
# addManualBans). 'forget': after banlistExpiry minutes the +b is lifted and
# the entry dropped. 'remember': the +b is lifted after banlistExpiry but the
# entry is kept and re-applied on the next matching join, like `add`. 'keep':
# the +b is never lifted.
#
# Default value: forget
###
supybot.plugins.Blacklist.manualBans: forget
```

```
###
# Sets whether an op's -b on IRC deletes the matching entry for good, even one
# made with `add` or `timer`. When off, those are kept and re-applied on the
# next matching join (a timed one until it expires).
#
# Default value: False
###
supybot.plugins.Blacklist.deleteOnManualUnban: False
```

```
###
# Sets whether extended bans (~account:foo, $a:foo...) set on the channel are
# stored too (needs addManualBans).
#
# Default value: False
###
supybot.plugins.Blacklist.trackExtbans: False
```

```
###
# Sets whether lists of bans and exemptions, which show people's hosts, are
# sent by notice to whoever asked. When off they go where the command was used.
#
# Default value: True
###
supybot.plugins.Blacklist.listsByNotice: True
```

```
###
# Sets whether to react to someone trying to ban the bot itself. The ban is
# always refused (commands) or removed again at once (a manual +b); this only
# controls the reaction: an IRC op with no account with the bot is kicked,
# while a user with #channel,op (or admin) on the bot just gets the reason
# said in the channel.
#
# Default value: True
###
supybot.plugins.Blacklist.kickOnSelfBan: True
```

```
###
# Sets the kick reason used when someone tries to ban the bot (see
# kickOnSelfBan). Users with #channel,op or admin on the bot are not kicked;
# the bot says this in the channel instead, prefixed with their nick.
#
# Default value: Nice try. The ban hammer doesn't swing at the one holding it.
###
supybot.plugins.Blacklist.kickOnSelfBanReason: Nice try. The ban hammer doesn't swing at the one holding it.
```

```
###
# Sets how many people in the channel a new ban may match before add/timer
# (and net add/net timer, per enforcing channel) refuse it as too broad,
# e.g. a typo like *!*@*.com. Pass --force to go ahead anyway. 0 disables the
# check.
#
# Default value: 5
###
supybot.plugins.Blacklist.maxBanMatches: 5
```

```
###
# Sets whether a full channel ban list (ISUPPORT MAXLIST/MAXBANS) makes room
# for a new blacklist ban by lifting the least recently active ban this
# plugin set. A permanent entry stays in the blacklist and is re-applied on
# the next matching join; a timed one is released early, entry and all. Bans
# set outside the plugin are never touched.
# When off, or when there is nothing to lift, matching users are kicked
# without a +b.
#
# Default value: True
###
supybot.plugins.Blacklist.rotateBans: True
```

```
###
# Sets whether this channel enforces the network-wide (net) blacklist.
#
# Default value: False
###
supybot.plugins.Blacklist.enforceGlobal: False
```
Off by default: the network list does nothing in a channel until you turn this
on for it (`config channel #chan plugins.Blacklist.enforceGlobal True`). When
on, that channel checks the network list and then its own list on every join
and nick change, `net add`/`net timer` ban and kick there, and the resync after
the bot is opped re-applies network bans there.

```
###
# Sets the number of minutes before a ban is removed from the channel's
# banlist. Applies to entries made with `add` (the entry is kept and
# re-applied on a matching join) and to bans set by ops directly on IRC, as
# manualBans says.
#
# Default value: 180
###
supybot.plugins.Blacklist.banlistExpiry: 180
```

```
###
# Sets the number of minutes before a timed ban expires if none is given.
#
# Default value: 30
###
supybot.plugins.Blacklist.banTimerExpiry: 30
```

```
###
# Sets the number of minutes before a "net timer" ban expires if none is
# given.
#
# Default value: 30
###
supybot.plugins.Blacklist.netTimerExpiry: 30
```

See `Banmask types` below.
```
###
# Sets the default banmask number if none is given.
#
# Default value: 2
###
supybot.plugins.Blacklist.maskNumber: 2
```

```
###
# Sets the default banmask number used for network-wide (net) blacklist
# entries.
#
# Default value: 2
###
supybot.plugins.Blacklist.netMaskNumber: 2
```

Banmask types (0-9 match Eggdrop's own banmask types; 10 is an extra this
plugin adds):
```
0: '*!ident@host',
1: '*!*ident@host',
2: '*!*@host',
3: '*!*ident@*.host',
4: '*!*@*.host',
5: 'nick!ident@host',
6: 'nick!*ident@host',
7: 'nick!*@host',
8: 'nick!*ident@*.host',
9: 'nick!*@*.host',
10: '*!ident@*'
```

```
###
# Sets the default blacklist message if none is given.
#
# Default value: User has been banned from the channel.
###
supybot.plugins.Blacklist.banReason: User has been banned from the channel.
```

Pastebin configuration (used by `list`/`net list` and `exempt list`/`net
exemptlist` when the list is too long to fit inline):
```
###
# Maximum number of ban entries (or exempt masks) to display inline before
# using pastebin.
#
# Default value: 5
###
supybot.plugins.Blacklist.maxInlineEntries: 5
```

```
###
# URL of the paste service that long lists are uploaded to.
# It must accept a multipart/form-data POST and answer with a plain URL.
#
# Default value: https://dpaste.com/api/v2/
###
supybot.plugins.Blacklist.pastebinUrl: https://dpaste.com/api/v2/
```

```
###
# The form field name expected by the paste service: 'content' for dpaste.com,
# 'file' for single_php_filehost and 0x0-style services. If the name has "file"
# in it the list is sent as a file, otherwise as text.
#
# Default value: content
###
supybot.plugins.Blacklist.pastebinField: content
```

```
###
# Extra form fields for the paste service, as name=value separated by spaces.
# The default makes dpaste.com delete the list after a day.
#
# Default value: expiry_days=1
###
supybot.plugins.Blacklist.pastebinExtra: expiry_days=1
```

Note: the old "phost" masks (types 3, 4, 8, 9) used to get a stray `p` glued
onto the real host. Root cause: those templates literally contained the text
`*.phost`, and `_createMask`'s placeholder substitution did a plain
`.replace("host", host)` — which also matches the `host` inside `phost`,
turning `*.phost` into `*.p<realhost>`. Fixed by making the templates read
`*.host` like the rest; covered by a regression test
(`testBanmasksMatchEggdrop` in `test.py`).

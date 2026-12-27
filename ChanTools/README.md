Channel bans that expire, survive restarts and respect the ircd's limits, per
channel or network-wide, plus flood protection and bad words. The successor of
the Blacklist plugin; DNSBL checks are planned on top of it.

## Coming from Blacklist

1. `unload Blacklist`
2. `load ChanTools`

The first load copies Blacklist's bans, exemptions and settings (per-channel
ones included). Blacklist's own database is left where it is, but later changes
in one plugin are not seen by the other. ChanTools refuses to load while
Blacklist is loaded, as both would set and lift the same bans. Don't load
Blacklist again afterwards.

The old commands keep their names, and `blacklist add ...` still works as another
way to write `chantools add ...`.

## Commands

| Command | Does |
|---|---|
| `cban [#chan] <nick\|mask> [<time>] [<reason>]` | Ban and kick. With a time it ends by itself, without one it is stored |
| `cunban [#chan] <mask\|ID>` | Remove a ban |
| `cbans [#chan] [<text>]` | List the bans, or search them |
| `cbaninfo [#chan] <mask\|ID>` | Everything about one ban, and who it matches |
| `ceditban [#chan] <mask\|ID> [<time>] [<reason>]` | Change when a ban ends, its reason, or both |
| `ckick [#chan] <nick> [<reason>]` | Kick only |
| `cexempt [#chan] <nick>` or `[<name>] <hostmask>` | Protect someone from bans |
| `cunexempt [#chan] <name>` or `<hostmask>` | Remove that protection |
| `cexempts [#chan] [<name>]` | List who is protected |
| `cflood [#chan] ...` | Flood protection, see below |
| `cbadword [#chan] add\|del\|test ...`, `cbadwords` | Bad words, see below |
| `chelp` | List the commands, with a link to the help page |

Times are written `30m`, `2h`, `7d`, `1w` or `1h30m`. A plain number belongs to
the reason, so `cban nick 3 warnings` stores a ban.

`--net` makes any of these but `ckick` work on the network-wide list (admins
only), and `cban --force` skips the too-broad and already-covered checks. Both
go before the nick or mask.

### Where lists are shown

Lists hold people's hosts, so they are sent by notice to whoever asked, never
to the channel (`listsByNotice`, on by default). Everyone needs the
`#channel,op` capability on the bot, or `admin` for `--net`; being an op on IRC
is not enough. Up to `maxInlineEntries` (5) entries are shown directly. More
than that becomes, in this order:

1. a private web page, if `publicUrl` is set. Its random link works for
   `linkExpiry` (15) minutes, or until the plugin is reloaded. Anyone who has
   the link can open it, but nothing can be changed there.
2. a paste, if `pastebinUrl` is set. Set it to `""` to never upload lists.
3. pages of 5 by notice: `cbans --page 2`. `cbans <text>` narrows a list down.

### Web pages

Set `supybot.plugins.ChanTools.publicUrl` to the outside address, such as
`https://bot.example.com/chantools`. That turns on a public help page there,
generated from the commands themselves, and the private list pages below it.
The pages are on the bot's own HTTP server (`supybot.servers.http`, port 8080
by default), always under `/chantools`. For a tunnel or proxy, forward the path
`/chantools` unchanged to that port; the other plugins' pages then stay private.

The names start with `c` because Limnoria's own Channel plugin already has
`ban`, `unban` and `kick`. The original Blacklist commands, described below,
all still work.

## Flood protection

Everything is off until you turn it on. The bot needs ops (or halfop) to act.

```
cflood                       shows this channel's settings
cflood preset normal         sets everything but kick and deop
cflood chan 8:10             8 lines in 10 seconds
cflood chan 8:10 warn,kick,ban 1h
                             first a warning, then a kick, then a 1 hour ban
cflood chan 8:10 kick        always a kick
cflood nick off
cflood off
```

| Type | Counts | relaxed | normal | strict | Default steps |
|---|---|---|---|---|---|
| `chan` | lines, `/me` and notices from one host | 12:15 | 8:10 | 5:8 | warn,kick,ban |
| `ctcp` | CTCPs from one host | 5:60 | 3:60 | 2:60 | kick,ban |
| `join` | joins from one host | 8:60 | 5:60 | 3:60 | ban |
| `nick` | nick changes from one host | 8:60 | 5:60 | 3:60 | kick,ban |
| `repeat` | similar lines | 6:60 | 4:30 | 3:60 | kick,ban |
| `massjoin` | different hosts joining | 20:10 | 10:10 | 6:10 | lock 5m |
| `kick` | kicks by one op | - | - | - | kick |
| `deop` | different people deopped by one op | - | - | - | kick |

- The names and `count:seconds` are Eggdrop's, but every host is counted on its
  own, so two people flooding in turns are both caught.
- `repeat` counts lines that are at least `repeatSimilarity` percent (85) alike,
  as spammers often change a word or a link. 100 means identical, ignoring case,
  colours and spacing. Lines from *different* people only count from 20
  characters on, so nobody is kicked for "lol".
- Whoever reaches the limit is punished, and then everyone who sends another
  line like it. On a night when everybody writes the same thing, `cflood repeat
  off`.
- `massjoin` sets `lockMode` (`+i` by default) and lifts it again. Set it to the
  network's registered-users-only mode, if it has one, and regulars can still
  get in. A netsplit healing doesn't count.
- **Steps:** the first offence gets the first step, the next one the second, and
  the last step repeats. Any of `warn`, `kick` and `ban` (last), up to 5, so
  `warn,warn,kick` works. The time is the ban's; without one it is
  `banTimerExpiry` minutes. It is ignored if there is no `ban`.
- **Memory:** an offence counts for `offenceMemory` (60) minutes, or that long
  after the end of a ban. It is kept per host and channel, floods and bad words
  together, until the plugin is reloaded.
- After a warning, someone is left alone for `warnPause` (10) seconds, so lines
  already on their way don't get them kicked.
- If the ban would hit more than `maxBanMatches` people (a web chat's shared
  host), only the offender is kicked.
- Ops, halfops, exempt users and people with `#channel,op` on the bot are left
  alone. `kick` and `deop` are about ops, so there only the last two are;
  exempt a service that sits in the channel and may kick or deop.

### Adapting it to the channel

The presets are only a starting point: set one, then change what doesn't fit.
The kick reason says which limit was reached ("Flood: 4 similar lines in 30
seconds"), and `cflood` shows what is set.

If people paste logs or configs in the channel, turn `chan` off or raise it,
and give `repeat` more room too, as log lines often look alike:

```
cflood preset normal
cflood chan off
cflood repeat 6:30 warn,kick,ban
```

Set the preset first, as it turns `chan` back on.

## Bad words

```
cbadword add darn            only that word
cbadword add *darn*          also inside longer words
cbadword add free bitcoin    a phrase
cbadword add spamword ban 1d
cbadword add rude warn,ban 1d
cbadword test <text>         what would match, without doing anything
cbadword del darn
cbadwords
```

`darn` and `*darn*` both match "what the darn?!": case, colours and punctuation
around a word don't matter. `?` is any one letter. The steps are
those of `cflood`, `warn,kick,ban` if not given. Be careful with short patterns: `*ass*` also
matches "class". `badwordsOnLeave` looks at part and quit messages too.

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
removes it (`-b`) it is forgotten. `cbans` leaves them out; `cbans extban` shows
them, with the ID to use with `cunban`.

Between them these two rules cover every extban form in UnrealIRCd 6,
InspIRCd 4, Solanum and Ergo (`m:`), named or lettered, inverted (`!account:`)
or stacked (`~time:60:~join:~country:BD`), plus whatever third-party modules
add, as long as they follow the `name:` / `X:` convention.

### Mask arguments

`cban` and `add`/`timer`/`net add`/`net timer` take `<nick|mask>`. For example:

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

These are the commands from Blacklist, which still work. For everyday use the
`c` commands above are shorter; `stats`, `stale`, `clear` and `bantype` only
exist here.

| Command | Does |
|---|---|
| `chantools add [<channel>] [--force] <nick\|mask> [<reason>]` | Ban and kick. The entry is permanent; its `+b` is lifted after `banlistExpiry` minutes and set again when a match joins |
| `chantools timer [<channel>] [--force] <nick\|mask> [<minutes>] [<reason>]` | Temporary ban: `+b` and entry both go when it ends (`banTimerExpiry` minutes if none given) |
| `chantools delete [<channel>] <mask\|ID>` | Remove a ban |
| `chantools list [<channel>]` | List the bans, with their numbers |
| `chantools search [<channel>] <text>` | List the bans with `<text>` in the mask, the reason or who set them |
| `chantools reason [<channel>] <mask\|ID> <reason>` | Change the reason |
| `chantools extend [<channel>] <mask\|ID> <minutes>` | Make a ban end `<minutes>` from now, `+b` and entry both |
| `chantools stats [<channel>]` | How many bans there are, how many never caught anyone, and how full the channel's ban list is |
| `chantools stale [<channel>] [<days>]` | Bans that caught nobody in `<days>` days (default 30), oldest first: the candidates to delete |
| `chantools clear <channel> confirm` | Delete every entry and lift its ban. The word `confirm` is required |
| `chantools kick [<channel>] <nick> [<reason>]` | Kick only |
| `chantools bantype` | Show the banmask types for `maskNumber` |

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

An entry added with `cban` (or `add`/`timer`) is kept (marked lifted) when an op
removes its `+b`, and comes back when a matching mask joins; a timed one still
expires on time. Turn on `deleteOnManualUnban` to have any `-b` delete the entry
for good instead, however it was added (network entries aren't affected).

Anyone with ops on IRC can do this; only users with `#channel,op` on the bot
can use the commands.

### Per-channel exemptions

| Command | Does |
|---|---|
| `chantools exempt add [<channel>] [<name>] <hostmask>` | Protect a hostmask, optionally filed under a name |
| `chantools exempt remove [<channel>] <name> [<hostmask>]` | Remove one of that name's masks, or all of them |
| `chantools exempt remove [<channel>] <hostmask>` | Remove a single mask |
| `chantools exempt list [<channel>] [<name>]` | List the protected masks, or just one name's |

Masks are appended one at a time, never replaced. An optional name (usually
the person's nick) groups several masks under one person, so
`exempt add Mimi *!*@a.host` followed by `exempt add Mimi *!*@b.host` leaves
both. `list` shows `Mimi: *!*@a.host, *!*@b.host | Bob: bob!*@*`, or just one
name. Names are case-insensitive and ASCII, and masks must be plain ASCII too. Lists made
before names existed keep working, with their masks shown unnamed.

Like the ban list, a list longer than `maxInlineEntries` masks is uploaded to
the configured paste service (`pastebinUrl`/`pastebinField`) and answered with
the link; a single name's masks usually fit inline.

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
| `chantools net add [--force] <nick\|mask> [<reason>]` | Permanent ban in every channel with `enforceGlobal` on |
| `chantools net timer [--force] <nick\|mask> [<minutes>] [<reason>]` | The same, but temporary (`netTimerExpiry` minutes if none given) |
| `chantools net delete <mask\|ID>` | Remove a network ban |
| `chantools net list` | List the network bans, with their numbers |
| `chantools net search <text>` | Search them |
| `chantools net stale [<days>]` | Network bans that caught nobody in `<days>` days (default 30) |
| `chantools net clear confirm` | Delete every network ban |
| `chantools net exemptadd [<name>] <hostmask>` | Protect a hostmask in every channel |
| `chantools net exemptremove <name> [<hostmask>]` or `<hostmask>` | Remove that protection |
| `chantools net exemptlist [<name>]` | List who is protected |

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
  what makes nick bans like `chantools add *cunt*` (stored as `*cunt*!*@*`)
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

## Configuration

```
###
# Sets whether to enable the blacklist database in a channel.
#
# Default value: False
###
supybot.plugins.ChanTools.enabled: True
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
supybot.plugins.ChanTools.addManualBans: True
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
supybot.plugins.ChanTools.manualBans: forget
```

```
###
# Sets whether an op's -b on IRC deletes the matching entry for good, even one
# made with `cban`. When off, those are kept and re-applied on the
# next matching join (a timed one until it expires).
#
# Default value: False
###
supybot.plugins.ChanTools.deleteOnManualUnban: False
```

```
###
# Sets whether extended bans (~account:foo, $a:foo...) set on the channel are
# stored too (needs addManualBans).
#
# Default value: False
###
supybot.plugins.ChanTools.trackExtbans: False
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
supybot.plugins.ChanTools.kickOnSelfBan: True
```

```
###
# Sets the kick reason used when someone tries to ban the bot (see
# kickOnSelfBan). Users with #channel,op or admin on the bot are not kicked;
# the bot says this in the channel instead, prefixed with their nick.
#
# Default value: Nice try. The ban hammer doesn't swing at the one holding it.
###
supybot.plugins.ChanTools.kickOnSelfBanReason: Nice try. The ban hammer doesn't swing at the one holding it.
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
supybot.plugins.ChanTools.maxBanMatches: 5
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
supybot.plugins.ChanTools.rotateBans: True
```

```
###
# Sets whether this channel enforces the network-wide (net) blacklist.
#
# Default value: False
###
supybot.plugins.ChanTools.enforceGlobal: False
```
Off by default: the network list does nothing in a channel until you turn this
on for it (`config channel #chan plugins.ChanTools.enforceGlobal True`). When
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
supybot.plugins.ChanTools.banlistExpiry: 180
```

```
###
# Sets the number of minutes before a timed ban expires if none is given.
#
# Default value: 30
###
supybot.plugins.ChanTools.banTimerExpiry: 30
```

```
###
# Sets the number of minutes before a "net timer" ban expires if none is
# given.
#
# Default value: 30
###
supybot.plugins.ChanTools.netTimerExpiry: 30
```

See `Banmask types` below.
```
###
# Sets the default banmask number if none is given.
#
# Default value: 2
###
supybot.plugins.ChanTools.maskNumber: 2
```

```
###
# Sets the default banmask number used for network-wide (net) blacklist
# entries.
#
# Default value: 2
###
supybot.plugins.ChanTools.netMaskNumber: 2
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
supybot.plugins.ChanTools.banReason: User has been banned from the channel.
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
supybot.plugins.ChanTools.maxInlineEntries: 5
```

```
###
# URL of the paste service that long lists are uploaded to when publicUrl
# is not set. Empty for none: long lists are then shown in pages.
# It must accept a multipart/form-data POST and answer with a plain URL.
#
# Default value: https://dpaste.com/api/v2/
###
supybot.plugins.ChanTools.pastebinUrl: https://dpaste.com/api/v2/
```

```
###
# The form field name expected by the paste service: 'content' for dpaste.com,
# 'file' for single_php_filehost and 0x0-style services. If the name has "file"
# in it the list is sent as a file, otherwise as text.
#
# Default value: content
###
supybot.plugins.ChanTools.pastebinField: content
```

```
###
# Extra form fields for the paste service, as name=value separated by spaces.
# The default makes dpaste.com delete the list after a day.
#
# Default value: expiry_days=1
###
supybot.plugins.ChanTools.pastebinExtra: expiry_days=1
```

Note: the old "phost" masks (types 3, 4, 8, 9) used to get a stray `p` glued
onto the real host. Root cause: those templates literally contained the text
`*.phost`, and `_createMask`'s placeholder substitution did a plain
`.replace("host", host)` — which also matches the `host` inside `phost`,
turning `*.phost` into `*.p<realhost>`. Fixed by making the templates read
`*.host` like the rest; covered by a regression test
(`testBanmasksMatchEggdrop` in `test.py`).

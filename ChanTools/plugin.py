import logging
import re
import time

from supybot.commands import *
from supybot import callbacks, ircdb, ircmsgs, ircutils

from .bans import BanEngine
from .lists import ListView
from .protect import Protection
from .web import WebPages

logger = logging.getLogger('supybot.plugins.ChanTools')


class ChanTools(BanEngine, ListView, Protection, WebPages, callbacks.Plugin):
    """Channel protection: a numbered ban list per channel, plus an optional
    network-wide one enforced across every channel."""

    threaded = True

    # Commands also answer to this name: `blacklist add` is `chantools add`.
    _OLD_NAME = 'blacklist'

    def __init__(self, irc):
        if irc.getCallback('Blacklist'):
            raise callbacks.Error(
                "ChanTools replaces the Blacklist plugin and can't run next "
                "to it. Unload Blacklist first; its bans and settings are "
                "imported when ChanTools loads.")
        super().__init__(irc)
        # Nested command groups (self.exempt / self.net) are
        # instantiated by BasePlugin.__init__ above but have no reference to
        # this instance's DB, so we hand them one explicitly.
        self.exempt.plugin = self
        self.net.plugin = self
        self._startBans(irc)
        self._startProtection(irc)
        self._startWeb(irc)

    def die(self):
        self._stopWeb()
        self._stopBans()
        super().die()

    def getCommand(self, args, stripOwnName=True):
        ret = super().getCommand(args, stripOwnName)
        if not ret and stripOwnName and len(args) > 1 \
                and args[0] == self._OLD_NAME:
            ret = super().getCommand(args[1:], False)
            if ret:
                ret = [args[0]] + ret
        return ret

    def getCommandMethod(self, command):
        if len(command) > 1 and command[0] == self._OLD_NAME:
            command = command[1:]
        return super().getCommandMethod(command)

    # -----------------------------------------------------------------
    # The c* commands: the everyday syntax. Limnoria's own Channel plugin has
    # ban, unban and kick, hence the prefix. Most of them only translate to
    # the original commands further down, which do the work and check the
    # capabilities.
    # -----------------------------------------------------------------

    _TIME = re.compile(r'(?:\d+[mhdw])+', re.I)
    _MINUTES = {'m': 1, 'h': 60, 'd': 1440, 'w': 10080}

    def _parseTime(self, token):
        """Minutes in a '30m', '2h', '7d' or '1h30m' token, or None if it
        isn't one. A bare number isn't: it is the start of a reason."""
        if not self._TIME.fullmatch(token):
            return None
        return sum(int(n) * self._MINUTES[unit.lower()]
                   for n, unit in re.findall(r'(\d+)([mhdw])', token, re.I)) or None

    def _takeOptions(self, irc, args, allowed, least=0):
        """Splits off a leading channel and --options, in any order. Returns
        ([channel] or [], the options given, the other arguments)."""
        rest, channel, opts = args[:], [], {}
        while rest:
            if rest[0].startswith('--') and rest[0][2:].lower() in allowed:
                name = rest.pop(0)[2:].lower()
                opts[name] = True
                if name == 'page':
                    if not rest or not rest[0].isdigit():
                        raise callbacks.ArgumentError
                    opts[name] = max(int(rest.pop(0)), 1)
            elif not channel and irc.isChannel(rest[0]):
                channel = [rest.pop(0)]
            else:
                break
        if len(rest) < least:
            raise callbacks.ArgumentError
        return channel, opts, rest

    def cban(self, irc, msg, args):
        """[<channel>] [--net] [--force] <nick|mask> [<time>] [<reason>]
        Bans and kicks. With a <time> (30m, 2h, 7d, 1h30m) the ban ends by
        itself; without one it is stored for good and set again when a
        matching user joins. --net bans in every channel that enforces the
        network list. --force skips the too-broad and already-covered checks.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('net', 'force'), 1)
        target, rest = rest[0], rest[1:]
        minutes = self._parseTime(rest[0]) if rest else None
        if minutes:
            rest = [str(minutes)] + rest[1:]
        group = self.net if 'net' in opts else self
        (group.timer if minutes else group.add)(
            irc, msg, ([] if 'net' in opts else channel)
            + (['--force'] if 'force' in opts else []) + [target] + rest)

    def cunban(self, irc, msg, args):
        """[<channel>] [--net] <mask|ID>
        Removes a ban, by its mask or its number in cbans.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('net',), 1)
        if 'net' in opts:
            self.net.delete(irc, msg, rest)
        else:
            self.delete(irc, msg, channel + rest)

    def _scope(self, irc, msg, channel, opts):
        """The channel a command is about, or None for --net. Stops here if
        the user may not manage it."""
        if 'net' in opts:
            channel, cap = None, 'admin'
        else:
            channel = channel[0] if channel else msg.channel
            if not channel:
                raise callbacks.ArgumentError
            cap = ircdb.makeChannelCapability(channel, 'op')
        if not ircdb.checkCapability(msg.prefix, cap):
            irc.errorNoCapability(cap, Raise=True)
        return channel

    def _findBan(self, irc, channel, target):
        """(mask, entry) for a mask or ID; call with the lock held."""
        bucket = self._get_channel_bucket(channel) if channel else self.db['net']
        mask = self._resolve(bucket, target)
        if not mask:
            irc.error(f"Ban not found for: {target}", Raise=True)
        return mask, bucket['entries'][mask]

    def cbans(self, irc, msg, args):
        """[<channel>] [--net] [--page <number>] [<text>]
        Lists the bans, or only those with <text> in their mask, reason or
        the name of who set them. The list is sent to you by notice; a long
        one comes as a link, or in pages.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('net', 'page'))
        channel = self._scope(irc, msg, channel, opts)
        self._showBans(irc, msg, channel, ' '.join(rest), opts.get('page'))

    def cbaninfo(self, irc, msg, args):
        """[<channel>] [--net] <mask|ID>
        Shows everything about one ban, and who in the channel it matches.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('net',), 1)
        channel = self._scope(irc, msg, channel, opts)
        with self._db_lock:
            mask, entry = self._findBan(irc, channel, rest[0])
            entry = dict(entry)
        self._showBan(irc, channel, mask, entry)

    def ceditban(self, irc, msg, args):
        """[<channel>] [--net] <mask|ID> [<time>] [<reason>]
        Changes when a ban ends (<time> from now: 30m, 2h, 7d), its reason,
        or both.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('net',), 2)
        channel = self._scope(irc, msg, channel, opts)
        target, rest = rest[0], rest[1:]
        minutes = self._parseTime(rest[0])
        reason = ' '.join(rest[1:] if minutes else rest)
        with self._db_lock:
            _, entry = self._findBan(irc, channel, target)
            if reason:
                entry['reason'] = reason
            if minutes:
                entry['expire_at'] = time.time() + minutes * 60
                entry['expire_mode'] = 'full'
            self._dbWrite()
        if minutes:
            scope = 'channel' if channel else 'net'
            self._unschedule(scope, channel, entry['id'])
            self._schedule_expiry(irc.network, scope, channel, entry['id'],
                                  entry['expire_at'], 'full')
        irc.replySuccess()

    def ckick(self, irc, msg, args):
        """[<channel>] <nick> [<reason>]
        Kicks <nick> without banning.
        """
        channel, _, rest = self._takeOptions(irc, args, (), 1)
        self.kick(irc, msg, channel + rest)

    def cexempt(self, irc, msg, args):
        """[<channel>] [--net] <nick> | [<name>] <hostmask>
        Protects someone from every ban here: a <nick> in the channel (its
        current host is used), or a <hostmask>, optionally filed under a
        <name>. --net does it for the network list.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('net',), 1)
        net = 'net' in opts
        if len(rest) == 1 and self._isKnownNick(irc, rest[0]):
            where = channel[0] if channel else msg.channel
            number = self.registryValue('netMaskNumber') if net or not where \
                else self.registryValue('maskNumber', where)
            mask = self._createMask(irc, rest[0], number)
            if not mask:
                irc.error("Could not create hostmask.", Raise=True)
            rest.append(mask)
        if net:
            self.net.exemptadd(irc, msg, rest)
        else:
            self.exempt.add(irc, msg, channel + rest)

    def cunexempt(self, irc, msg, args):
        """[<channel>] [--net] <name> [<hostmask>] | <hostmask>
        Removes one exempt mask, or every mask filed under <name>.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('net',), 1)
        if 'net' in opts:
            self.net.exemptremove(irc, msg, rest)
        else:
            self.exempt.remove(irc, msg, channel + rest)

    def cexempts(self, irc, msg, args):
        """[<channel>] [--net] [--page <number>] [<name>]
        Lists the exempt masks, or just those filed under <name>. Sent to you
        by notice, like cbans.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('net', 'page'))
        channel = self._scope(irc, msg, channel, opts)
        store = (self._get_channel_bucket(channel) or {}) if channel \
            else self.db['net']
        self._replyExemptList(irc, msg, store, channel, ' '.join(rest) or None,
                              opts.get('page'))

    # -----------------------------------------------------------------
    # The original (Blacklist) commands
    # -----------------------------------------------------------------

    def bantype(self, irc, msg, args):
        """Lists available mask types."""
        m = [f"({k}) {v}" for k, v in self.banmasks.items()]
        irc.reply(" | ".join(m[0:4]))
        irc.reply(" | ".join(m[4:8]))
        irc.reply(" | ".join(m[8:11]))
    bantype = wrap(bantype, ['admin'])

    def add(self, irc, msg, args, channel, optlist, target, reason):
        """[<channel>] [--force] <nick|mask> [<reason>]
        Adds a mask to the blacklist (Permanent in DB, temporary +b in IRC).
        Refuses a mask matching more people than maxBanMatches, or one an
        existing entry already covers, unless --force is given.
        """
        if not self._isKnownNick(irc, target) and self._completeMask(target) is None:
            irc.error(self._badMask(target))
            return
        mask = self._createMask(irc, target, self.registryValue('maskNumber', channel))
        if not mask:
            irc.error("Could not create hostmask.")
            return
        if self._isSelfBan(irc, mask):
            self._refuseSelfBan(irc, msg, channel)
            return
        real_hostmask = self._resolveHostmask(irc, target)
        if self._isExempt(channel, real_hostmask or mask):
            irc.error("That hostmask is exempt from the blacklist.")
            return
        reason = reason or self.registryValue('banReason', channel)
        # The entry itself is permanent; only its +b is lifted on a timer.
        err, note = self._guardNew(irc, channel, mask, None, dict(optlist).get('force'))
        if err:
            irc.error(err, **self._private(channel))
            return

        expiry = self.registryValue('banlistExpiry', channel)
        expire_at = time.time() + (expiry * 60) if expiry > 0 else None
        mode = 'irc_only' if expire_at else None

        entry_id = self._internal_add(channel, mask, msg.nick, reason, is_bot_cmd=True,
                                       expire_at=expire_at, expire_mode=mode)
        note += self._applyBan(irc, channel, mask, reason,
                               lambda hm: self._isExempt(channel, hm))

        if expire_at:
            self._schedule_expiry(irc.network, 'channel', channel, entry_id, expire_at, mode)

        irc.replySuccess()
        if note:
            self._tell(irc, channel, note.strip())
    add = wrap(add, [('checkChannelCapability', 'op'), 'channel', getopts({'force': ''}),
                     'somethingWithoutSpaces', optional('text')])

    def delete(self, irc, msg, args, channel, target):
        """[<channel>] <mask|ID>
        Removes a mask by its string or its ID number from the list.
        """
        bucket = self._get_channel_bucket(channel)
        mask = self._resolve(bucket, target)
        if not mask:
            irc.error(f"Ban not found for: {target}")
            return

        entry_id = bucket['entries'][mask]['id']
        self._internal_del(channel, mask)
        irc.queueMsg(ircmsgs.unban(channel, mask))
        self._unschedule('channel', channel, entry_id)
        irc.replySuccess()
    delete = wrap(delete, [('checkChannelCapability', 'op'), 'channel', 'somethingWithoutSpaces'])

    def timer(self, irc, msg, args, channel, optlist, target, minutes, reason):
        """[<channel>] [--force] <nick|mask> [<minutes>] [<reason>]
        Applies a temporary ban. If minutes are not provided, uses banTimerExpiry.
        --force skips the maxBanMatches and already-covered checks, as in add.
        """
        if not self._isKnownNick(irc, target) and self._completeMask(target) is None:
            irc.error(self._badMask(target))
            return
        mask = self._createMask(irc, target, self.registryValue('maskNumber', channel))
        if not mask:
            irc.error("Could not create hostmask.")
            return
        if self._isSelfBan(irc, mask):
            self._refuseSelfBan(irc, msg, channel)
            return
        real_hostmask = self._resolveHostmask(irc, target)
        if self._isExempt(channel, real_hostmask or mask):
            irc.error("That hostmask is exempt from the blacklist.")
            return

        if minutes is None:
            minutes = self.registryValue('banTimerExpiry', channel)
            if minutes <= 0:
                irc.error("Please specify minutes or set a default banTimerExpiry > 0.")
                return

        db_reason = reason or ""
        kick_reason = reason or "Temporary ban"
        expire_at = time.time() + (minutes * 60)
        err, note = self._guardNew(irc, channel, mask, expire_at, dict(optlist).get('force'))
        if err:
            irc.error(err, **self._private(channel))
            return

        entry_id = self._internal_add(channel, mask, msg.nick, db_reason, is_bot_cmd=True,
                                       expire_at=expire_at, expire_mode='full')
        note += self._applyBan(irc, channel, mask, kick_reason,
                               lambda hm: self._isExempt(channel, hm))

        self._schedule_expiry(irc.network, 'channel', channel, entry_id, expire_at, 'full')
        irc.replySuccess()
        if note:
            self._tell(irc, channel, note.strip())
    timer = wrap(timer, [('checkChannelCapability', 'op'), 'channel', getopts({'force': ''}),
                         'somethingWithoutSpaces', optional('positiveInt'), optional('text')])

    def reason(self, irc, msg, args, channel, target, newreason):
        """[<channel>] <mask|ID> <reason>
        Updates the stored reason for an existing blacklist entry.
        """
        bucket = self._get_channel_bucket(channel)
        mask = self._resolve(bucket, target)
        if not mask:
            irc.error(f"Ban not found for: {target}")
            return
        with self._db_lock:
            bucket['entries'][mask]['reason'] = newreason
            self._dbWrite()
        irc.replySuccess()
    reason = wrap(reason, [('checkChannelCapability', 'op'), 'channel', 'somethingWithoutSpaces', 'text'])

    def extend(self, irc, msg, args, channel, target, minutes):
        """[<channel>] <mask|ID> <minutes>
        Sets/extends the expiry of a blacklist entry to <minutes> from now.
        The mask is fully removed (IRC ban lifted + entry deleted) when it expires.
        """
        bucket = self._get_channel_bucket(channel)
        mask = self._resolve(bucket, target)
        if not mask:
            irc.error(f"Ban not found for: {target}")
            return

        with self._db_lock:
            entry = bucket['entries'][mask]
            entry_id = entry['id']
            expire_at = time.time() + (minutes * 60)
            entry['expire_at'] = expire_at
            entry['expire_mode'] = 'full'
            self._dbWrite()

        self._unschedule('channel', channel, entry_id)
        self._schedule_expiry(irc.network, 'channel', channel, entry_id, expire_at, 'full')
        self._tell(irc, channel, f"Expiry for {mask} set to {minutes} minutes from now.")
    extend = wrap(extend, [('checkChannelCapability', 'op'), 'channel', 'somethingWithoutSpaces', 'positiveInt'])

    def search(self, irc, msg, args, channel, pattern):
        """[<channel>] <pattern>
        Searches the channel's blacklist for entries whose mask, adder or
        reason contain <pattern> (case-insensitive).
        """
        self._showBans(irc, msg, channel, pattern)
    search = wrap(search, [('checkChannelCapability', 'op'), 'channel', 'text'])

    def clear(self, irc, msg, args, channel, confirm):
        """<channel> confirm
        Wipes the ENTIRE blacklist for <channel> and lifts every ban it applied.
        You must literally pass the word "confirm".
        """
        if confirm.lower() != 'confirm':
            irc.error('This removes every entry for the channel. Re-run as: clear <channel> confirm')
            return

        bucket = self._get_channel_bucket(channel)
        with self._db_lock:
            if not bucket or not bucket['entries']:
                irc.reply("List is already empty.")
                return
            masks = list(bucket['entries'].items())
            bucket['entries'] = {}
            self._dbWrite()

        for m in self._modeMsgs(irc, channel, [mask for mask, _ in masks], unban=True):
            irc.queueMsg(m)
        for mask, e in masks:
            self._unschedule('channel', channel, e['id'])
        irc.reply(f"Cleared {len(masks)} entries from {channel}.")
    clear = wrap(clear, [('checkChannelCapability', 'op'), 'channel', 'somethingWithoutSpaces'])

    def stats(self, irc, msg, args, channel):
        """[<channel>]"""
        bucket = self._get_channel_bucket(channel)
        with self._db_lock:
            entries = [e for m, e in bucket['entries'].items()
                       if not self._looksLikeExtban(m)] if bucket else []
        count = len(entries)
        net_count = len(self.db['net']['entries'])
        text = (f"Channel {channel} has {count} bans in the blacklist "
                f"({net_count} in the network blacklist).")
        never = sum(1 for e in entries if not e.get('hits'))
        if count:
            text += f" {never} of them never caught anyone."
        room = self._banRoom(irc, channel)
        if room is not None:
            used = len(irc.state.channels[channel].bans)
            text += f" Channel ban list: {used}/{used + room}."
        irc.reply(text)
    stats = wrap(stats, [('checkChannelCapability', 'op'), 'channel'])

    def stale(self, irc, msg, args, channel, days):
        """[<channel>] [<days>]
        Lists the entries that haven't caught anyone in <days> days (default
        30), oldest first; entries that never have count from when they were
        added. Candidates to delete to keep the channel's ban list short.
        """
        bucket = self._get_channel_bucket(channel)
        with self._db_lock:
            items = list(bucket['entries'].items()) if bucket else []
        self._replyStale(irc, channel, items, days or 30,
                         f"Stale bans for {channel} (no hits in {days or 30} days)")
    stale = wrap(stale, [('checkChannelCapability', 'op'), 'channel', optional('positiveInt')])

    def list(self, irc, msg, args, channel):
        """[<channel>]
        Lists all blacklisted masks with elapsed and remaining time.
        """
        self._showBans(irc, msg, channel)
    list = wrap(list, [('checkChannelCapability', 'op'), 'channel'])

    def kick(self, irc, msg, args, channel, nick, reason):
        """[<channel>] <nick> [<reason>]"""
        if nick not in irc.state.channels[channel].users:
            irc.error(f"{nick} is not in the channel.")
            return
        reason = reason or "Kicked by an operator."
        irc.queueMsg(ircmsgs.kick(channel, nick, reason))
    kick = wrap(kick, [('checkChannelCapability', 'op'), 'channel', 'nick', optional('text')])

    # -----------------------------------------------------------------
    # Per-channel exemption list
    # -----------------------------------------------------------------

    class exempt(callbacks.Commands):
        """Manages hostmasks that this channel's blacklist will never touch.
        Masks are appended one at a time, and can be grouped under a name
        (usually a nick) so one person can carry several."""

        plugin = None

        def add(self, irc, msg, args, channel, first, second):
            """[<channel>] <nick> <hostmask> | [<channel>] <hostmask>
            Adds <hostmask> to this channel's exempt list (appended, never
            replacing), optionally filed under <nick>: `add`, `timer` and
            auto-detected manual bans refuse to blacklist a hostmask matching
            it, and joins matching it are left alone.
            """
            p = self.plugin
            with p._db_lock:
                store = p._ensure_channel_bucket(channel)
            err = p._exemptAdd(store, first, second)
            irc.error(err) if err else irc.replySuccess()
        add = wrap(add, [('checkChannelCapability', 'op'), 'channel',
                         'somethingWithoutSpaces', optional('somethingWithoutSpaces')])

        def remove(self, irc, msg, args, channel, first, second):
            """[<channel>] <nick> [<hostmask>] | [<channel>] <hostmask>
            Removes <hostmask> from the exempt list, or, given only a <nick>,
            every mask filed under that name.
            """
            p = self.plugin
            bucket = p._get_channel_bucket(channel)
            err = p._exemptRemove(bucket, first, second) if bucket \
                else "This channel has no exempt list."
            irc.error(err) if err else irc.replySuccess()
        remove = wrap(remove, [('checkChannelCapability', 'op'), 'channel',
                               'somethingWithoutSpaces', optional('somethingWithoutSpaces')])

        def list(self, irc, msg, args, channel, label):
            """[<channel>] [<nick>]
            Lists the exempt masks, grouped by name, or just <nick>'s masks.
            """
            p = self.plugin
            p._replyExemptList(irc, msg, p._get_channel_bucket(channel) or {},
                               channel, label)
        list = wrap(list, [('checkChannelCapability', 'op'), 'channel',
                           optional('somethingWithoutSpaces')])

    # -----------------------------------------------------------------
    # Network-wide blacklist
    # -----------------------------------------------------------------

    class net(callbacks.Commands):
        """The network-wide blacklist: entries here are enforced in every
        channel currently enforcing it (see the enforceGlobal config)."""

        plugin = None

        def add(self, irc, msg, args, optlist, target, reason):
            """[--force] <nick|hostmask> [<reason>]
            Adds <nick|hostmask> to the network-wide blacklist and immediately
            bans/kicks it in every channel currently enforcing it. Refuses a
            mask matching more people than a channel's maxBanMatches, or one
            an existing network entry already covers, unless --force is given.
            """
            p = self.plugin
            if not p._isKnownNick(irc, target) and p._completeMask(target) is None:
                irc.error(p._badMask(target))
                return
            mask = p._createNetMask(irc, target)
            if not mask:
                irc.error("Could not create hostmask.")
                return
            if p._isSelfBan(irc, mask):
                p._refuseSelfBan(irc, msg)
                return
            real_hostmask = p._resolveHostmask(irc, target)
            if p._isExemptNet(real_hostmask or mask):
                irc.error("That hostmask is exempt from the network blacklist.")
                return
            reason = reason or "Network-wide ban."
            err, note = p._guardNewNet(irc, mask, None, dict(optlist).get('force'))
            if err:
                irc.error(err, **p._private(None))
                return
            p._net_add(mask, msg.nick, reason)
            reached, skipped, full = p._enforceNet(irc, mask, reason)
            irc.reply("Added to the network blacklist. " +
                      p._netReachText(reached, skipped, full))
            if note:
                p._tell(irc, None, note.strip())
        add = wrap(add, ['admin', getopts({'force': ''}), 'somethingWithoutSpaces',
                         optional('text')])

        def delete(self, irc, msg, args, target):
            """<mask|ID>"""
            p = self.plugin
            bucket = p.db['net']
            mask = p._resolve(bucket, target)
            if not mask:
                irc.error(f"Not found in the network blacklist: {target}")
                return
            entry_id = bucket['entries'][mask]['id']
            with p._db_lock:
                del bucket['entries'][mask]
                p._dbWrite()
            for chan in list(irc.state.channels.keys()):
                irc.queueMsg(ircmsgs.unban(chan, mask))
            p._unschedule('net', None, entry_id)
            irc.replySuccess()
        delete = wrap(delete, ['admin', 'somethingWithoutSpaces'])

        def timer(self, irc, msg, args, optlist, target, minutes, reason):
            """[--force] <nick|hostmask> [<minutes>] [<reason>]
            Applies a temporary network-wide ban. If minutes are not provided,
            uses netTimerExpiry. --force skips the maxBanMatches and
            already-covered checks, as in net add.
            """
            p = self.plugin
            if not p._isKnownNick(irc, target) and p._completeMask(target) is None:
                irc.error(p._badMask(target))
                return
            mask = p._createNetMask(irc, target)
            if not mask:
                irc.error("Could not create hostmask.")
                return
            if p._isSelfBan(irc, mask):
                p._refuseSelfBan(irc, msg)
                return
            real_hostmask = p._resolveHostmask(irc, target)
            if p._isExemptNet(real_hostmask or mask):
                irc.error("That hostmask is exempt from the network blacklist.")
                return

            if minutes is None:
                minutes = p.registryValue('netTimerExpiry')
                if minutes <= 0:
                    irc.error("Please specify minutes or set netTimerExpiry > 0.")
                    return

            reason = reason or "Temporary network-wide ban."
            expire_at = time.time() + (minutes * 60)
            err, note = p._guardNewNet(irc, mask, expire_at, dict(optlist).get('force'))
            if err:
                irc.error(err, **p._private(None))
                return
            entry_id = p._net_add(mask, msg.nick, reason, expire_at=expire_at, expire_mode='full')
            reached, skipped, full = p._enforceNet(irc, mask, reason)
            p._schedule_expiry(irc.network, 'net', None, entry_id, expire_at, 'full')
            irc.reply(f"Added to the network blacklist for {minutes} minutes. " +
                      p._netReachText(reached, skipped, full))
            if note:
                p._tell(irc, None, note.strip())
        timer = wrap(timer, ['admin', getopts({'force': ''}), 'somethingWithoutSpaces',
                             optional('positiveInt'), optional('text')])

        def list(self, irc, msg, args):
            """takes no arguments"""
            self.plugin._showBans(irc, msg, None)
        list = wrap(list, ['admin'])

        def search(self, irc, msg, args, pattern):
            """<pattern>"""
            self.plugin._showBans(irc, msg, None, pattern)
        search = wrap(search, ['admin', 'text'])

        def clear(self, irc, msg, args, confirm):
            """confirm
            Wipes the ENTIRE network blacklist. You must literally pass the
            word "confirm".
            """
            p = self.plugin
            if confirm.lower() != 'confirm':
                irc.error('This removes every network-wide entry. Re-run as: net clear confirm')
                return

            bucket = p.db['net']
            with p._db_lock:
                if not bucket['entries']:
                    irc.reply("Network blacklist is already empty.")
                    return
                masks = list(bucket['entries'].items())
                bucket['entries'] = {}
                p._dbWrite()

            for chan in list(irc.state.channels.keys()):
                for m in p._modeMsgs(irc, chan, [mask for mask, _ in masks], unban=True):
                    irc.queueMsg(m)
            for mask, e in masks:
                p._unschedule('net', None, e['id'])
            irc.reply(f"Cleared {len(masks)} entries from the network blacklist.")
        clear = wrap(clear, ['admin', 'somethingWithoutSpaces'])

        def stale(self, irc, msg, args, days):
            """[<days>]
            Lists the network entries that haven't caught anyone in <days>
            days (default 30), oldest first; entries that never have count
            from when they were added.
            """
            p = self.plugin
            with p._db_lock:
                items = list(p.db['net']['entries'].items())
            p._replyStale(irc, None, items, days or 30,
                          f"Stale network bans (no hits in {days or 30} days)")
        stale = wrap(stale, ['admin', optional('positiveInt')])

        def exemptadd(self, irc, msg, args, first, second):
            """<nick> <hostmask> | <hostmask>
            Adds <hostmask> to the network exempt list (appended, never
            replacing), optionally filed under <nick>.
            """
            p = self.plugin
            err = p._exemptAdd(p.db['net'], first, second)
            irc.error(err) if err else irc.replySuccess()
        exemptadd = wrap(exemptadd, ['admin', 'somethingWithoutSpaces',
                                     optional('somethingWithoutSpaces')])

        def exemptremove(self, irc, msg, args, first, second):
            """<nick> [<hostmask>] | <hostmask>
            Removes <hostmask> from the network exempt list, or, given only a
            <nick>, every mask filed under that name.
            """
            p = self.plugin
            err = p._exemptRemove(p.db['net'], first, second)
            irc.error(err) if err else irc.replySuccess()
        exemptremove = wrap(exemptremove, ['admin', 'somethingWithoutSpaces',
                                           optional('somethingWithoutSpaces')])

        def exemptlist(self, irc, msg, args, label):
            """[<nick>]
            Lists the network exempt masks, grouped by name, or just <nick>'s.
            """
            p = self.plugin
            p._replyExemptList(irc, msg, p.db['net'], None, label)
        exemptlist = wrap(exemptlist, ['admin', optional('somethingWithoutSpaces')])

    # -----------------------------------------------------------------
    # IRC event handlers
    # -----------------------------------------------------------------

    def doMode(self, irc, msg):
        """Syncs the DB with manual bans/unbans made directly on IRC."""
        channel = msg.args[0]
        if len(msg.args) < 3 or not ircutils.isChannel(channel):
            return

        # The bot itself being opped (by anyone): re-apply the bans the
        # channel is missing, like Eggdrop's recheck_bans.
        for mode, arg in ircutils.separateModes(msg.args[1:]):
            if mode in ('+o', '+h') and arg and ircutils.strEqual(arg, irc.nick):
                self._trackPresentExtbans(irc, channel)
                self._resyncBans(irc, channel)
                self._unlock(irc.network, channel)
                break

        # Someone on the channel (not a service) deopping several people.
        state = irc.state.channels.get(channel)
        if state is not None and msg.nick in state.users:
            for mode, arg in ircutils.separateModes(msg.args[1:]):
                if mode == '-o' and arg and not ircutils.strEqual(arg, msg.nick):
                    self._flood(irc, channel, 'deop', msg.nick, msg.prefix,
                                value=arg.lower())

        # A +b matching the bot itself (Eggdrop's got_ban): undo it at once
        # and, if kickOnSelfBan, kick whoever set it. Needs ops to act.
        for mode, arg in ircutils.separateModes(msg.args[1:]):
            if mode == '+b' and arg and self._isSelfBan(irc, arg):
                try:
                    state = irc.state.channels[channel]
                except KeyError:
                    continue
                if state.isOp(irc.nick) or state.isHalfop(irc.nick):
                    irc.queueMsg(ircmsgs.unban(channel, arg))
                    self._reactToSelfBan(irc, msg, channel)

        if ircutils.strEqual(msg.nick, irc.nick):
            return

        # One MODE line can carry several changes (+bb, -bb, +b-b...).
        for mode, mask in ircutils.separateModes(msg.args[1:]):
            if mode not in ('+b', '-b') or not mask:
                continue
            if self._looksLikeExtban(mask):
                self._manualExtban(channel, mode, mask, msg.nick)
            elif mode == '-b':
                self._manualUnban(channel, mask)
            elif not self._isSelfBan(irc, mask):  # that one is undone above
                self._manualBan(irc, channel, mask, msg.nick)

    def _manualBan(self, irc, channel, mask, setter):
        """Somebody other than the bot set +b `mask`."""
        # An op re-setting a lifted entry's ban puts it back on the channel.
        with self._db_lock:
            bucket = self.db['channels'].get(channel.lower())
            entry = bucket['entries'].get(mask) if bucket else None
            if entry is not None and entry.get('lifted'):
                entry['lifted'] = False
                self._dbWrite()
        if entry is not None or not self.registryValue('addManualBans', channel) \
                or self._isExempt(channel, mask):
            return
        # manualBans: 'forget' lifts the +b and drops the entry after
        # banlistExpiry; 'remember' lifts it but keeps the entry, like one
        # made with `add` (so it comes back on a matching join); 'keep' never
        # lifts it.
        how = self.registryValue('manualBans', channel)
        expiry = self.registryValue('banlistExpiry', channel)
        expire_at = time.time() + (expiry * 60) \
            if expiry > 0 and how != 'keep' else None
        expire_mode = None
        if expire_at:
            expire_mode = 'irc_only' if how == 'remember' else 'full'
        entry_id = self._internal_add(channel, mask, setter, "*manual ban",
                                      is_bot_cmd=(how == 'remember'),
                                      expire_at=expire_at, expire_mode=expire_mode)
        if expire_at:
            self._schedule_expiry(irc.network, 'channel', channel, entry_id,
                                  expire_at, expire_mode)

    def _manualUnban(self, channel, mask):
        """Somebody other than the bot set -b `mask`. Bans ops set by hand are
        dropped; bot-added ones are kept, marked lifted so a later resync
        doesn't undo this deliberate unban, and return on the next matching
        join -- unless deleteOnManualUnban is on."""
        with self._db_lock:
            bucket = self.db['channels'].get(channel.lower())
            entry = bucket['entries'].get(mask) if bucket else None
        if entry is None:
            return
        if not entry['is_bot_cmd'] \
                or self.registryValue('deleteOnManualUnban', channel):
            self._internal_del(channel, mask)
            self._unschedule('channel', channel, entry['id'])
            logger.info(f"Manual unban: {mask} removed from DB")
            return
        with self._db_lock:
            entry['lifted'] = True
            # A timed ban ('full') keeps its timer, or its entry would never
            # expire. Otherwise only the +b was going to be lifted: done.
            timed = entry.get('expire_mode') == 'full'
            if not timed:
                entry['expire_at'] = entry['expire_mode'] = None
            self._dbWrite()
        if not timed:
            self._unschedule('channel', channel, entry['id'])
        logger.info(f"Manual unban: {mask} kept in DB (is bot blacklist entry)")

    def _manualExtban(self, channel, mode, mask, setter):
        """An extban was set or removed. With trackExtbans on it is stored
        verbatim, never interpreted: no expiry, no kicks. A -b always drops
        it from the DB."""
        with self._db_lock:
            bucket = self.db['channels'].get(channel.lower())
            known = bucket is not None and mask in bucket['entries']
        if mode == '-b':
            if known:
                self._manualUnban(channel, mask)
        elif not known and self.registryValue('trackExtbans', channel) \
                and self.registryValue('addManualBans', channel):
            self._internal_add(channel, mask, setter, "EXTBAN")

    def _trackPresentExtbans(self, irc, channel):
        """Stores the extbans already on the channel (see trackExtbans)."""
        try:
            present = list(irc.state.channels[channel].bans)
        except KeyError:
            return
        for mask in present:
            if self._looksLikeExtban(mask):
                self._manualExtban(channel, '+b', mask, irc.nick)

    def doJoin(self, irc, msg):
        if ircutils.strEqual(msg.nick, irc.nick):
            return
        for channel in msg.args[0].split(','):
            if not self._enforceMember(irc, channel, msg.nick, msg.prefix):
                self._watchJoin(irc, channel, msg)

    def doPrivmsg(self, irc, msg):
        self._watchText(irc, msg)

    def doNotice(self, irc, msg):
        self._watchText(irc, msg)

    def doPart(self, irc, msg):
        self._watchLeave(irc, msg.args[0].split(','), msg,
                         msg.args[1] if len(msg.args) > 1 else '')

    def doQuit(self, irc, msg):
        text = msg.args[0] if msg.args else ''
        if not self._noteSplit(irc, msg, text):
            self._watchLeave(irc, msg.tagged('channels') or (), msg, text)

    def doKick(self, irc, msg):
        channel = msg.args[0]
        state = irc.state.channels.get(channel)
        if state is not None and msg.nick in state.users:
            for _ in msg.args[1].split(','):
                if self._flood(irc, channel, 'kick', msg.nick, msg.prefix):
                    break

    def doNick(self, irc, msg):
        """A nick change can make a member match a nick ban (e.g.
        *cunt*!*@*), so re-check them in every channel they share with the
        bot, like Eggdrop's gotnick -> check_this_member."""
        if not msg.args or ircutils.strEqual(msg.nick, irc.nick):
            return
        newnick = msg.args[0]
        if ircutils.strEqual(newnick, irc.nick):
            return
        try:
            _, user, host = ircutils.splitHostmask(msg.prefix)
        except Exception:
            return
        prefix = ircutils.joinHostmask(newnick, user, host)
        for channel, state in list(irc.state.channels.items()):
            if newnick in state.users \
                    and not self._enforceMember(irc, channel, newnick, prefix):
                self._flood(irc, channel, 'nick', newnick, prefix)

    def doChghost(self, irc, msg):
        """IRCv3 CHGHOST: a member's user@host changed in place (a vhost or
        cloak on identify, or losing one), so re-check them the way doNick
        does. Without the cap the ircd fakes a quit and rejoin instead,
        which doJoin already covers."""
        if len(msg.args) < 2 or ircutils.strEqual(msg.nick, irc.nick):
            return
        prefix = ircutils.joinHostmask(msg.nick, msg.args[0], msg.args[1])
        for channel, state in list(irc.state.channels.items()):
            if msg.nick in state.users:
                self._enforceMember(irc, channel, msg.nick, prefix)

    def do478(self, irc, msg):
        """ERR_BANLISTFULL: a +b didn't take because the channel's ban list
        is full. Mark the matching channel entry lifted, so it's clear it
        isn't on the channel; like any lifted entry it is tried again on
        the next matching join."""
        if len(msg.args) < 3 or not ircutils.isChannel(msg.args[1]):
            return
        channel, mask = msg.args[1], msg.args[2]
        logger.warning(f"ChanTools: {channel}'s ban list is full; {mask} not set.")
        with self._db_lock:
            bucket = self.db['channels'].get(channel.lower())
            entry = bucket['entries'].get(mask) if bucket else None
            if entry is not None and not entry.get('lifted'):
                entry['lifted'] = True
                self._dbWrite()

    def do368(self, irc, msg):
        """End of the channel ban list, requested by Limnoria on join. If the
        bot already has ops by now, sync the stored bans to the channel."""
        if len(msg.args) >= 2 and ircutils.isChannel(msg.args[1]):
            self._trackPresentExtbans(irc, msg.args[1])
            self._resyncBans(irc, msg.args[1])
            self._unlock(irc.network, msg.args[1])


Class = ChanTools

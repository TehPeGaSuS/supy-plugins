"""
The ban engine: storage, exemptions, ircd limits, expiry timers and
enforcement. Moved over from the Blacklist plugin; plugin.py holds the
commands and the IRC event handlers that drive it.
"""

import fnmatch
import json
import logging
import os
import re
import threading
import time
import urllib.request

from supybot import conf, ircdb, ircmsgs, ircutils, schedule, world

from . import migrate

logger = logging.getLogger('supybot.plugins.ChanTools')


class BanEngine:
    """Mixin for the plugin class: needs its registryValue()."""

    banmasks = {
        0: '*!ident@host', 1: '*!*ident@host', 2: '*!*@host',
        3: '*!*ident@*.host', 4: '*!*@*.host', 5: 'nick!ident@host',
        6: 'nick!*ident@host', 7: 'nick!*@host', 8: 'nick!*ident@*.host',
        9: 'nick!*@*.host', 10: '*!ident@*'
    }

    def _startBans(self, irc):
        """Loads the ban database (taking over Blacklist's on the very first
        load) and re-arms the expiry timers."""
        self.dbfile = os.path.join(str(conf.supybot.directories.data),
                                   'ChanTools', 'chantools.json')
        self._db_lock = threading.RLock()
        self.db = {}
        migrate.fromBlacklist(self.dbfile)
        self._initdb()
        self._reschedule_all(irc)

    def _stopBans(self):
        """Cancels this instance's timers. Left behind, they would fire on
        the unloaded instance and write its outdated database to disk."""
        migrate.cancelTimers('ChanTools:')

    # -----------------------------------------------------------------
    # DB persistence, schema & migration
    # -----------------------------------------------------------------

    def _initdb(self):
        try:
            if not os.path.exists(os.path.dirname(self.dbfile)):
                os.makedirs(os.path.dirname(self.dbfile))
            if os.path.exists(self.dbfile):
                with open(self.dbfile, 'r') as f:
                    self.db = json.load(f)
            else:
                self.db = {}
            self._migrate_legacy()
            self.db.setdefault('channels', {})
            self.db.setdefault('net', {'entries': {}, 'exempt': []})
            self.db['net'].setdefault('entries', {})
            self.db['net'].setdefault('exempt', [])
            for bucket in self.db['channels'].values():
                bucket.setdefault('exempt', [])
            self._dbWrite()
        except Exception as e:
            logger.error(f"Error loading DB: {e}")
            self.db = {'channels': {}, 'net': {'entries': {}, 'exempt': []}}

    def _migrate_legacy(self):
        """Converts the old {channel: {mask: [adder, created_at, reason,
        is_bot_cmd, expiry_at]}} schema (positional IDs, no net list, no
        exempt list) into the current schema with stable per-entry IDs."""
        if not self.db or 'channels' in self.db or 'net' in self.db:
            return
        old = self.db
        migrated = {}
        for chan, masks in old.items():
            entries = {}
            next_id = 1
            if not isinstance(masks, dict):
                continue
            for mask, data in masks.items():
                if not isinstance(data, list):
                    continue
                adder = data[0] if len(data) > 0 else 'unknown'
                created_at = data[1] if len(data) > 1 else time.time()
                reason = data[2] if len(data) > 2 else ''
                is_bot_cmd = data[3] if len(data) > 3 else False
                expire_at = data[4] if len(data) > 4 else None
                expire_mode = 'full' if expire_at else None
                entries[mask] = {
                    'id': next_id, 'adder': adder, 'created_at': created_at,
                    'reason': reason, 'is_bot_cmd': is_bot_cmd,
                    'expire_at': expire_at, 'expire_mode': expire_mode,
                }
                next_id += 1
            migrated[chan] = {'entries': entries, 'exempt': []}
        self.db = {'channels': migrated, 'net': {'entries': {}, 'exempt': []}}
        logger.info("ChanTools: migrated legacy database to the new schema.")

    def _dbWrite(self):
        with self._db_lock:
            try:
                with open(self.dbfile, 'w') as f:
                    json.dump(self.db, f, indent=2)
            except Exception as e:
                logger.error(f"Error writing DB: {e}")

    # -----------------------------------------------------------------
    # Bucket / entry helpers
    # -----------------------------------------------------------------

    def _get_channel_bucket(self, channel):
        return self.db['channels'].get(channel.lower())

    def _ensure_channel_bucket(self, channel):
        c_lower = channel.lower()
        with self._db_lock:
            bucket = self.db['channels'].setdefault(
                c_lower, {'entries': {}, 'exempt': []})
        return bucket

    def _resolve(self, bucket, token):
        """Resolves a mask-or-ID user token to the actual mask key in bucket."""
        if not bucket:
            return None
        if token.isdigit():
            idx = int(token)
            for m, e in bucket['entries'].items():
                if e['id'] == idx:
                    return m
            return None
        return token if token in bucket['entries'] else None

    def _entryMatches(self, mask, e, pattern):
        needle = pattern.lower()
        return needle in f"{mask} {e['adder']} {e['reason']}".lower() \
            or fnmatch.fnmatch(mask.lower(), f"*{needle}*")

    def _freeId(self, bucket):
        """The lowest number no entry is using, so a deleted ban's number is
        given out again."""
        used = {e['id'] for e in bucket['entries'].values()}
        n = 1
        while n in used:
            n += 1
        return n

    def _internal_add(self, channel, mask, adder, reason, is_bot_cmd=False,
                       expire_at=None, expire_mode=None):
        c_lower = channel.lower()
        with self._db_lock:
            bucket = self.db['channels'].setdefault(
                c_lower, {'entries': {}, 'exempt': []})
            existing = bucket['entries'].get(mask)
            entry_id = existing['id'] if existing else self._freeId(bucket)
            if existing:  # its old timer goes with it
                self._unschedule('channel', channel, entry_id)
            bucket['entries'][mask] = {
                'id': entry_id, 'adder': adder, 'created_at': time.time(),
                'reason': reason, 'is_bot_cmd': is_bot_cmd,
                'expire_at': expire_at, 'expire_mode': expire_mode,
                'lifted': False,
            }
            self._dbWrite()
        return entry_id

    def _internal_del(self, channel, mask):
        c_lower = channel.lower()
        with self._db_lock:
            bucket = self.db['channels'].get(c_lower)
            if bucket and mask in bucket['entries']:
                del bucket['entries'][mask]
                self._dbWrite()
                return True
        return False

    def _net_add(self, mask, adder, reason, expire_at=None, expire_mode=None):
        with self._db_lock:
            bucket = self.db['net']
            existing = bucket['entries'].get(mask)
            entry_id = existing['id'] if existing else self._freeId(bucket)
            if existing:  # its old timer goes with it
                self._unschedule('net', None, entry_id)
            bucket['entries'][mask] = {
                'id': entry_id, 'adder': adder, 'created_at': time.time(),
                'reason': reason, 'is_bot_cmd': True,
                'expire_at': expire_at, 'expire_mode': expire_mode,
            }
            self._dbWrite()
        return entry_id

    # -----------------------------------------------------------------
    # Exempt lists: masks, optionally grouped under a label (usually the
    # person's nick). Shared by the channel lists and the network list. The
    # flat store['exempt'] list is what matching uses; store['exempt_names']
    # maps mask -> label purely for grouping, so old databases keep working.
    # -----------------------------------------------------------------

    def _exemptAdd(self, store, first, second):
        """Appends (never replaces). `first` is a label and `second` its
        mask, or `first` alone is a bare mask. Returns an error string or
        None."""
        label, mask = (first, second) if second is not None else (None, first)
        if not ircutils.isUserHostmask(mask) or not mask.isascii():
            return "Must be a nick!user@host mask (wildcards allowed, ASCII only)."
        if label is not None and (not label.isascii() or ircutils.isUserHostmask(label)):
            return "The name must be a plain ASCII label (usually a nick), not a mask."
        with self._db_lock:
            masks = store.setdefault('exempt', [])
            names = store.setdefault('exempt_names', {})
            if mask not in masks:
                masks.append(mask)
            if label is not None:
                names[mask] = label
            self._dbWrite()
        return None

    def _exemptRemove(self, store, first, second):
        """`first second` removes that mask from that label; a lone `first`
        removes that mask, or every mask under that label. Returns an error
        string or None."""
        with self._db_lock:
            masks = store.setdefault('exempt', [])
            names = store.setdefault('exempt_names', {})
            def labelled(m):
                return names.get(m, '').lower() == first.lower()
            if second is not None:
                victims = [m for m in masks if m == second and labelled(m)]
                if not victims:
                    return "That mask isn't listed under %s." % first
            elif first in masks:
                victims = [first]
            else:
                victims = [m for m in masks if labelled(m)]
                if not victims:
                    return "No exempt mask or name matches %s." % first
            for m in victims:
                masks.remove(m)
                names.pop(m, None)
            self._dbWrite()
        return None

    def _exemptGroups(self, store, label=None):
        """[(name or None, [masks])] in listing order -- named groups first,
        then the unnamed masks -- or just one name's group."""
        with self._db_lock:
            masks = list(store.get('exempt', []))
            names = dict(store.get('exempt_names', {}))
        if label is not None:
            sel = [m for m in masks if names.get(m, '').lower() == label.lower()]
            return [(names[sel[0]], sel)] if sel else []
        groups, plain = {}, []
        for m in masks:
            n = names.get(m)
            if n:
                groups.setdefault(n.lower(), (n, []))[1].append(m)
            else:
                plain.append(m)
        out = list(groups.values())
        if plain:
            out.append((None, plain))
        return out

    # -----------------------------------------------------------------
    # Exemption checks
    # -----------------------------------------------------------------

    def _matchesAny(self, patterns, hostmask):
        # NB: supybot.commands defines its own `any` (a wrap-spec converter),
        # which shadows the builtin via our `from supybot.commands import *`.
        # Spell this out as a loop instead of relying on builtin any().
        for p in patterns:
            if ircutils.hostmaskPatternEqual(p, hostmask):
                return True
        return False

    def _isExempt(self, channel, hostmask):
        if not hostmask:
            return False
        with self._db_lock:
            patterns = list(self.db['net'].get('exempt', []))
            bucket = self.db['channels'].get(channel.lower())
            if bucket:
                patterns += list(bucket.get('exempt', []))
        return self._matchesAny(patterns, hostmask)

    def _isExemptNet(self, hostmask):
        if not hostmask:
            return False
        with self._db_lock:
            patterns = list(self.db['net'].get('exempt', []))
        return self._matchesAny(patterns, hostmask)

    def _resolveHostmask(self, irc, target):
        """Best-effort resolution of a nick or mask argument to a concrete
        hostmask, for matching against exempt patterns."""
        if ircutils.isUserHostmask(target):
            return target
        try:
            return irc.state.nickToHostmask(target)
        except KeyError:
            return None

    def _looksLikeExtban(self, mask):
        """True if `mask` can't be a plain nick!user@host ban (e.g. an
        ircd-specific extban such as ~account:foo, $a:foo, or z:foo, or
        InspIRCd's banredirect nick!user@host#channel). A real mask always
        has an '@' with no ':' before it, and no '#' after it (hosts can't
        contain one). We never parse or interpret extban syntax -- just
        refuse to touch it."""
        at = mask.find('@')
        if at == -1:
            return True
        return ':' in mask[:at] or '#' in mask[at:]

    def _botHostmask(self, irc):
        try:
            return irc.state.nickToHostmask(irc.nick)
        except KeyError:
            return irc.prefix

    def _isSelfBan(self, irc, mask):
        """True if `mask` would match the bot itself."""
        return not self._looksLikeExtban(mask) and \
            ircutils.hostmaskPatternEqual(mask, self._botHostmask(irc))

    def _isBotTrusted(self, prefix, channel=None):
        """True if `prefix` maps to a bot user that explicitly has `admin`
        or the channel's op capability. ignoreDefaultAllow, as AutoMode
        does, so a stranger can't pass on Limnoria's default-allow rule."""
        caps = ['admin']
        if channel:
            caps.insert(0, ircdb.makeChannelCapability(channel, 'op'))
        # NB: a loop, not any() -- supybot.commands' `any` shadows the builtin.
        for cap in caps:
            if ircdb.checkCapability(prefix, cap, ignoreDefaultAllow=True):
                return True
        return False

    def _reactToSelfBan(self, irc, msg, channel):
        """Somebody (msg.prefix) just tried to ban the bot, and the ban has
        been refused or undone. If kickOnSelfBan is on: someone who is only
        an IRC op gets kicked with kickOnSelfBanReason; someone registered
        with the bot as a channel op or admin just gets the reason said in
        the channel, tagged with their nick."""
        if not channel or not self.registryValue('kickOnSelfBan', channel):
            return
        if not ircutils.isUserHostmask(msg.prefix) \
                or ircutils.strEqual(msg.nick, irc.nick):
            return
        reason = self.registryValue('kickOnSelfBanReason', channel)
        if self._isBotTrusted(msg.prefix, channel):
            irc.queueMsg(ircmsgs.privmsg(channel, f"{msg.nick}: {reason}"))
            return
        try:
            state = irc.state.channels[channel]
        except KeyError:
            return
        if msg.nick in state.users and (state.isOp(irc.nick) or state.isHalfop(irc.nick)):
            irc.queueMsg(ircmsgs.kick(channel, msg.nick, reason))

    def _refuseSelfBan(self, irc, msg, channel=None):
        """A command asked for a ban that matches the bot. Net commands pass
        no channel and use the one the command was sent in, if any. A
        trusted requester gets the reason in the reply itself; anyone else
        is handled like a manual self-ban (kicked, if the option is on)."""
        if channel is None and msg.args and ircutils.isChannel(msg.args[0]):
            channel = msg.args[0]
        if channel and self.registryValue('kickOnSelfBan', channel) \
                and self._isBotTrusted(msg.prefix, channel):
            reason = self.registryValue('kickOnSelfBanReason', channel)
            irc.error(f"I'm not going to ban myself. {reason}")
            return
        irc.error("I'm not going to ban myself.")
        self._reactToSelfBan(irc, msg, channel)

    # Nick characters (RFC 1459 specials included) plus the * and ? wildcards.
    _NICKISH = re.compile(r'^[A-Za-z\[\]\\`_^{|}*?][A-Za-z0-9\[\]\\`_^{|}*?-]*$')

    def _completeMask(self, target):
        """The banmask a token stands for: a nick, with or without wildcards,
        becomes nick!*@*, and a full nick!user@host is used as it is. Nothing
        else is guessed at: None for user@host, nick!user, extbans and
        anything non-ASCII (networks case-map nicks in US-ASCII, so such a
        ban can't match reliably)."""
        if not target or not target.isascii():
            return None
        if self._NICKISH.match(target):
            return target + '!*@*'
        if ircutils.isUserHostmask(target) and target[0] not in '~$' \
                and not self._looksLikeExtban(target):
            return target
        return None

    def _badMask(self, target):
        """Error for a target _completeMask refuses."""
        return (f'"{target}" isn\'t a nick or a full banmask (ASCII only). Use a '
                'nick (bob, or bob* with wildcards) or nick!user@host, for '
                'example: *!*@bad.host.com or *!baduser@*.isp.net')

    def _isKnownNick(self, irc, target):
        """True if `target` currently resolves to a real, known nick.
        NB: ircutils.isNick() is deliberately NOT used here -- Limnoria
        monkeypatches it (see conf.py) to defer to the lenient
        supybot.protocols.irc.strictRfc setting, under which almost any
        space-free, '!'-free, non-channel string (including extban syntax
        like "~account:foo") reports as a "valid nick". Actual
        resolvability is the only reliable signal."""
        try:
            irc.state.nickToHostmask(target)
            return True
        except KeyError:
            return False

    # -----------------------------------------------------------------
    # ircd limits (ISUPPORT MODES / MAXLIST), mask coverage, hit tracking
    # -----------------------------------------------------------------

    def _modesPerLine(self, irc):
        """ISUPPORT MODES: how many list modes one MODE line may carry. If
        it's absent the spec default of 3 applies; present without a value
        means no limit, which we still cap at 12 to keep lines short."""
        supported = irc.state.supported
        if 'modes' not in supported:
            return 3
        return supported['modes'] or 12

    def _modeMsgs(self, irc, channel, masks, unban=False):
        """MODE messages setting +b (or -b) on `masks`, stacked as many per
        line as the ircd allows and kept well under the 512-byte limit."""
        build = ircmsgs.unbans if unban else ircmsgs.bans
        per_line = self._modesPerLine(irc)
        msgs, chunk, size = [], [], 0
        for mask in masks:
            if chunk and (len(chunk) >= per_line or size + len(mask) > 400):
                msgs.append(build(channel, chunk))
                chunk, size = [], 0
            chunk.append(mask)
            size += len(mask) + 1
        if chunk:
            msgs.append(build(channel, chunk))
        return msgs

    def _banRoom(self, irc, channel):
        """How many more +b the channel's ban list takes (ISUPPORT MAXLIST's
        b, or the older MAXBANS), or None if the ircd didn't say. Only +b is
        counted: Limnoria doesn't track +e/+I/+q, which share one pool with
        +b on some ircds (Solanum's MAXLIST=bqeI:100), and bans still in
        flight aren't counted either. So this can only overestimate the
        room, never refuse wrongly; do478 covers the gap."""
        supported = irc.state.supported
        limit = (supported.get('maxlist') or {}).get('b') or supported.get('maxbans')
        if not limit:
            return None
        try:
            used = len(irc.state.channels[channel].bans)
        except KeyError:
            return None
        return max(limit - used, 0)

    def _makeRoom(self, irc, channel, keep):
        """The ban list is full and `keep` needs a slot: if rotateBans is
        on, lift the least recently active ban this plugin owns (one of the
        channel's entries, or a network entry if the channel enforces
        those). Bans set outside the plugin and extbans are never touched.
        A permanent channel entry is only marked lifted and comes back on
        the next matching join, as with banlistExpiry; a timed one ('full'
        expiry, e.g. `timer` or a manual ban) is released early, entry and
        all, for good behaviour. A network entry is only lifted in this
        channel. Returns (mask, released), or None if nothing could go."""
        if not self.registryValue('rotateBans', channel):
            return None
        try:
            present = {b.lower() for b in irc.state.channels[channel].bans}
        except KeyError:
            return None
        candidates = []  # (last activity, mask, scope, entry)
        with self._db_lock:
            bucket = self.db['channels'].get(channel.lower())
            for m, e in (bucket['entries'].items() if bucket else ()):
                candidates.append((e.get('last_hit') or e['created_at'], m, 'channel', e))
            if self.registryValue('enforceGlobal', channel):
                for m, e in self.db['net']['entries'].items():
                    candidates.append((e.get('last_hit') or e['created_at'], m, 'net', e))
        candidates = [c for c in candidates
                      if c[1].lower() in present and c[1].lower() != keep.lower()
                      and not self._looksLikeExtban(c[1])]
        if not candidates:
            return None
        _, mask, scope, e = min(candidates, key=lambda c: c[0])
        irc.queueMsg(ircmsgs.unban(channel, mask))
        irc.state.channels[channel].bans.discard(mask)
        released = scope == 'channel' and e.get('expire_mode') == 'full'
        if scope == 'channel':
            with self._db_lock:
                if released:
                    self.db['channels'][channel.lower()]['entries'].pop(mask, None)
                else:
                    e['lifted'] = True
                    if e.get('expire_mode') == 'irc_only':
                        e['expire_at'] = e['expire_mode'] = None
                self._dbWrite()
            self._unschedule('channel', channel, e['id'])
        logger.info(f"ChanTools: {channel}'s ban list is full; "
                    f"{'released' if released else 'lifted'} {mask} "
                    f"to make room for {keep}.")
        return mask, released

    def _hasRoom(self, irc, channel, mask):
        """True if a +b for `mask` should fit, making room first if the
        list is full and rotateBans allows it."""
        return self._banRoom(irc, channel) != 0 \
            or self._makeRoom(irc, channel, mask) is not None

    def _maskCovers(self, wide, narrow):
        """True if every hostmask `narrow` matches is also matched by `wide`:
        a '*' in `wide` absorbs anything, a '?' any one character but a '*',
        and everything else must be equal under IRC casemapping."""
        a, b = ircutils.toLower(wide), ircutils.toLower(narrow)
        memo = {}
        def covers(i, j):
            if (i, j) not in memo:
                if i == len(a):
                    r = j == len(b)
                elif a[i] == '*':
                    r = covers(i + 1, j) or (j < len(b) and covers(i, j + 1))
                elif j == len(b):
                    r = False
                elif a[i] == '?':
                    r = b[j] != '*' and covers(i + 1, j + 1)
                else:
                    r = a[i] == b[j] and covers(i + 1, j + 1)
                memo[(i, j)] = r
            return memo[(i, j)]
        return covers(0, 0)

    def _coverage(self, entries, mask, expire_at=None):
        """(covering, covered) for a new `mask` against existing (mask, entry)
        pairs: an entry that already bans everything `mask` would (and lasts
        at least as long), and the narrower entries `mask` makes redundant.
        The identical mask is neither: re-adding it just updates the entry."""
        covering, covered = None, []
        for m, e in entries:
            if ircutils.toLower(m) == ircutils.toLower(mask) \
                    or self._looksLikeExtban(m):
                continue
            if self._maskCovers(m, mask):
                theirs = e.get('expire_at') if e.get('expire_mode') == 'full' else None
                if covering is None and (theirs is None or
                        (expire_at is not None and theirs >= expire_at)):
                    covering = (m, e)
            elif self._maskCovers(mask, m):
                covered.append((m, e))
        return covering, covered

    def _coveredNote(self, covered, limit=5):
        """Reply suffix naming the existing entries a new mask makes redundant."""
        if not covered:
            return ""
        names = ", ".join(f"[{e['id']}] {m}" for m, e in covered[:limit])
        if len(covered) > limit:
            names += f" and {len(covered) - limit} more"
        return (f" It also covers {names}; delete "
                f"{'them' if len(covered) > 1 else 'it'} to free ban list slots.")

    def _matchingMembers(self, irc, channel, mask, exempt):
        """Nicks in `channel` whose hostmask matches `mask`, except the bot
        itself and anything the `exempt(hostmask)` callable protects."""
        try:
            members = list(irc.state.channels[channel].users)
        except KeyError:
            return []
        if self._looksLikeExtban(mask):
            return []  # the ircd decides who it matches
        out = []
        for nick in members:
            if ircutils.strEqual(nick, irc.nick):
                continue
            try:
                hm = irc.state.nickToHostmask(nick)
            except KeyError:
                continue
            if not exempt(hm) and ircutils.hostmaskPatternEqual(mask, hm):
                out.append(nick)
        return out

    def _tooBroad(self, irc, channel, mask, exempt):
        """An error string if `mask` matches more members of `channel` than
        its maxBanMatches allows (0 = no limit), else None."""
        limit = self.registryValue('maxBanMatches', channel)
        if not limit:
            return None
        n = len(self._matchingMembers(irc, channel, mask, exempt))
        if n <= limit:
            return None
        return (f"{mask} matches {n} people in {channel} (maxBanMatches is "
                f"{limit}). Add --force if you really mean it.")

    def _recordHit(self, scope, channel, mask, count=1):
        """Counts `count` people caught by an entry and stamps when."""
        with self._db_lock:
            bucket = self.db['net'] if scope == 'net' \
                else self.db['channels'].get(channel.lower())
            entry = bucket['entries'].get(mask) if bucket else None
            if entry is None:
                return
            entry['hits'] = entry.get('hits', 0) + count
            entry['last_hit'] = time.time()
            self._dbWrite()

    def _ago(self, seconds):
        seconds = max(int(seconds), 0)
        for unit, size in (('d', 86400), ('h', 3600), ('m', 60)):
            if seconds >= size:
                return f"{seconds // size}{unit}"
        return f"{seconds}s"

    def _hitText(self, e, now):
        """', 3 hits, last 2d ago' for an entry that has caught anyone."""
        hits = e.get('hits', 0)
        if not hits:
            return ""
        return (f", {hits} hit{'s' if hits != 1 else ''}, "
                f"last {self._ago(now - e['last_hit'])} ago")

    # -----------------------------------------------------------------
    # Expiry scheduling
    # -----------------------------------------------------------------

    def _event_name(self, scope, channel, entry_id):
        ch = channel.lower() if channel else '-'
        return f"ChanTools:{scope}:{ch}:{entry_id}"

    def _schedule_expiry(self, network, scope, channel, entry_id, expire_at, mode):
        if not expire_at or not mode:
            return
        # Re-adding a mask keeps its number: replace the old timer.
        self._unschedule(scope, channel, entry_id)
        schedule.addEvent(self._fire_expiry, expire_at,
                          name=self._event_name(scope, channel, entry_id),
                          args=(network, scope, channel, entry_id, mode))

    def _unschedule(self, scope, channel, entry_id):
        name = self._event_name(scope, channel, entry_id)
        try:
            schedule.removeEvent(name)
        except KeyError:
            pass

    def _reschedule_all(self, irc):
        """Restores expiry timers lost across a bot restart. The DB is the
        source of truth for expire_at/expire_mode; schedule.addEvent() only
        lives in memory, so every load must repopulate it."""
        now = time.time()
        network = irc.network
        for c_lower, bucket in list(self.db['channels'].items()):
            for mask, e in list(bucket['entries'].items()):
                expire_at = e.get('expire_at')
                mode = e.get('expire_mode')
                if not expire_at or not mode:
                    continue
                if expire_at <= now:
                    self._fire_expiry(network, 'channel', c_lower, e['id'], mode)
                else:
                    self._schedule_expiry(network, 'channel', c_lower, e['id'], expire_at, mode)
        for mask, e in list(self.db['net']['entries'].items()):
            expire_at = e.get('expire_at')
            mode = e.get('expire_mode')
            if not expire_at or not mode:
                continue
            if expire_at <= now:
                self._fire_expiry(network, 'net', None, e['id'], mode)
            else:
                self._schedule_expiry(network, 'net', None, e['id'], expire_at, mode)

    def _fire_expiry(self, network, scope, channel, entry_id, mode):
        irc = world.getIrc(network) if network else None
        if irc is None and world.ircs:
            irc = world.ircs[0]

        mask = None
        with self._db_lock:
            if scope == 'channel':
                bucket = self.db['channels'].get(channel.lower()) if channel else None
            else:
                bucket = self.db['net']
            if bucket:
                for m, e in bucket['entries'].items():
                    if e['id'] == entry_id:
                        mask = m
                        break
                if mask and mode == 'full':
                    del bucket['entries'][mask]
                    self._dbWrite()
                elif mask and mode == 'irc_only':
                    # The +b is lifted but the entry stays; nothing is pending
                    # any more. Clearing this keeps a reload from re-sending
                    # the UNBAN (and lifting a ban re-applied meanwhile), and
                    # stops `list` showing a stale "[expiring...]".
                    entry = bucket['entries'][mask]
                    entry['expire_at'] = None
                    entry['expire_mode'] = None
                    entry['lifted'] = True
                    self._dbWrite()

        if not mask or irc is None:
            return
        if scope == 'channel':
            irc.queueMsg(ircmsgs.unban(channel, mask))
        else:
            for chan in list(irc.state.channels.keys()):
                irc.queueMsg(ircmsgs.unban(chan, mask))

    def _rearm_irc_lift(self, irc, channel, mask, entry):
        """An entry's +b was just re-applied on join, so it is no longer
        'lifted'. For bot-added entries also arm a fresh banlistExpiry lift,
        the same way `add` does, so the ban doesn't outlive banlistExpiry.
        Timed ('full') entries keep their own timer, and manual-ban entries
        are never lifted by this path."""
        expiry = self.registryValue('banlistExpiry', channel)
        rearm = entry.get('is_bot_cmd') and entry.get('expire_mode') != 'full'
        expire_at = time.time() + (expiry * 60) if rearm and expiry > 0 else None
        mode = 'irc_only' if expire_at else None
        with self._db_lock:
            live = (self.db['channels'].get(channel.lower()) or {}) \
                .get('entries', {}).get(mask)
            if live is None:
                return
            live['lifted'] = False
            if rearm:
                live['expire_at'] = expire_at
                live['expire_mode'] = mode
            self._dbWrite()
        if not rearm:
            return
        self._unschedule('channel', channel, entry['id'])
        if expire_at:
            self._schedule_expiry(irc.network, 'channel', channel, entry['id'],
                                  expire_at, mode)

    # -----------------------------------------------------------------
    # Mask creation & pastebin
    # -----------------------------------------------------------------

    def _createMask(self, irc, target, num):
        """A full nick!user@host is used as given. A nick the bot can see is
        resolved to its real hostmask through the banmask template `num`.
        Another nick becomes nick!*@*; anything else is None
        (see _completeMask)."""
        if ircutils.isUserHostmask(target):
            return target if target.isascii() else None
        try:
            hostmask = irc.state.nickToHostmask(target)
        except KeyError:
            return self._completeMask(target)
        return self._maskFromHostmask(hostmask, num)

    def _maskFromHostmask(self, hostmask, num):
        """A real hostmask put through the banmask template `num`."""
        try:
            nick, ident, host = ircutils.splitHostmask(hostmask)
            template = self.banmasks.get(num, self.banmasks[2])
            mask = template.replace("nick", nick).replace("ident", ident).replace("host", host)
        except Exception:
            return None
        return mask if mask.isascii() else None

    def _createNetMask(self, irc, target):
        return self._createMask(irc, target, self.registryValue('netMaskNumber'))

    def _createPastebin(self, channel, content):
        """Uploads content to the configured paste service. Returns the URL,
        or None if there is no service or it didn't work."""
        api_url = self.registryValue('pastebinUrl', channel)
        if not api_url:
            return None
        try:
            field = self.registryValue('pastebinField', channel)
            boundary = '----SupybotChanTools'
            parts = [(f'name="{name}"', value) for name, _, value in
                     (opt.partition('=') for opt in
                      self.registryValue('pastebinExtra', channel).split())]
            if 'file' in field.lower():
                parts.append((f'name="{field}"; filename="banlist.txt"\r\n'
                              'Content-Type: text/plain; charset=utf-8', content))
            else:
                # dpaste.com and the like ignore text sent as a file.
                parts.append((f'name="{field}"', content))
            body = (''.join(
                f'--{boundary}\r\nContent-Disposition: form-data; {head}\r\n\r\n'
                f'{value}\r\n' for head, value in parts)
                + f'--{boundary}--\r\n').encode('utf-8')
            req = urllib.request.Request(api_url, data=body, method='POST')
            req.add_header('Content-Type', f'multipart/form-data; boundary={boundary}')
            # Cloudflare refuses Python's default one (error 1010).
            req.add_header('User-Agent', 'Limnoria')
            with urllib.request.urlopen(req, timeout=10) as response:
                url = response.read(2048).decode('utf-8').strip()
            if not re.fullmatch(r'https?://\S+', url):
                raise ValueError('not a URL: %r' % url[:100])
            return url
        except Exception as e:
            logger.error(f"Pastebin upload failed: {e}")
            return None

    def _kickMatching(self, irc, channel, mask, reason, exempt):
        """Kicks every member of `channel` whose hostmask matches `mask` (the
        enforce-bans behavior), except the bot itself and anything the
        `exempt(hostmask)` callable protects. Returns the nicks kicked."""
        kicked = self._matchingMembers(irc, channel, mask, exempt)
        for nick in kicked:
            irc.queueMsg(ircmsgs.kick(channel, nick, reason))
        return kicked

    def _enforceNet(self, irc, mask, reason):
        """Applies a network-blacklist mask across every channel that has
        enforceGlobal on, banning it and kicking every matching member.
        Returns (reached, skipped, full): [(channel, bot_has_ops)] for the
        channels it was applied in, the channels with enforceGlobal off, and
        the channels whose ban list was full (kicked there, but no +b)."""
        reached, skipped, full = [], [], []
        hits = 0
        for chan in list(irc.state.channels.keys()):
            if not self.registryValue('enforceGlobal', chan):
                skipped.append(chan)
                continue
            if not self._hasRoom(irc, chan, mask):
                full.append(chan)
            else:
                irc.queueMsg(ircmsgs.ban(chan, mask))
            hits += len(self._kickMatching(irc, chan, mask, reason, self._isExemptNet))
            state = irc.state.channels[chan]
            reached.append((chan, state.isOp(irc.nick) or state.isHalfop(irc.nick)))
        if hits:
            self._recordHit('net', None, mask, hits)
        return reached, skipped, full

    def _netTooBroad(self, irc, mask):
        """_tooBroad across every channel enforcing the network blacklist."""
        for chan in list(irc.state.channels.keys()):
            if self.registryValue('enforceGlobal', chan):
                err = self._tooBroad(irc, chan, mask, self._isExemptNet)
                if err:
                    return err
        return None

    def _guardNewNet(self, irc, mask, expire_at, force):
        """_guardNew for the network blacklist. Returns (error, note)."""
        if force:
            return None, ""
        err = self._netTooBroad(irc, mask)
        if err:
            return err, ""
        with self._db_lock:
            items = list(self.db['net']['entries'].items())
        covering, covered = self._coverage(items, mask, expire_at)
        if covering:
            m, e = covering
            return (f"{mask} is already covered by network entry [{e['id']}] "
                    f"{m}. Add --force to store it anyway."), ""
        return None, self._coveredNote(covered)

    def _netReachText(self, reached, skipped, full=(), limit=8):
        """One line saying where a network ban landed: the channels it was
        applied in and those where the bot has no op (so it won't take).
        Channels with enforceGlobal off are only mentioned when that leaves
        the ban enforced nowhere, and full ban lists are always mentioned."""
        def capped(names):
            text = ", ".join(names[:limit])
            return text + (f" and {len(names) - limit} more" if len(names) > limit else "")
        parts = []
        opped = [c for c, has_op in reached if has_op]
        no_op = [c for c, has_op in reached if not has_op]
        if opped:
            parts.append(f"Banned in {capped(opped)}.")
        if no_op and not opped:
            parts.append("I'm not op in any channel, so it won't be applied anywhere.")
        elif no_op:
            parts.append(f"I'm not op in {capped(no_op)}, so it won't be applied there.")
        if not reached:
            if skipped:
                n = len(skipped)
                parts.append("Not enforced anywhere yet: enforceGlobal is off in "
                             f"{n} channel{'s' if n != 1 else ''}.")
            else:
                parts.append("Not enforced anywhere yet.")
        if full:
            parts.append(f"The ban list is full in {capped(list(full))}, "
                         "so matching users are only kicked there.")
        return " ".join(parts)

    def _resyncBans(self, irc, channel):
        """Re-applies stored bans that are missing from the channel's ban
        list and kicks the members they match (Eggdrop's recheck_bans). Runs
        when the bot gains ops, or finishes joining already opped. Entries
        that were lifted on purpose (banlistExpiry, or an op's manual -b)
        are left alone: they come back on the next matching join.
        If the ban list can't take them all, the most recently active
        entries win and the rest are marked lifted, to return on join."""
        try:
            state = irc.state.channels[channel]
        except KeyError:
            return
        if not (state.isOp(irc.nick) or state.isHalfop(irc.nick)):
            return
        present = {b.lower() for b in state.bans}
        track = self.registryValue('trackExtbans', channel)
        # mask.lower() -> (mask, kick reason, exempt check, scope, entry)
        wanted = {}
        if self.registryValue('enabled', channel):
            with self._db_lock:
                bucket = self.db['channels'].get(channel.lower())
                items = list(bucket['entries'].items()) if bucket else []
            for mask, e in items:
                if not e.get('lifted'):
                    wanted[mask.lower()] = (
                        mask, e['reason'],
                        lambda hm: self._isExempt(channel, hm), 'channel', e)
        if self.registryValue('enforceGlobal', channel):
            with self._db_lock:
                net_items = list(self.db['net']['entries'].items())
            for mask, e in net_items:
                wanted.setdefault(mask.lower(), (
                    mask, e['reason'] or "Network-wide ban.", self._isExemptNet,
                    'net', e))
        todo = [w for k, w in wanted.items()
                if k not in present
                and (track or not self._looksLikeExtban(w[0]))
                and not self._isSelfBan(irc, w[0])]
        room = self._banRoom(irc, channel)
        if room is not None and len(todo) > room:
            todo.sort(key=lambda w: w[4].get('last_hit') or w[4]['created_at'],
                      reverse=True)
            todo, dropped = todo[:room], todo[room:]
            logger.warning(f"ChanTools: {channel}'s ban list is full; "
                           f"{len(dropped)} stored ban(s) not re-applied.")
            with self._db_lock:
                for mask, _, _, scope, e in dropped:
                    if scope == 'channel':
                        e['lifted'] = True
                self._dbWrite()
        for m in self._modeMsgs(irc, channel, [w[0] for w in todo]):
            irc.queueMsg(m)
        for mask, reason, exempt, scope, _ in todo:
            kicked = self._kickMatching(irc, channel, mask, reason, exempt)
            if kicked:
                self._recordHit(scope, channel, mask, len(kicked))

    def _guardNew(self, irc, channel, mask, expire_at, force):
        """Checks a new channel entry against the ones already stored and
        the people in the channel. Returns (error, note): refuse with
        `error` if set, else append `note` to the success reply."""
        if force:
            return None, ""
        exempt = lambda hm: self._isExempt(channel, hm)
        err = self._tooBroad(irc, channel, mask, exempt)
        if err:
            return err, ""
        bucket = self._get_channel_bucket(channel)
        with self._db_lock:
            items = list(bucket['entries'].items()) if bucket else []
        covering, covered = self._coverage(items, mask, expire_at)
        if covering:
            m, e = covering
            return (f"{mask} is already covered by [{e['id']}] {m}. "
                    "Add --force to store it anyway."), ""
        return None, self._coveredNote(covered)

    def _applyBan(self, irc, channel, mask, reason, exempt):
        """Sets the +b for a just-stored channel entry and kicks whoever it
        matches. If the ban list is full the +b is skipped and the entry
        marked lifted (it returns on the next matching join), unless
        rotateBans can lift an older one to make room. Returns a reply
        note."""
        note = ""
        full = self._banRoom(irc, channel) == 0
        lifted = self._makeRoom(irc, channel, mask) if full else None
        if lifted:
            old, released = lifted
            note = (f" {channel}'s ban list was full, so I " + (
                f"released timed ban {old} early to make room." if released else
                f"lifted {old} to make room (it comes back on a matching join)."))
        if full and not lifted:
            with self._db_lock:
                bucket = self.db['channels'].get(channel.lower())
                e = bucket['entries'].get(mask) if bucket else None
                if e is not None:
                    e['lifted'] = True
                    self._dbWrite()
            note = (f" {channel}'s ban list is full, so I couldn't set the "
                    "+b; it's stored, and matching users are kicked on join.")
        else:
            irc.queueMsg(ircmsgs.ban(channel, mask))
        kicked = self._kickMatching(irc, channel, mask, reason, exempt)
        if kicked:
            self._recordHit('channel', channel, mask, len(kicked))
        return note

    def _enforceMember(self, irc, channel, nick, prefix):
        """Bans and kicks `nick` (whose current hostmask is `prefix`) if the
        network or channel blacklist matches it. Exempts win. Returns True
        if it was enforced."""
        # A full ban list (with nothing to rotate out) still gets the
        # kick, just not the +b.
        if self.registryValue('enforceGlobal', channel) \
                and not self._isExemptNet(prefix):
            with self._db_lock:
                net_items = list(self.db['net']['entries'].items())
            for mask, e in net_items:
                if ircutils.hostmaskPatternEqual(mask, prefix):
                    if self._hasRoom(irc, channel, mask):
                        irc.queueMsg(ircmsgs.ban(channel, mask))
                    irc.queueMsg(ircmsgs.kick(channel, nick, e['reason'] or "Network-wide ban."))
                    self._recordHit('net', None, mask)
                    return True

        if self.registryValue('enabled', channel) \
                and not self._isExempt(channel, prefix):
            with self._db_lock:
                bucket = self.db['channels'].get(channel.lower())
                items = list(bucket['entries'].items()) if bucket else []
            for mask, e in items:
                if self._looksLikeExtban(mask):
                    continue
                if ircutils.hostmaskPatternEqual(mask, prefix):
                    banned = self._hasRoom(irc, channel, mask)
                    if banned:
                        irc.queueMsg(ircmsgs.ban(channel, mask))
                    irc.queueMsg(ircmsgs.kick(channel, nick, e['reason']))
                    self._recordHit('channel', channel, mask)
                    if banned:
                        self._rearm_irc_lift(irc, channel, mask, e)
                    return True
        return False

"""
Flood protection and bad words: what to count, what to match, and the steps
taken against whoever trips them. Bans go through the ban engine, so they are
listed, expire and respect the ircd's limits like any other.
"""

import collections
import difflib
import logging
import re
import threading
import time
import unicodedata

from supybot import callbacks, ircmsgs, ircutils, schedule, world

logger = logging.getLogger('supybot.plugins.ChanTools')

# type -> (what it counts, punishment steps when none is given)
FLOODS = {
    'chan': ('lines from one host', ('warn', 'kick', 'ban')),
    'ctcp': ('CTCPs from one host', ('kick', 'ban')),
    'join': ('joins from one host', ('ban',)),
    'nick': ('nick changes from one host', ('kick', 'ban')),
    'repeat': ('similar lines', ('kick', 'ban')),
    'kick': ('kicks by one op', ('kick',)),
    'deop': ('people deopped by one op', ('kick',)),
    'massjoin': ('different hosts joining', ('lock',)),
}

# kick and deop aren't part of these: turning on an op by mistake hurts.
PRESETS = {
    'relaxed': {'chan': (12, 15), 'ctcp': (5, 60), 'join': (8, 60),
                'nick': (8, 60), 'repeat': (6, 60), 'massjoin': (20, 10)},
    'normal': {'chan': (8, 10), 'ctcp': (3, 60), 'join': (5, 60),
               'nick': (5, 60), 'repeat': (4, 30), 'massjoin': (10, 10)},
    'strict': {'chan': (5, 8), 'ctcp': (2, 60), 'join': (3, 60),
               'nick': (3, 60), 'repeat': (3, 60), 'massjoin': (6, 10)},
}

BADWORD_STEPS = ('warn', 'kick', 'ban')

# The longest a flood limit can look back, and a netsplit is remembered.
MEMORY = 3600
# After a kick or ban, seconds to ignore what was already on its way.
IN_FLIGHT = 10
# The same line from *different* hosts only counts if it is at least this
# long: everybody says "lol" and "good morning".
SHARED_LINE = 20
# Limits on the work of comparing a line with the recent ones, which happens
# while the bot waits: characters looked at, and different lines tried.
COMPARE_CHARS = 120
COMPARE_LINES = 30
# "irc.a.net irc.b.net", the quit message of a netsplit.
_SPLIT = re.compile(r'^[\w*-]+(\.[\w*-]+)+ [\w*-]+(\.[\w*-]+)+$')

_LETTER = r'[^\W_]'


def plainText(text):
    """Text as it reads: no colours, one kind of letters, one case."""
    text = unicodedata.normalize('NFKC', ircutils.stripFormatting(text))
    return ' '.join(text.casefold().split())


def compileWord(pattern):
    """A regex for a bad word pattern. `word` only matches the whole word,
    `*word*` also inside longer ones, and a phrase its words in a row.
    Whatever punctuation is around or between them doesn't matter."""
    groups = 0
    words = []
    for word in plainText(pattern).split():
        first, *parts = [
            ''.join(_LETTER if c == '?' else re.escape(c) for c in part)
            for part in re.sub(r'\*+', '*', word).split('*')]
        regex = first
        for part in parts[:-1]:
            # What a middle part matches first is final (a lookahead is never
            # retried). Trying every combination would take practically
            # forever on a crafted line, with the whole bot waiting.
            groups += 1
            regex += r'(?=(%s*?%s))\%d' % (_LETTER, part, groups)
        if parts:
            regex += _LETTER + '*' + parts[-1]
        words.append(regex)
    return re.compile(r'(?<!%s)%s(?!%s)' % (
        _LETTER, r'[\W_]+'.join(words), _LETTER))


def similarTo(line, percent):
    """A function telling whether another line is at least `percent` similar
    to `line`. Identical ones always are; of the others only COMPARE_LINES
    are really compared."""
    matcher = difflib.SequenceMatcher(None, '', line[:COMPARE_CHARS], False)
    known = {line: True}

    def similar(other):
        if other not in known:
            if percent >= 100 or len(known) > COMPARE_LINES:
                return False
            matcher.set_seq1(other[:COMPARE_CHARS])
            need = percent / 100
            # The first two are quick upper bounds of the third.
            known[other] = matcher.real_quick_ratio() >= need \
                and matcher.quick_ratio() >= need and matcher.ratio() >= need
        return known[other]
    return similar


class Protection:
    """Mixin for the plugin class, next to BanEngine."""

    def _startProtection(self, irc):
        self._floodLock = threading.RLock()
        self._hits = {}       # what is counted -> deque of (time, value)
        self._lines = {}      # (network, channel) -> recent lines, for repeat
        self._offences = {}   # (network, channel, host) -> [forgotten at]
        self._handled = {}    # (network, channel, nick) -> ignored until
        self._split = {}      # (network, nick) -> when it split away
        self._words = {}      # pattern -> regex
        for channel, bucket in list(self.db['channels'].items()):
            if bucket.get('lock'):
                self._scheduleUnlock(bucket['lock'].get('network', irc.network),
                                     channel, bucket['lock']['until'])

    # -- Counting ------------------------------------------------------

    def _count(self, key, seconds, value=None):
        """Adds a hit for `key` and returns how many there were in the last
        `seconds`; given a value, how many different ones."""
        now = time.time()
        with self._floodLock:
            if len(self._hits) > 2000:
                for old in [k for k, d in self._hits.items()
                            if d[-1][0] < now - MEMORY]:
                    del self._hits[old]
            hits = self._hits.setdefault(key, collections.deque(maxlen=500))
            hits.append((now, value))
            while hits[0][0] < now - seconds:
                hits.popleft()
            return len(hits) if value is None else len({v for _, v in hits})

    def _flood(self, irc, channel, kind, nick, prefix, value=None):
        """Counts one event. Returns True if it made a flood that was acted
        on. Hosts are counted separately, so two people flooding in turns
        don't hide each other."""
        rule = self._floodRules(channel).get(kind)
        if not rule or self._isPaused(irc, channel, nick):
            return False
        host = prefix.rsplit('@', 1)[-1].lower()
        where = (irc.network, channel.lower(), kind)
        n = self._count(where + (host,), rule['seconds'], value)
        if n < rule['count']:
            return False
        reason = 'Flood: %d %s in %d seconds' % (n, FLOODS[kind][0], rule['seconds'])
        done = self._punish(irc, channel, nick, prefix, reason, rule,
                            FLOODS[kind][1], ops=kind in ('kick', 'deop'))
        if done:
            with self._floodLock:
                self._hits.pop(where + (host,), None)
        return done

    def _repeated(self, irc, channel, nick, prefix, line):
        """The repeat flood: counts the recent lines like this one, from the
        same host or, if it is long enough, from anybody."""
        rule = self._floodRules(channel).get('repeat')
        if not rule or not line:
            return False
        now = time.time()
        host = prefix.rsplit('@', 1)[-1].lower()
        similar = similarTo(line, self.registryValue('repeatSimilarity', channel))
        with self._floodLock:
            lines = self._lines.setdefault((irc.network, channel.lower()),
                                           collections.deque(maxlen=500))
            while lines and lines[0]['at'] < now - rule['seconds']:
                lines.popleft()
            lines.append({'at': now, 'host': host, 'line': line, 'own': True})
            shared = len(line) >= SHARED_LINE
            alike = [x for x in reversed(lines)
                     if (shared or x['host'] == host) and similar(x['line'])]
            own = sum(1 for x in alike if x['host'] == host and x['own'])
        n = max(own, len(alike) if shared else 0)
        if n < rule['count']:
            return False
        done = self._punish(
            irc, channel, nick, prefix, 'Flood: %d %s in %d seconds' % (
                n, FLOODS['repeat'][0], rule['seconds']), rule, FLOODS['repeat'][1])
        if done:
            # This host starts again from zero, but its lines still count for
            # the others: the next one to send this is in the same wave.
            with self._floodLock:
                for x in lines:
                    if x['host'] == host:
                        x['own'] = False
        return done

    def _floodRules(self, channel):
        return (self._get_channel_bucket(channel) or {}).get('flood') or {}

    # -- Punishing -----------------------------------------------------

    def _canAct(self, irc, channel):
        state = irc.state.channels.get(channel)
        return state is not None and \
            (state.isOp(irc.nick) or state.isHalfop(irc.nick))

    def _isPaused(self, irc, channel, nick):
        """True while someone just punished is given time to notice."""
        with self._floodLock:
            return time.time() < self._handled.get(
                (irc.network, channel.lower(), nick.lower()), 0)

    def _ladder(self, rule, steps):
        """The steps of a rule, or the default ones."""
        return rule.get('steps') or steps

    def _isProtected(self, irc, channel, nick, prefix, ops=False):
        """Exempt users and the bot's own channel ops are never punished;
        ops on IRC only for kick and deop floods (`ops`)."""
        if ircutils.strEqual(nick, irc.nick) or '@' not in prefix \
                or self._isExempt(channel, prefix) \
                or self._isBotTrusted(prefix, channel):
            return True
        state = irc.state.channels.get(channel)
        return not ops and state is not None and \
            (state.isOp(nick) or state.isHalfop(nick))

    def _punish(self, irc, channel, nick, prefix, reason, rule, steps,
                ops=False, gone=False):
        """Acts on an offence with the rule's own action, or the next of
        `steps`. `gone` is for someone who just left: only a ban makes sense
        then. Returns True if the offender has been dealt with."""
        if not self._canAct(irc, channel) \
                or self._isProtected(irc, channel, nick, prefix, ops):
            return False
        if not gone and self._isPaused(irc, channel, nick):
            return True
        now = time.time()
        who = (irc.network, channel.lower(), nick.lower())
        host = prefix.rsplit('@', 1)[-1].lower()
        steps = self._ladder(rule, steps)
        minutes = rule.get('minutes') or self.registryValue('banTimerExpiry', channel)
        with self._floodLock:
            if len(self._offences) > 2000:
                self._offences = {k: v for k, v in self._offences.items()
                                  if max(v) > now}
            past = [t for t in self._offences.get(who[:2] + (host,), ()) if t > now]
            action = steps[min(len(past), len(steps) - 1)]
            until = now + self.registryValue('offenceMemory', channel) * 60
            if action == 'ban':
                # Remembered from the end of the ban on, or whoever comes
                # back from a long one would be a first offender again.
                until += minutes * 60
                past = [until] * len(past)
            self._offences[who[:2] + (host,)] = past + [until]
            if not gone:
                self._handled = {k: t for k, t in self._handled.items() if t > now}
                self._handled[who] = now + (
                    self.registryValue('warnPause', channel)
                    if action == 'warn' else IN_FLIGHT)
        logger.info('ChanTools: %s in %s: %s (%s)', prefix, channel, action, reason)
        if action == 'ban':
            self._banOffender(irc, channel, nick, prefix, reason,
                              minutes, gone, ops)
        elif gone:
            return False
        elif action == 'warn':
            irc.queueMsg(ircmsgs.notice(nick, '%s: %s. Please stop, or you will '
                                        'be removed.' % (channel, reason)))
        else:
            irc.queueMsg(ircmsgs.kick(channel, nick, reason))
        return True

    def _banOffender(self, irc, channel, nick, prefix, reason, minutes, gone,
                     ops):
        mask = self._maskFromHostmask(prefix, self.registryValue('maskNumber', channel))
        exempt = lambda hm: self._isProtected(
            irc, channel, hm.split('!', 1)[0], hm, ops)
        # A host many people share (a web chat, a bouncer): just the one.
        if not mask or self._isSelfBan(irc, mask) \
                or self._tooBroad(irc, channel, mask, exempt):
            if not gone:
                irc.queueMsg(ircmsgs.kick(channel, nick, reason))
            return
        with self._db_lock:
            entry = (self._get_channel_bucket(channel) or {}) \
                .get('entries', {}).get(mask)
            stored = entry is not None and entry.get('expire_mode') != 'full'
        if stored:  # already banned for longer: put it back, don't replace it
            self._applyBan(irc, channel, mask, reason, exempt)
            self._rearm_irc_lift(irc, channel, mask, entry)
            return
        expire_at = time.time() + minutes * 60
        entry_id = self._internal_add(channel, mask, irc.nick, reason,
                                      is_bot_cmd=True, expire_at=expire_at,
                                      expire_mode='full')
        self._applyBan(irc, channel, mask, reason, exempt)
        self._unschedule('channel', channel, entry_id)
        self._schedule_expiry(irc.network, 'channel', channel, entry_id,
                              expire_at, 'full')

    # -- Locking a channel ---------------------------------------------

    def _lock(self, irc, channel, rule):
        """Closes the channel to a mass join, for a few minutes."""
        mode = self.registryValue('lockMode', channel)
        if not self._canAct(irc, channel):
            return
        minutes = rule.get('minutes') or 5
        with self._db_lock:
            bucket = self._ensure_channel_bucket(channel)
            # Locked already, by us or by the channel's own ops.
            if bucket.get('lock') or \
                    all(c in irc.state.channels[channel].modes for c in mode[1:]):
                return
            bucket['lock'] = {'mode': mode, 'until': time.time() + minutes * 60,
                              'network': irc.network}
            self._dbWrite()
        irc.queueMsg(ircmsgs.mode(channel, mode))
        irc.queueMsg(ircmsgs.privmsg(
            channel, 'Too many people joined at once, so the channel is locked '
            '(%s) for %d minute%s.' % (mode, minutes, '' if minutes == 1 else 's')))
        self._scheduleUnlock(irc.network, channel, bucket['lock']['until'])

    def _scheduleUnlock(self, network, channel, when):
        name = 'ChanTools:unlock:%s' % channel.lower()
        try:
            schedule.removeEvent(name)
        except KeyError:
            pass
        schedule.addEvent(self._unlock, max(when, time.time() + 1), name=name,
                          args=(network, channel))

    def _unlock(self, network, channel):
        """Lifts a lock that is over. Without ops it stays noted, and is
        lifted when the bot gets them."""
        irc = world.getIrc(network)
        with self._db_lock:
            bucket = self._get_channel_bucket(channel)
            lock = (bucket or {}).get('lock')
            if not lock or lock['until'] > time.time() + 1 or irc is None \
                    or lock.get('network', network) != network \
                    or not self._canAct(irc, channel):
                return
            del bucket['lock']
            self._dbWrite()
        irc.queueMsg(ircmsgs.mode(channel, '-' + lock['mode'][1:]))

    # -- Bad words -----------------------------------------------------

    def _findBadword(self, channel, text):
        """The (pattern, rule) of the first bad word in `text`, or None."""
        words = (self._get_channel_bucket(channel) or {}).get('badwords')
        if not words:
            return None
        text = plainText(text)
        with self._db_lock:
            items = list(words.items())
        for pattern, rule in items:
            regex = self._words.get(pattern)
            if regex is None:
                regex = self._words[pattern] = compileWord(pattern)
            if regex.search(text):
                return pattern, rule
        return None

    def _checkBadwords(self, irc, channel, nick, prefix, text, gone=False):
        found = self._findBadword(channel, text)
        if not found:
            return False
        pattern, rule = found
        done = self._punish(irc, channel, nick, prefix,
                            'That language is not allowed here', rule,
                            BADWORD_STEPS, gone=gone)
        if done:
            with self._db_lock:
                rule['hits'] = rule.get('hits', 0) + 1
                self._dbWrite()
        return done

    # -- What happens on IRC -------------------------------------------

    def _watchText(self, irc, msg):
        """A PRIVMSG or NOTICE."""
        channel, text = msg.args[0], msg.args[1]
        if channel not in irc.state.channels or '@' not in msg.prefix \
                or ircutils.strEqual(msg.nick, irc.nick) \
                or self._isPaused(irc, channel, msg.nick):
            return
        args = (irc, channel, msg.nick, msg.prefix)
        if text.startswith('\x01'):
            if not text.upper().startswith('\x01ACTION '):
                self._flood(irc, channel, 'ctcp', msg.nick, msg.prefix)
                return
            text = text[8:].rstrip('\x01')
        if self._checkBadwords(*args, text):
            return
        if self._flood(irc, channel, 'chan', msg.nick, msg.prefix):
            return
        self._repeated(irc, channel, msg.nick, msg.prefix, plainText(text))

    def _watchJoin(self, irc, channel, msg):
        with self._floodLock:
            self._handled.pop((irc.network, channel.lower(), msg.nick.lower()), None)
            back = self._split.pop((irc.network, msg.nick.lower()), 0)
        if time.time() - back < MEMORY:
            return  # a netsplit healing, not a flood
        self._flood(irc, channel, 'join', msg.nick, msg.prefix)
        rule = self._floodRules(channel).get('massjoin')
        if rule and not self._isExempt(channel, msg.prefix):
            n = self._count((irc.network, channel.lower(), 'massjoin'),
                            rule['seconds'], msg.host.lower())
            if n >= rule['count']:
                self._lock(irc, channel, rule)

    def _watchLeave(self, irc, channels, msg, text):
        for channel in channels:
            if text and self.registryValue('badwordsOnLeave', channel):
                self._checkBadwords(irc, channel, msg.nick, msg.prefix, text,
                                    gone=True)

    def _noteSplit(self, irc, msg, text):
        """True if this quit is part of a netsplit."""
        if not _SPLIT.match(text):
            return False
        now = time.time()
        with self._floodLock:
            self._split = {k: t for k, t in self._split.items()
                           if now - t < MEMORY}
            self._split[(irc.network, msg.nick.lower())] = now
        return True

    # -- Commands ------------------------------------------------------

    _ACTIONS = ('warn', 'kick', 'ban')

    def _takeSteps(self, irc, args):
        """Splits trailing punishment steps, 'warn,kick,ban [<time>]', off
        `args`. Returns ({} or {'steps':..., 'minutes':...}, the rest). The
        time is for the ban, so it is ignored if there is none."""
        minutes = self._parseTime(args[-1]) if len(args) > 1 else None
        for left, used in ((1, None), (2, minutes)):
            if len(args) < left or (left == 2 and not minutes):
                break
            steps = args[-left].lower().split(',')
            if [s for s in steps if s not in self._ACTIONS]:
                continue
            if 'ban' in steps[:-1]:
                irc.error('ban has to be the last step.', Raise=True)
            if len(steps) > 5:
                irc.error('At most 5 steps.', Raise=True)
            rule = {'steps': steps}
            if used and steps[-1] == 'ban':
                rule['minutes'] = used
            return rule, args[:-left]
        return {}, args

    def _stepsText(self, rule, steps, channel):
        """The steps, written the way they are set."""
        if 'lock' in steps:
            return 'lock ' + self._span((rule.get('minutes') or 5) * 60)
        steps = self._ladder(rule, steps)
        text = ','.join(steps)
        if steps[-1] == 'ban':
            text += ' ' + self._span(60 * (
                rule.get('minutes') or self.registryValue('banTimerExpiry', channel)))
        return text

    def cflood(self, irc, msg, args):
        """[<channel>] [<type> <count>:<seconds> [<steps> [<time>]]] | <type> off | preset <relaxed|normal|strict> | off
        Shows or sets the flood protection. Types: chan (lines), ctcp, join,
        nick, repeat (similar lines), kick and deop (by one op), massjoin
        (locks the channel; its step is lock <time>). <steps> is what happens
        the first time, the second and so on, such as warn,kick,ban; <time>
        is how long the ban lasts.
        """
        channel, _, rest = self._takeOptions(irc, args, ())
        channel = self._scope(irc, msg, channel, {})
        if not rest:
            irc.reply(self._floodText(irc, channel))
            return
        # "warn, kick" is fine too.
        rest = re.sub(r'\s*,\s*', ',', ' '.join(rest)).split()
        kind, rest = rest[0].lower(), rest[1:]
        if kind == 'off' and not rest:
            changes = dict.fromkeys(FLOODS)
        elif kind == 'preset' and len(rest) == 1:
            preset = PRESETS.get(rest[0].lower())
            if not preset:
                irc.error('The presets are %s.' % ', '.join(PRESETS), Raise=True)
            changes = {k: {'count': c, 'seconds': s} for k, (c, s) in preset.items()}
        elif kind in FLOODS and rest:
            changes = {kind: self._parseFlood(irc, kind, rest)}
        elif kind in FLOODS or kind == 'preset':
            raise callbacks.ArgumentError
        else:
            irc.error('The flood types are %s.' % ', '.join(FLOODS), Raise=True)
        with self._db_lock:
            rules = self._ensure_channel_bucket(channel).setdefault('flood', {})
            for k, rule in changes.items():
                if rule:
                    rules[k] = rule
                else:
                    rules.pop(k, None)
            self._dbWrite()
        irc.reply(self._floodText(irc, channel))

    def _parseFlood(self, irc, kind, args):
        if args[0].lower() in ('off', '0', '0:0') and len(args) == 1:
            return None
        m = re.fullmatch(r'(\d{1,3}):(\d{1,4})', args[0])
        if not m or not 2 <= int(m.group(1)) <= 500 \
                or not 1 <= int(m.group(2)) <= MEMORY:
            irc.error('Write the limit as <count>:<seconds>, such as 8:10 '
                      '(2 to 500, in 1 to %d seconds), or off.' % MEMORY, Raise=True)
        rest = args[1:]
        if kind == 'massjoin':
            rule = {}
            if rest and rest[0].lower() != 'lock':
                irc.error('massjoin locks the channel: massjoin %s lock 5m.' % args[0],
                          Raise=True)
            if len(rest) > 1 and self._parseTime(rest[1]):
                rule['minutes'] = self._parseTime(rest.pop(1))
            rest = rest[1:]
        else:
            rule, rest = self._takeSteps(irc, rest)
        if rest:
            raise callbacks.ArgumentError
        return dict(rule, count=int(m.group(1)), seconds=int(m.group(2)))

    def _floodText(self, irc, channel):
        rules = self._floodRules(channel)
        on = ['%s %d:%d (%s)' % (k, rules[k]['count'], rules[k]['seconds'],
                                 self._stepsText(rules[k], FLOODS[k][1], channel))
              for k in FLOODS if k in rules]
        off = [k for k in FLOODS if k not in rules]
        text = 'Flood protection in %s: %s.' % (channel, ', '.join(on) or 'off')
        if on and off:
            text += ' Off: %s.' % ', '.join(off)
        if not on:
            text += ' Turn it on with %scflood preset normal.' % \
                self._commandPrefix(irc)
        elif not self._canAct(irc, channel):
            text += " I'm not an op there, so I can't act on any of it."
        return text

    def cbadword(self, irc, msg, args):
        """[<channel>] add <pattern> [<steps> [<time>]] | del <pattern> | test <text>
        Manages the words that aren't allowed. darn only matches that word,
        *darn* also longer words with it inside; a phrase works too. <steps>
        and <time> are as in cflood, warn,kick,ban if not given. test shows
        what a text would match, without doing anything.
        """
        channel, _, rest = self._takeOptions(irc, args, (), 2)
        channel = self._scope(irc, msg, channel, {})
        what, rest = rest[0].lower(), rest[1:]
        if what == 'test':
            found = self._findBadword(channel, ' '.join(rest))
            self._tell(irc, channel, 'That matches %s (%s).' % (
                found[0], self._stepsText(found[1], BADWORD_STEPS, channel))
                if found else 'That matches nothing.')
        elif what == 'add':
            rule, rest = self._takeSteps(irc, rest)
            self._addBadword(irc, msg, channel, plainText(' '.join(rest)), rule)
        elif what == 'del':
            pattern = plainText(' '.join(rest))
            with self._db_lock:
                words = (self._get_channel_bucket(channel) or {}).get('badwords', {})
                if pattern not in words:
                    irc.error("That isn't on the list.", Raise=True)
                del words[pattern]
                self._dbWrite()
            irc.replySuccess()
        else:
            raise callbacks.ArgumentError

    def _addBadword(self, irc, msg, channel, pattern, rule):
        if not pattern:
            raise callbacks.ArgumentError
        letters = re.sub(r'[\W_]', '', pattern)
        if len(letters) < 2 or len(pattern) > 100 or pattern.count('*') > 6:
            irc.error('A pattern needs at least 2 letters or digits, and at most '
                      '6 wildcards and 100 characters.', Raise=True)
        with self._db_lock:
            words = self._ensure_channel_bucket(channel).setdefault('badwords', {})
            old = words.get(pattern, {})
            words[pattern] = dict(rule, adder=msg.nick, hits=old.get('hits', 0))
            self._dbWrite()
        irc.replySuccess()
        if len(letters) <= 3 and '*' in pattern:
            self._tell(irc, channel, '%s is short, so it may match innocent words. '
                       'Try some with %scbadword test <text>.' % (
                           pattern, self._commandPrefix(irc)))

    def cbadwords(self, irc, msg, args):
        """[<channel>] [--page <number>]
        Lists the words that aren't allowed, by notice, like cbans.
        """
        channel, opts, rest = self._takeOptions(irc, args, ('page',))
        if rest:
            raise callbacks.ArgumentError
        channel = self._scope(irc, msg, channel, opts)
        with self._db_lock:
            words = dict((self._get_channel_bucket(channel) or {})
                         .get('badwords', {}))
        if not words:
            self._tell(irc, channel, 'No bad words are set for %s.' % channel)
            return
        rows = [(w, self._stepsText(r, BADWORD_STEPS, channel), r.get('adder', ''),
                 r.get('hits', 0)) for w, r in sorted(words.items())]
        lines = ['%s (%s, %d hit%s)' % (w, a, h, '' if h == 1 else 's')
                 for w, a, _, h in rows]
        self._showList(
            irc, channel, len(rows), ' | '.join(lines),
            '%s has %d bad word%s' % (channel, len(rows), '' if len(rows) == 1 else 's'),
            lines, (('Pattern', 'Steps', 'Set by', 'Hits'),
                    [[w, a, by, (str(h), h)] for w, a, by, h in rows]),
            page=opts.get('page'),
            again=('cbadwords' + self._scopeArgs(msg, channel), ''))

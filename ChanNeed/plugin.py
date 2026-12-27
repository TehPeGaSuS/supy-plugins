###
# Copyright (c) 2026, TehPeGaSuS
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
#   * Redistributions of source code must retain the above copyright notice,
#     this list of conditions, and the following disclaimer.
#   * Redistributions in binary form must reproduce the above copyright notice,
#     this list of conditions, and the following disclaimer in the
#     documentation and/or other materials provided with the distribution.
#   * Neither the name of the author of this software nor the name of
#     contributors to this software may be used to endorse or promote products
#     derived from this software without specific prior written consent.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED.  IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

###

import secrets
import time

from supybot import callbacks, conf, ircmsgs, ircutils, schedule, world
from supybot.commands import *

# Why a join failed: the numeric, and what it's called here.
FAILED = {'471': 'limit', '473': 'invite', '474': 'unban', '475': 'key',
          # Nothing to ask for, only to try again: registered nicks only
          # (477, 515), TLS users only (489).
          '477': '', '515': '', '489': ''}
REASONS = {'limit': "it's full", 'invite': "it's invite-only", 'unban': "I'm banned",
           'key': 'it has a key', '': "it won't let me in"}
MODES = {'invite': 'i', 'limit': 'l', 'key': 'k'}
SETTLE = 5          # seconds after joining before looking at op and modes
ALIASES = ('CS', 'CHANSERV')
FIX_WITHIN = 300    # don't touch the mode if op only came later than this


class Tries:
    """How often something was tried lately, to space the attempts out."""

    def __init__(self):
        self.count = 0
        self.last = 0

    def delay(self, first, longest):
        return min(first * 2 ** max(self.count - 1, 0), longest)

    def wait(self, first, longest):
        """Seconds until the next attempt may be made."""
        since = time.time() - self.last
        if since > 2 * longest:
            self.count = 0
        return max(0, self.delay(first, longest) - since) if self.count else 0

    def add(self):
        self.count = min(self.count + 1, 30)
        self.last = time.time()


def rawMsg(line):
    """The IrcMsg for a raw line. Limnoria may rewrite `CS OP #chan` as
    `CS OP :#chan`, and some servers would hand ChanServ that colon, so what
    follows CS goes as a single argument: `CS :OP #chan`."""
    msg = ircmsgs.IrcMsg(line)
    if msg.command.upper() in ALIASES and len(msg.args) > 1:
        return ircmsgs.IrcMsg(command=msg.command, args=(' '.join(msg.args),))
    return msg


class ChanNeed(callbacks.Plugin):
    """Keeps trying to get into the bot's channels when a join fails, and can
    ask services for an unban, an invite or op (see the ask settings)."""
    threaded = False

    def __init__(self, irc):
        super().__init__(irc)
        self._events = {}   # name -> when
        self._joins = {}    # (network, channel) -> Tries, kept after getting in
        self._ops = {}      # the same for op requests
        self._out = {}      # (network, channel) -> why we aren't in
        self._quick = set()  # channels whose last JOIN followed a request
        self._fix = {}      # (network, channel) -> (why, until)
        self._chanserv = set()  # networks that have CHANSERV but not CS
        self._asked = {}    # network -> last line sent to services
        # Loaded or reloaded while connected: pick up where things are.
        for net in world.ircs:
            if net.afterConnect:
                self._lookAround(net)

    def die(self):
        for name in list(self._events):
            self._unschedule(name)
        super().die()

    # -----------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------

    def _key(self, irc, channel):
        return (irc.network, ircutils.toLower(channel))

    def _schedule(self, kind, key, delay, f, *args):
        """Runs f(irc, channel, *args) later, replacing the same kind of
        event for the channel."""
        name = ('ChanNeed', kind) + key
        self._unschedule(name)

        def run():
            self._events.pop(name, None)
            irc = world.getIrc(key[0])
            if irc is not None and irc.afterConnect:
                f(irc, key[1], *args)
        self._events[name] = time.time() + delay
        schedule.addEvent(run, self._events[name], name)

    def _unschedule(self, name):
        if self._events.pop(name, None) is not None:
            try:
                schedule.removeEvent(name)
            except KeyError:
                pass

    def _intervals(self, irc):
        return (self.registryValue('retryInterval', network=irc.network),
                self.registryValue('retryMaxInterval', network=irc.network))

    def _enabled(self, irc, channel):
        return self.registryValue('enabled', channel, irc.network)

    def _wanted(self, irc, channel):
        """Whether to get into the channel: we're enabled there, and it's in
        the bot's list (`part` removes it)."""
        return self._enabled(irc, channel) and \
            channel in conf.supybot.networks.get(irc.network).channels()

    def _opped(self, irc, channel):
        return irc.nick in irc.state.channels[channel].ops

    def _servicesAsks(self, irc, why):
        """Whether Limnoria's Services plugin already makes this request."""
        cb = irc.getCallback('Services')
        return (why in ('unban', 'invite') and cb is not None and not cb.disabled(irc)
                and bool(cb.registryValue('ChanServ', network=irc.network)))

    def _ask(self, irc, channel, why):
        """Asks services for what we need; returns whether anyone did."""
        setting = conf.supybot.plugins.ChanNeed.commands.get(why)
        line = self.registryValue('commands.' + why, network=irc.network).strip()
        # With a command of its own, the network's services aren't the ones
        # the Services plugin would talk to.
        if self._servicesAsks(irc, why) and line == setting._default:
            return True
        if not line or not self.registryValue('ask.' + why, channel, irc.network):
            return False
        host = irc.prefix.rpartition('@')[2]
        for name, value in (('%channel%', channel), ('%nick%', irc.nick), ('%host%', host)):
            line = line.replace(name, value)
        if irc.network in self._chanserv and line.upper().startswith('CS '):
            line = 'CHANSERV' + line[2:]
        try:
            msg = rawMsg(line)
        except Exception:
            self.log.warning('commands.%s on %s is not a valid IRC line: %r', why, irc.network, line)
            return False
        self.log.info('Asking services on %s: %s', irc.network, line)
        self._asked[irc.network] = line
        irc.queueMsg(msg)
        return True

    def do421(self, irc, msg):
        """Unknown command: some networks have CHANSERV but not CS."""
        line = self._asked.get(irc.network, '')
        command = line.split(' ')[0]
        if not command or len(msg.args) < 2 or msg.args[1].upper() != command.upper():
            return
        del self._asked[irc.network]
        if command.upper() == 'CS':
            self._chanserv.add(irc.network)
            line = 'CHANSERV' + line[2:]
            self._asked[irc.network] = line
            irc.queueMsg(rawMsg(line))
        else:
            self.log.warning('%s has no %s command: set plugins.ChanNeed.commands.* for this network.',
                             irc.network, command)

    # -----------------------------------------------------------------
    # Getting in
    # -----------------------------------------------------------------

    def _joinFailed(self, irc, msg):
        channel = msg.args[1]
        if not irc.isChannel(channel) or channel in irc.state.channels:
            return
        key = self._key(irc, channel)
        if not self._wanted(irc, channel):
            self._forget(key)
            return
        why = FAILED[msg.command]
        self._out[key] = why
        tries = self._joins.setdefault(key, Tries())
        wait = tries.wait(*self._intervals(irc))
        afterAsking = key in self._quick
        self._quick.discard(key)
        if not afterAsking and not wait:
            tries.add()
            wait = tries.delay(*self._intervals(irc))
            if why and self._ask(irc, channel, why):
                self._schedule('join', key, self.registryValue('joinDelay', network=irc.network),
                               self._join, True)
                return
        self._joinIn(irc, key, wait)

    do471 = do473 = do474 = do475 = do477 = do515 = do489 = _joinFailed

    def _joinIn(self, irc, key, wait):
        if self.registryValue('retry', key[1], irc.network):
            self._schedule('join', key, wait, self._join)

    def _join(self, irc, channel, afterAsking=False):
        key = self._key(irc, channel)
        if channel in irc.state.channels or not self._wanted(irc, channel):
            self._forget(key)
            return
        if afterAsking:
            self._quick.add(key)
        else:
            self._quick.discard(key)
        # In case the server never answers; a refusal sets its own time.
        self._joinIn(irc, key, self._intervals(irc)[1])
        irc.queueMsg(conf.supybot.networks.get(irc.network).channels.join(channel))

    def _forget(self, key):
        self._unschedule(('ChanNeed', 'join') + key)
        self._out.pop(key, None)
        self._quick.discard(key)

    def doJoin(self, irc, msg):
        if not ircutils.strEqual(msg.nick, irc.nick):
            return
        channel = msg.args[0]
        key = self._key(irc, channel)
        why = self._out.get(key)
        if why in MODES and key in self._quick:
            self._fix[key] = (why, time.time() + FIX_WITHIN)
        self._forget(key)
        self._schedule('settle', key, SETTLE, self._settle)

    def _settle(self, irc, channel):
        """A few seconds after joining, once ChanServ had time to op us."""
        if channel in irc.state.channels:
            if self._opped(irc, channel):
                self._fixMode(irc, channel)
            else:
                self._needOp(irc, channel)

    def _fixMode(self, irc, channel):
        """Deals with the mode that kept us out."""
        why, until = self._fix.pop(self._key(irc, channel), (None, 0))
        if not self._enabled(irc, channel):
            return
        modes = irc.state.channels[channel].modes
        if time.time() > until or MODES[why] not in modes:
            return
        action = self.registryValue('after' + why.capitalize(), channel, irc.network)
        if action == 'leave':
            return
        changes = []
        if why == 'invite':
            changes.append(('-i',))
        elif why == 'limit':
            limit = len(irc.state.channels[channel].users) + \
                self.registryValue('newLimit', channel, irc.network)
            if action == 'remove':
                changes.append(('-l',))
            elif limit > int(modes['l'] or 0):
                changes.append(('+l', str(limit)))
            else:
                return  # raised meanwhile
        else:
            changes.append(('-k', modes['k'] or '*'))
            if action == 'replace':
                new = self.registryValue('newKey', channel, irc.network) or secrets.token_hex(5)
                changes.append(('+k', new))
                conf.supybot.networks.get(irc.network).channels.key.get(channel).setValue(new)
        self.log.info('Rejoined %s on %s: %s the +%s.', channel, irc.network, action, MODES[why])
        for change in changes:
            irc.queueMsg(ircmsgs.mode(channel, change))

    # -----------------------------------------------------------------
    # Op
    # -----------------------------------------------------------------

    def _needOp(self, irc, channel):
        """Asks for op, now or when enough time has passed, until we get it."""
        if channel not in irc.state.channels or self._opped(irc, channel) \
                or not self._enabled(irc, channel) \
                or not self.registryValue('ask.op', channel, irc.network):
            return
        key = self._key(irc, channel)
        tries = self._ops.setdefault(key, Tries())
        wait = tries.wait(*self._intervals(irc))
        if not wait:
            if not self._ask(irc, channel, 'op'):
                return
            tries.add()
            wait = tries.delay(*self._intervals(irc))
        self._schedule('op', key, wait, self._needOp)

    def doMode(self, irc, msg):
        channel = msg.args[0]
        if channel not in irc.state.channels or \
                not [a for a in msg.args[2:] if ircutils.strEqual(a, irc.nick)]:
            return
        key = self._key(irc, channel)
        if self._opped(irc, channel):
            self._unschedule(('ChanNeed', 'op') + key)
            # Right after joining, the channel's modes aren't known yet.
            if ('ChanNeed', 'settle') + key not in self._events:
                self._fixMode(irc, channel)
        elif '-' in msg.args[1] and not ircutils.strEqual(msg.nick, irc.nick):
            self._needOp(irc, channel)

    # -----------------------------------------------------------------
    # Connection
    # -----------------------------------------------------------------

    def do001(self, irc, msg):
        """New connection: nothing we knew still holds."""
        for name in [n for n in self._events if n[2] == irc.network]:
            self._unschedule(name)
        for store in (self._joins, self._ops, self._out, self._fix):
            for key in [k for k in store if k[0] == irc.network]:
                del store[key]
        self._quick = {k for k in self._quick if k[0] != irc.network}
        self._chanserv.discard(irc.network)
        self._asked.pop(irc.network, None)

    def _lookAround(self, irc):
        delay = self.registryValue('joinDelay', network=irc.network)
        for channel in list(irc.state.channels):
            self._schedule('settle', self._key(irc, channel), delay, self._settle)
        for channel in conf.supybot.networks.get(irc.network).channels():
            if channel in irc.state.channels or not self._enabled(irc, channel):
                continue
            # Kicked, and told not to come back by itself?
            if conf.get(conf.supybot.plugins.Channel.alwaysRejoin, channel, irc.network):
                self._joinIn(irc, self._key(irc, channel), delay)

    # -----------------------------------------------------------------
    # Commands
    # -----------------------------------------------------------------

    def status(self, irc, msg, args):
        """takes no arguments

        Lists the channels the bot is trying to get into, or to be opped in,
        on this network."""
        out = []
        for name, when in sorted(self._events.items()):
            _, kind, network, channel = name
            if network != irc.network or kind == 'settle':
                continue
            what = "no op" if kind == 'op' else "can't join: " + REASONS[self._out.get(name[2:], '')]
            out.append('%s (%s; next try in %ds)' % (channel, what, max(0, when - time.time())))
        irc.reply(' | '.join(out) or "I'm not waiting for anything.", private=True)
    status = wrap(status, ['admin'])

    def retry(self, irc, msg, args, channel):
        """[<channel>]

        Tries again right now to get into <channel> or, if the bot is there
        without op, asks services for it."""
        if not self._enabled(irc, channel):
            irc.error("I'm not enabled in %s. To turn me on: config channel %s plugins.ChanNeed.enabled on"
                      % (channel, channel), Raise=True)
        key = self._key(irc, channel)
        if channel not in irc.state.channels:
            if not self._wanted(irc, channel):
                irc.error("%s isn't in my channel list. Use: join %s" % (channel, channel), Raise=True)
            self._joins.pop(key, None)
            self._join(irc, channel)
        elif self._opped(irc, channel):
            irc.error("I'm already in %s, with op." % channel, Raise=True)
        elif not self.registryValue('ask.op', channel, irc.network):
            irc.error("I'm in %s without op, and asking for it is off. To turn it on: "
                      "config channel %s plugins.ChanNeed.ask.op on" % (channel, channel), Raise=True)
        else:
            self._ops.pop(key, None)
            self._needOp(irc, channel)
        irc.replySuccess()
    retry = wrap(retry, [('checkChannelCapability', 'op'), 'channel'])


Class = ChanNeed


# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:

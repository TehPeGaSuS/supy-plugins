###
# Copyright (c) 2022, Mike Oxlong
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

import json
import os
import sys
import threading
import time

from supybot.test import *
import supybot.callbacks as callbacks
import supybot.ircdb as ircdb
import supybot.ircmsgs as ircmsgs
import supybot.registry as registry
import supybot.schedule as schedule


class ChanToolsTestCase(ChannelPluginTestCase):
    plugins = ('ChanTools', 'User')

    def setUp(self):
        super().setUp()
        conf.supybot.plugins.ChanTools.enabled.setValue(True)
        # Off by default; most tests exercise the network list, so turn it on.
        conf.supybot.plugins.ChanTools.enforceGlobal.setValue(True)
        # Some tests switch it off per channel; don't let that leak into
        # the tests that run after them.
        conf.supybot.plugins.ChanTools.enforceGlobal.get(self.channel).setValue(True)
        # A real JOIN (not just addUser) is needed so irc.state.nickToHostmask
        # can resolve 'foo' the way _createMask does.
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='foo!foouser@foo.host'))
        # Register 'test' (self.nick/self.prefix) with op + admin so every
        # command in the plugin is reachable from these tests.
        self.irc.feedMsg(ircmsgs.privmsg(self.irc.nick, 'register %s pass' %
                                          self.nick, prefix=self.prefix))
        m = self.irc.takeMsg()
        assert m is not None and 'Error' not in m.args[1], \
            'Registration failed: %r' % (m,)
        u = ircdb.users.getUser(ircdb.users.getUserId(self.nick))
        u.addCapability('%s.op' % self.channel)
        u.addCapability('admin')
        ircdb.users.setUser(u)

    def _cb(self):
        return self.irc.getCallback('ChanTools')

    def _waitForCommands(self):
        """A command's messages come from its own thread, so let that finish
        before collecting them."""
        for t in threading.enumerate():
            if isinstance(t, callbacks.CommandThread):
                t.join(5)

    def _drain(self):
        """add/timer/net add/net timer/clear queue a ban and/or kick message
        in addition to the actual reply; assertNotError/assertRegexp etc. only
        pop one message off the front of the queue, so leftover side-effect
        messages must be drained before the next assertion or it'll pick up
        a stale one instead of the next command's real reply."""
        self._waitForCommands()
        while self.irc.takeMsg() is not None:
            pass

    def testBanmasksMatchEggdrop(self):
        # Types 3, 4, 8, 9 used to read "*.phost" instead of "*.host": since
        # "phost" contains "host" as a substring, _createMask's naive
        # .replace("host", host) turned "*.phost" into "*.p<realhost>",
        # gluing a stray "p" onto the real host (the bug the README used to
        # warn about).
        cb = self._cb()
        irc = self.irc
        # foo's hostmask (from setUp) is 'foo!foouser@foo.host'.
        for num in (3, 4, 8, 9):
            mask = cb._createMask(irc, 'foo', num)
            expectSuffix = '*.foo.host'
            self.assertTrue(mask.endswith(expectSuffix),
                             'type %d produced %r, expected it to end with %r '
                             '(a stray "p" means the *.phost typo is back)' %
                             (num, mask, expectSuffix))

    def testAddListDeleteStableIds(self):
        self.assertNotError('chantools add foo somereason')
        self._drain()
        self.assertRegexp('chantools list', r'\[1\].*somereason')
        self.assertNotError('chantools add bar!bar@bar.host anotherreason')
        self._drain()
        self.assertRegexp('chantools list', r'\[2\].*anotherreason')
        # Deleting by stable ID must remove the right entry regardless of
        # dict/positional ordering.
        self.assertNotError('chantools delete 1')
        self.assertNotRegexp('chantools list', r'\[1\]')
        self.assertRegexp('chantools list', r'\[2\].*anotherreason')

    def testReasonAndExtend(self):
        self.assertNotError('chantools add foo original')
        self._drain()
        self.assertNotError('chantools reason 1 updated reason')
        self.assertRegexp('chantools list', 'updated reason')
        self.assertNotError('chantools extend 1 5')
        cb = self._cb()
        bucket = cb.db['channels'][self.channel.lower()]
        self.assertTrue(any(e.get('expire_at') for e in bucket['entries'].values()),
                         'extend should have set expire_at on the entry.')

    def testSearch(self):
        self.assertNotError('chantools add foo needle-reason')
        self._drain()
        self.assertRegexp('chantools search needle', 'needle-reason')
        self.assertResponse('chantools search doesnotexist',
                             'No matching entries found.')

    def testClearRequiresConfirm(self):
        self.assertNotError('chantools add foo x')
        self._drain()
        self.assertError('chantools clear %s' % self.channel)
        self.assertNotError('chantools clear %s confirm' % self.channel)
        self._drain()
        self.assertResponse('chantools list', 'List is empty.')

    def testChannelExempt(self):
        self.assertNotError('chantools exempt add foo!*@*')
        self.assertError('chantools add foo shouldnotwork')
        self.assertNotError('chantools exempt remove foo!*@*')
        self.assertNotError('chantools add foo worksnow')
        self._drain()

    def testNetAddEnforcesAcrossChannel(self):
        self.assertNotError('chantools net add foo netreason')
        self._drain()
        self.assertRegexp('chantools net list', r'\[1\].*netreason')
        # foo should have been banned & kicked in self.channel.
        self.assertNotError('chantools net delete 1')
        self._drain()
        self.assertResponse('chantools net list', 'Network blacklist is empty.')

    def _exempt(self, cmd, *args):
        self.assertNotError('chantools exempt %s %s' % (cmd, ' '.join(args)))
        self._drain()

    def testExemptLabelsGroupSeveralMasks(self):
        for args in (('add', 'Mimi', '*!*@a.host'), ('add', 'Mimi', '*!*@b.host'),
                     ('add', 'Bob', 'bob!*@*'), ('add', '*!*@loose.host')):
            self._exempt(*args)
        self.assertResponse(
            'chantools exempt list',
            'Mimi: *!*@a.host, *!*@b.host | Bob: bob!*@* | *!*@loose.host')
        # Names are case-insensitive and shown as first filed.
        self.assertResponse('chantools exempt list mimi',
                            'Mimi: *!*@a.host, *!*@b.host')
        self.assertError('chantools exempt list nobody')

    def testExemptAddAppendsAndRelabels(self):
        self._exempt('add', 'Mimi', '*!*@a.host')
        self._exempt('add', 'Mimi', '*!*@b.host')    # appended, not replaced
        self._exempt('add', '*!*@c.host')             # bare mask still works
        self._exempt('add', 'Mimi', '*!*@c.host')     # ...and can be filed later
        self.assertResponse('chantools exempt list',
                            'Mimi: *!*@a.host, *!*@b.host, *!*@c.host')

    def testExemptRemoveByMaskNameOrBoth(self):
        for args in (('Mimi', '*!*@a.host'), ('Mimi', '*!*@b.host'),
                     ('Mimi', '*!*@c.host'), ('Bob', 'bob!*@*')):
            self._exempt('add', *args)
        self._exempt('remove', 'Mimi', '*!*@a.host')     # one mask of a name
        self.assertResponse('chantools exempt list mimi',
                            'Mimi: *!*@b.host, *!*@c.host')
        self._exempt('remove', '*!*@b.host')              # a bare mask
        self.assertResponse('chantools exempt list mimi', 'Mimi: *!*@c.host')
        self._exempt('remove', 'MIMI')                    # everything under a name
        self.assertResponse('chantools exempt list', 'Bob: bob!*@*')
        self.assertError('chantools exempt remove Mimi')
        self.assertError('chantools exempt remove Bob *!*@nope')

    def testExemptRejectsBadInput(self):
        self.assertError('chantools exempt add notamask')
        self.assertError('chantools exempt add Mimi notamask')
        self.assertError('chantools exempt add *!*@a.host *!*@b.host')  # mask as name
        self.assertError('chantools exempt add Caf\u00e9 *!*@a.host')
        self.assertError('chantools exempt add Mimi *!*@h\u00f6st.example')

    def _withFakePaste(self, fn):
        """Runs fn with maxInlineEntries=2 and a captured fake paste upload;
        returns the list of (channel, content) uploads."""
        cb = self._cb()
        uploads = []
        cb._createPastebin = lambda channel, content: (
            uploads.append((channel, content)) or 'https://paste.example/abc')
        conf.supybot.plugins.ChanTools.maxInlineEntries.setValue(2)
        try:
            fn()
        finally:
            conf.supybot.plugins.ChanTools.maxInlineEntries.setValue(5)
            del cb._createPastebin
        return uploads

    def testLongExemptListGoesToThePasteService(self):
        for args in (('Mimi', '*!*@a.host'), ('Mimi', '*!*@b.host'),
                     ('Bob', 'bob!*@*'), ('*!*@loose.host',)):
            self._exempt('add', *args)
        def run():
            self.assertRegexp('chantools exempt list',
                              r'has 4 exempt masks\. Full list: https://paste\.example/abc')
            # a single name's masks fit inline again
            self.assertResponse('chantools exempt list mimi',
                                'Mimi: *!*@a.host, *!*@b.host')
        uploads = self._withFakePaste(run)
        self.assertEqual(len(uploads), 1)
        channel, text = uploads[0]
        self.assertEqual(channel, self.channel)
        self.assertTrue('Mimi:\n  *!*@a.host\n  *!*@b.host\n' in text)
        self.assertTrue('(no name):\n  *!*@loose.host\n' in text)

    def testShortExemptListStaysInline(self):
        self._exempt('add', 'Mimi', '*!*@a.host')
        self._exempt('add', 'Bob', 'bob!*@*')
        uploads = self._withFakePaste(lambda: self.assertResponse(
            'chantools exempt list', 'Mimi: *!*@a.host | Bob: bob!*@*'))
        self.assertEqual(uploads, [])

    def testLongNetExemptListGoesToThePasteService(self):
        for args in ('Mimi *!*@a.host', 'Mimi *!*@b.host', 'Bob bob!*@*'):
            self.assertNotError('chantools net exemptadd %s' % args)
            self._drain()
        uploads = self._withFakePaste(lambda: self.assertRegexp(
            'chantools net exemptlist', r'has 3 exempt masks.*paste\.example'))
        self.assertEqual(len(uploads), 1)
        self.assertEqual(uploads[0][0], None)
        self.assertTrue('The network list has 3 exempt masks' in uploads[0][1])

    def testLabelledExemptStillProtects(self):
        self._exempt('add', 'Foo', 'foo!*@*')
        self.assertError('chantools add foo shouldnotwork')

    def testExemptWorksOnAnOldDatabaseWithoutNames(self):
        bucket = self._cb()._ensure_channel_bucket(self.channel)
        bucket['exempt'] = ['old!*@*']
        bucket.pop('exempt_names', None)
        self.assertResponse('chantools exempt list', 'old!*@*')
        self._exempt('add', 'Mimi', '*!*@a.host')
        self.assertResponse('chantools exempt list', 'Mimi: *!*@a.host | old!*@*')
        self._exempt('remove', 'old!*@*')
        self.assertResponse('chantools exempt list', 'Mimi: *!*@a.host')

    def testNetExemptLabels(self):
        for args in ('Mimi *!*@a.host', 'Mimi *!*@b.host', 'Bob bob!*@*'):
            self.assertNotError('chantools net exemptadd %s' % args)
            self._drain()
        self.assertResponse('chantools net exemptlist',
                            'Mimi: *!*@a.host, *!*@b.host | Bob: bob!*@*')
        self.assertNotError('chantools net exemptremove Mimi *!*@a.host')
        self._drain()
        self.assertNotError('chantools net exemptremove bob')
        self._drain()
        self.assertResponse('chantools net exemptlist', 'Mimi: *!*@b.host')
        self.assertError('chantools net exemptlist nobody')

    def testEnforceGlobalIsOffByDefault(self):
        self.assertFalse(conf.supybot.plugins.ChanTools.enforceGlobal._default)

    def testNetBlacklistIgnoredWhereEnforceGlobalIsOff(self):
        self.assertNotError('chantools net add bar!bar@bar.host netreason')
        self._drain()
        conf.supybot.plugins.ChanTools.enforceGlobal.get(self.channel).setValue(False)
        try:
            self.irc.feedMsg(ircmsgs.join(self.channel, prefix='bar!bar@bar.host'))
            self.assertEqual(self._takeAll(), [],
                              'A channel with enforceGlobal off must ignore the net list.')
            self.irc.feedMsg(ircmsgs.nick('barbar', prefix='bar!bar@bar.host'))
            self.assertEqual(self._takeAll(), [])
            msgs = self._takeAll(self.assertNotError(
                'chantools net add foo!*@* netreason2'))
            self.assertEqual(self._kicked(msgs), [],
                              '`net add` must not ban or kick where it is off.')
        finally:
            conf.supybot.plugins.ChanTools.enforceGlobal.get(self.channel).setValue(True)

    def _joinOtherChannel(self, name='#other'):
        self.irc.feedMsg(ircmsgs.join(name, prefix=self.irc.prefix))
        self._drain()
        return name

    def _replyTo(self, command):
        """The text the bot answered with. A net add queues its MODE/KICK
        before replying, so assertRegexp would see those first."""
        msgs = self._takeAll(self.assertNotError(command))
        replies = [m.args[1] for m in msgs if m.command in ('PRIVMSG', 'NOTICE')]
        self.assertTrue(replies, 'No reply to %r' % command)
        return replies[-1]

    def testNetAddReportsTheChannelsItReached(self):
        other = self._joinOtherChannel()
        conf.supybot.plugins.ChanTools.enforceGlobal.get(other).setValue(False)
        self.assertRegex(
            self._replyTo('chantools net add foo r1'),
            r'Added to the network blacklist\. I\'m not op in any channel, so it '
            r'won\'t be applied anywhere\.$')
        self.assertNotError('chantools net delete 1')
        self._drain()
        self._botIsOpped()
        self.assertRegex(
            self._replyTo('chantools net timer foo 5 r2'),
            r'for 5 minutes\. Banned in #test\.$')

    def testNetAddSaysWhenNoChannelEnforcesIt(self):
        other = self._joinOtherChannel()
        for chan in (self.channel, other):
            conf.supybot.plugins.ChanTools.enforceGlobal.get(chan).setValue(False)
        self.assertRegex(
            self._replyTo('chantools net add foo r1'),
            r'Not enforced anywhere yet: enforceGlobal is off in 2 channels\.')

    def testNetReachTextSeparatesChannelsWithoutOp(self):
        text = self._cb()._netReachText(
            [('#a', True), ('#c', False), ('#d', True), ('#e', False)], ['#f'])
        self.assertEqual(
            text, "Banned in #a, #d. I'm not op in #c, #e, so it won't be applied there.")
        self.assertEqual(
            self._cb()._netReachText([('#c', False), ('#e', False)], []),
            "I'm not op in any channel, so it won't be applied anywhere.")
        self.assertEqual(self._cb()._netReachText([], []),
                         "Not enforced anywhere yet.")

    def testNetReachTextCapsALongChannelList(self):
        cb = self._cb()
        text = cb._netReachText([('#c%d' % i, True) for i in range(11)], [])
        self.assertEqual(text, 'Banned in #c0, #c1, #c2, #c3, #c4, #c5, #c6, #c7 and 3 more.')

    def testNetExempt(self):
        self.assertNotError('chantools net exemptadd foo!*@*')
        self.assertError('chantools net add foo nope')
        self.assertNotError('chantools net exemptremove foo!*@*')
        self.assertNotError('chantools net add foo yesnow')
        self._drain()

    def testDoJoinBansNetBlacklistedUser(self):
        self.assertNotError('chantools net add bar!bar@bar.host joinreason')
        self._drain()
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='bar!bar@bar.host'))
        m = self.irc.takeMsg()
        self.assertFalse(m is None, 'Expected a ban for the net-blacklisted joiner.')
        self.assertEqual(m.command, 'MODE')
        m2 = self.irc.takeMsg()
        self.assertFalse(m2 is None, 'Expected a kick for the net-blacklisted joiner.')
        self.assertEqual(m2.command, 'KICK')

    def testDoModeTracksManualBan(self):
        # Must come from someone other than the bot itself (irc.nick == 'test'
        # == self.nick), or doMode's self-action guard drops the message.
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@manual.host'),
                                       prefix='anop!op@op.host'))
        bucket = self._cb().db['channels'][self.channel.lower()]
        self.assertTrue('*!*@manual.host' in bucket['entries'])
        self.assertEqual(bucket['entries']['*!*@manual.host']['reason'], '*manual ban')

    def _manualBan(self, how, mask='*!*@manual.host'):
        with conf.supybot.plugins.ChanTools.manualBans.context(how):
            self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', mask),
                                           prefix='anop!op@op.host'))
        return self._cb().db['channels'][self.channel.lower()]['entries'][mask]

    def testManualBansForgetLiftsAndDrops(self):
        e = self._manualBan('forget')
        self.assertEqual(e['expire_mode'], 'full')
        self.assertFalse(e['is_bot_cmd'])

    def testManualBansRememberKeepsTheEntryLikeAdd(self):
        e = self._manualBan('remember')
        self.assertEqual(e['expire_mode'], 'irc_only')
        self.assertTrue(e['is_bot_cmd'])
        self.assertRegexp('chantools list', r'\[manual\]')
        # An op's -b only lifts it; it's still listed and returns on join.
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('-b', '*!*@manual.host'),
                                       prefix='anop!op@op.host'))
        bucket = self._cb().db['channels'][self.channel.lower()]
        self.assertTrue(bucket['entries']['*!*@manual.host']['lifted'])
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='x!y@manual.host'))
        msgs = self._takeAll()
        self.assertEqual(self._kicked(msgs), ['x'])

    def testManualBansKeepNeverLifts(self):
        e = self._manualBan('keep')
        self.assertIsNone(e['expire_at'])
        self.assertIsNone(e['expire_mode'])
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('-b', '*!*@manual.host'),
                                       prefix='anop!op@op.host'))
        bucket = self._cb().db['channels'][self.channel.lower()]
        self.assertNotIn('*!*@manual.host', bucket['entries'])

    def testManualBansRejectsUnknownMode(self):
        self.assertRaises(registry.InvalidRegistryValue,
                          conf.supybot.plugins.ChanTools.manualBans.set, 'sometimes')

    def testDeletedNumbersAreReused(self):
        for n in 'abc':
            self.assertNotError('chantools add *!*@%s.host' % n)
            self._drain()
        self.assertNotError('chantools delete 2')
        self._drain()
        for n in 'de':
            self.assertNotError('chantools add *!*@%s.host' % n)
            self._drain()
        entries = self._cb().db['channels'][self.channel.lower()]['entries']
        self.assertEqual({m[4]: e['id'] for m, e in entries.items()},
                         {'a': 1, 'c': 3, 'd': 2, 'e': 4})
        self.assertNotError('chantools delete 2')
        self._drain()
        self.assertEqual({m[4] for m in entries}, {'a', 'c', 'e'})

    def testReaddingAMaskReplacesItsTimer(self):
        cb, mask = self._cb(), '*!*@again.host'
        self.assertNotError('chantools timer %s 5' % mask)
        self._drain()
        self.assertNotError('chantools add %s' % mask)
        self._drain()
        entry = cb.db['channels'][self.channel.lower()]['entries'][mask]
        name = cb._event_name('channel', self.channel, entry['id'])
        when = [e[0] for e in schedule.schedule.schedule if e[1] == name]
        self.assertEqual(when, [entry['expire_at']])
        self.assertEqual(entry['expire_mode'], 'irc_only')

    def testNetAddAfterNetTimerIsPermanent(self):
        cb, mask = self._cb(), '*!*@again.host'
        self.assertNotError('chantools net timer %s 5' % mask)
        self._drain()
        name = cb._event_name('net', None, cb.db['net']['entries'][mask]['id'])
        self.assertIn(name, schedule.schedule.events)
        self.assertNotError('chantools net add %s' % mask)
        self._drain()
        self.assertIsNone(cb.db['net']['entries'][mask]['expire_at'])
        self.assertNotIn(name, schedule.schedule.events)

    def testPasteIsSentAsTextOrFile(self):
        import io
        import urllib.request
        sent = []
        def urlopen(req, timeout=None):
            sent.append(req.data.decode('utf-8'))
            self.assertEqual(req.get_header('User-agent'), 'Limnoria')
            return io.BytesIO(b'https://paste.example/x')
        real, urllib.request.urlopen = urllib.request.urlopen, urlopen
        group = conf.supybot.plugins.ChanTools
        try:
            url = self._cb()._createPastebin(self.channel, 'caf\u00e9')
            with group.pastebinField.context('file'), group.pastebinExtra.context(''):
                self._cb()._createPastebin(self.channel, 'caf\u00e9')
        finally:
            urllib.request.urlopen = real
        self.assertEqual(url, 'https://paste.example/x')
        text, file = sent
        self.assertIn('name="expiry_days"\r\n\r\n1\r\n--', text)
        self.assertIn('name="content"\r\n\r\ncaf\u00e9\r\n--', text)
        self.assertNotIn('filename', text)
        self.assertIn('name="file"; filename="banlist.txt"', file)
        self.assertNotIn('expiry_days', file)

    def testSeveralBansInOneModeLine(self):
        def mode(*args):
            self.irc.feedMsg(ircmsgs.mode(self.channel, args,
                                          prefix='anop!op@op.host'))
            return set(self._cb().db['channels'][self.channel.lower()]['entries'])
        a, b, c = '*!*@a.host', '*!*@b.host', '*!*@c.host'
        self.assertEqual(mode('+bb', a, b), {a, b})
        self.assertEqual(mode('+b-b', c, a), {b, c})
        self.assertEqual(mode('-ob', 'nobody', b), {c})

    def testManualUnbanOfATimedBanStillExpires(self):
        cb, mask = self._cb(), '*!*@timed.host'
        expire_at = time.time() + 600
        entry_id = cb._internal_add(self.channel, mask, 'op', '', is_bot_cmd=True,
                                    expire_at=expire_at, expire_mode='full')
        cb._schedule_expiry(self.irc.network, 'channel', self.channel, entry_id,
                            expire_at, 'full')
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('-b', mask),
                                      prefix='anop!op@op.host'))
        entries = cb.db['channels'][self.channel.lower()]['entries']
        name = cb._event_name('channel', self.channel, entry_id)
        self.assertTrue(entries[mask]['lifted'])
        self.assertIn(name, schedule.schedule.events)
        schedule.removeEvent(name)
        cb._fire_expiry(self.irc.network, 'channel', self.channel, entry_id, 'full')
        self.assertNotIn(mask, entries)

    def _opMode(self, *args):
        self.irc.feedMsg(ircmsgs.mode(self.channel, args, prefix='anop!op@op.host'))
        bucket = self._cb().db['channels'].get(self.channel.lower())
        return bucket['entries'] if bucket else {}

    def testDeleteOnManualUnban(self):
        conf_ = conf.supybot.plugins.ChanTools.deleteOnManualUnban
        for cmd in ('add', 'timer'):
            for on in (False, True):
                self.assertNotError('chantools %s x!y@%s.host' % (cmd, cmd))
                self._drain()
                mask = 'x!y@%s.host' % cmd
                entry_id = self._opMode()[mask]['id']
                with conf_.context(on):
                    entries = self._opMode('-b', mask)
                self.assertEqual(mask in entries, not on, (cmd, on))
            self.assertNotIn(self._cb()._event_name('channel', self.channel, entry_id),
                             schedule.schedule.events)

    def testTrackExtbans(self):
        cb, ext = self._cb(), '~account:foo'
        with conf.supybot.plugins.ChanTools.trackExtbans.context(True):
            self.assertIn(ext, self._opMode('+bb', ext, '*!*@h'))
            e = self._opMode()[ext]
            self.assertEqual((e['expire_at'], e['is_bot_cmd']), (None, False))
            self.assertNotRegexp('cbans', 'account')
            self.assertRegexp('cbans extban', 'account:foo')
            # Gone from the channel (it was recreated): set again, no kicks.
            state = self.irc.state.channels[self.channel]
            state.bans.discard(ext)
            state.addOp(self.irc.nick) if hasattr(state, 'addOp') else state.ops.add(self.irc.nick)
            cb._resyncBans(self.irc, self.channel)
            msgs = self._takeAll()
            self.assertTrue([m for m in msgs if m.command == 'MODE' and ext in m.args])
            self.assertEqual(self._kicked(msgs), [])
            self.assertNotIn(ext, self._opMode('-b', ext))
            self.assertIsNone(self.irc.takeMsg())

    def testExtbansAlreadyOnTheChannelAreTracked(self):
        self.irc.state.channels[self.channel].bans.add('$a:foo')
        end = ircmsgs.IrcMsg(':srv 368 %s %s :End' % (self.irc.nick, self.channel))
        self.irc.feedMsg(end)
        self.assertNotIn('$a:foo', self._opMode())
        with conf.supybot.plugins.ChanTools.trackExtbans.context(True):
            self.irc.feedMsg(end)
        self.assertIn('$a:foo', self._opMode())

    def testDoModeSkipsExemptMask(self):
        self.assertNotError('chantools exempt add *!*@exempt.host')
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@exempt.host'),
                                       prefix='anop!op@op.host'))
        bucket = self._cb().db['channels'][self.channel.lower()]
        self.assertTrue('*!*@exempt.host' not in bucket['entries'])

    def testLegacyMigration(self):
        cb = self._cb()
        legacy = {
            self.channel.lower(): {
                '*!*@host1': ['someop', time.time(), 'reason one', True, None],
                '*!*@host2': ['someop', time.time(), '*manual ban', False, None],
            }
        }
        with open(cb.dbfile, 'w') as f:
            json.dump(legacy, f)
        cb._initdb()
        bucket = cb.db['channels'][self.channel.lower()]
        ids = sorted(e['id'] for e in bucket['entries'].values())
        self.assertEqual(ids, [1, 2])
        self.assertEqual(bucket['entries']['*!*@host1']['reason'], 'reason one')
        self.assertEqual(bucket['exempt'], [])

    def testRestartReschedulesFutureExpiry(self):
        cb = self._cb()
        mask = '*!*@futurehost'
        expire_at = time.time() + 3600
        entry_id = cb._internal_add(self.channel, mask, 'someop', '', is_bot_cmd=True,
                                     expire_at=expire_at, expire_mode='full')
        name = cb._event_name('channel', self.channel, entry_id)
        # Simulate the timer having been lost (e.g. bot restart).
        try:
            schedule.removeEvent(name)
        except KeyError:
            pass
        cb._reschedule_all(self.irc)
        self.assertTrue(name in schedule.schedule.events,
                         'Expiry was not rescheduled after reload.')
        # Cleanup so later tests / driver runs don't trip over it.
        schedule.removeEvent(name)

    def testRestartFiresPastDueExpiryImmediately(self):
        cb = self._cb()
        mask = '*!*@pasthost'
        entry_id = cb._internal_add(self.channel, mask, 'someop', '', is_bot_cmd=True,
                                     expire_at=time.time() - 10, expire_mode='full')
        cb._reschedule_all(self.irc)
        bucket = cb.db['channels'][self.channel.lower()]
        self.assertTrue(mask not in bucket['entries'],
                         'Past-due entry should have been removed immediately on reload.')
        m = self.irc.takeMsg()
        self.assertFalse(m is None, 'Expected an UNBAN to be queued for the past-due entry.')
        self.assertEqual(m.command, 'MODE')

    # -------------------------------------------------------------
    # banlistExpiry ("dynamic ban") lifecycle: `add` keeps the entry forever
    # but lifts the IRC +b after banlistExpiry minutes; a later matching join
    # must re-apply the +b *and* arm a fresh lift, or the ban would outlive
    # banlistExpiry for good.
    # -------------------------------------------------------------

    def _firedLift(self, mask='*!*@foo.host'):
        """Adds foo via `blacklist add`, then simulates the scheduler having
        fired the IRC-only lift (the real scheduler drops the event once it
        runs). Returns (entry_id, bucket)."""
        self.assertNotError('chantools add foo somereason')
        self._drain()
        cb = self._cb()
        bucket = cb.db['channels'][self.channel.lower()]
        entry_id = bucket['entries'][mask]['id']
        cb._unschedule('channel', self.channel, entry_id)
        cb._fire_expiry(self.irc.network, 'channel', self.channel,
                         entry_id, 'irc_only')
        self._drain()
        return entry_id, bucket

    def testIrcOnlyLiftClearsStaleExpiry(self):
        mask = '*!*@foo.host'
        entry_id, bucket = self._firedLift(mask)
        entry = bucket['entries'][mask]
        self.assertTrue(mask in bucket['entries'],
                         'An irc_only lift must keep the DB entry.')
        self.assertEqual((entry['expire_at'], entry['expire_mode']), (None, None),
                          'Nothing is pending after the lift fired; a stale '
                          'expire_at would be re-fired on every reload.')
        self.assertNotRegexp('chantools list', r'expiring')
        # A reload must not send another UNBAN for an already-lifted ban.
        self._cb()._reschedule_all(self.irc)
        self.assertTrue(self.irc.takeMsg() is None,
                         'Reload re-lifted a ban that was already lifted.')

    def testDoJoinReappliesBanAndRearmsLift(self):
        mask = '*!*@foo.host'
        entry_id, bucket = self._firedLift(mask)
        cb = self._cb()
        name = cb._event_name('channel', self.channel, entry_id)
        try:
            self.irc.feedMsg(ircmsgs.join(self.channel,
                                           prefix='foo!foouser@foo.host'))
            m = self.irc.takeMsg()
            self.assertFalse(m is None, 'Expected the +b to be re-applied on join.')
            self.assertEqual(m.command, 'MODE')
            m2 = self.irc.takeMsg()
            self.assertFalse(m2 is None, 'Expected a kick on join.')
            self.assertEqual(m2.command, 'KICK')
            entry = bucket['entries'][mask]
            self.assertEqual(entry['expire_mode'], 'irc_only')
            self.assertTrue(entry['expire_at'] and entry['expire_at'] > time.time(),
                             'Re-applied ban must get a fresh expire_at.')
            self.assertTrue(name in schedule.schedule.events,
                             'Re-applied ban must have its lift re-scheduled.')
        finally:
            try:
                schedule.removeEvent(name)
            except KeyError:
                pass

    def testDoJoinDoesNotTouchTimedEntry(self):
        # `timer` entries ('full') are governed by their own timer; a join
        # that re-applies the ban must leave their expiry alone.
        self.assertNotError('chantools timer foo 60 spamming')
        self._drain()
        cb = self._cb()
        bucket = cb.db['channels'][self.channel.lower()]
        entry = bucket['entries']['*!*@foo.host']
        before = (entry['expire_at'], entry['expire_mode'])
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='foo!foouser@foo.host'))
        self._drain()
        self.assertEqual((entry['expire_at'], entry['expire_mode']), before)
        self.assertEqual(entry['expire_mode'], 'full')

    # -------------------------------------------------------------
    # Eggdrop-style enforcement: a ban kicks *every* member it matches
    # (enforce-bans), exempts override bans on join, and the bot re-applies
    # bans the channel lost once it is opped (recheck_bans).
    # -------------------------------------------------------------

    def _takeAll(self, first=None):
        self._waitForCommands()
        out = [first] if first is not None else []
        while True:
            m = self.irc.takeMsg()
            if m is None:
                return out
            out.append(m)

    def _kicked(self, msgs):
        return sorted(m.args[1] for m in msgs if m.command == 'KICK')

    def _joinBaz(self):
        # baz shares foo's host, so a *!*@foo.host mask matches both.
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='baz!bazuser@foo.host'))
        self._drain()

    def testAddKicksEveryMemberMatchingTheMask(self):
        self._joinBaz()
        msgs = self._takeAll(self.assertNotError('chantools add foo somereason'))
        self.assertEqual(self._kicked(msgs), ['baz', 'foo'])

    def testTimerKicksEveryMemberMatchingTheMask(self):
        self._joinBaz()
        msgs = self._takeAll(self.assertNotError('chantools timer foo 30 spamming'))
        self.assertEqual(self._kicked(msgs), ['baz', 'foo'])

    def testAddKickSkipsExemptMember(self):
        self._joinBaz()
        self.assertNotError('chantools exempt add baz!*@*')
        self._drain()
        msgs = self._takeAll(self.assertNotError('chantools add foo somereason'))
        self.assertEqual(self._kicked(msgs), ['foo'])

    def testKickMatchingNeverKicksTheBot(self):
        # `add *!*@*` is now refused outright, but the kick loop keeps its
        # own guard (stored entries, net enforcement, resync all use it).
        self.irc.state.channels[self.channel].addUser(self.irc.nick)
        kicked = self._cb()._kickMatching(self.irc, self.channel, '*!*@*',
                                          'catchall', lambda hm: False)
        self.assertTrue('foo' in kicked)
        self.assertFalse(self.irc.nick in kicked, 'The bot must never kick itself.')
        self._drain()

    def testNetAddKicksEveryMatchingMemberExceptNetExempt(self):
        self._joinBaz()
        msgs = self._takeAll(self.assertNotError('chantools net add foo netreason'))
        self.assertEqual(self._kicked(msgs), ['baz', 'foo'])
        self.assertNotError('chantools net delete 1')
        self._drain()
        self.assertNotError('chantools net exemptadd baz!*@*')
        self._drain()
        # The harness applies our own KICKs to its state, so bring them back.
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='foo!foouser@foo.host'))
        self._joinBaz()
        msgs = self._takeAll(self.assertNotError('chantools net add foo netreason'))
        self.assertEqual(self._kicked(msgs), ['foo'])

    def testDoJoinHonoursChannelExempt(self):
        self.assertNotError('chantools add foo somereason')
        self._drain()
        self.assertNotError('chantools exempt add baz!*@*')
        self._drain()
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='baz!bazuser@foo.host'))
        self.assertEqual(self._takeAll(), [],
                          'An exempt hostmask must not be banned/kicked on join.')
        # A non-exempt joiner on the same mask is still enforced.
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='qux!quxuser@foo.host'))
        self.assertEqual(self._kicked(self._takeAll()), ['qux'])

    def testDoJoinHonoursNetExempt(self):
        self.assertNotError('chantools net add foo netreason')
        self._drain()
        self.assertNotError('chantools net exemptadd baz!*@*')
        self._drain()
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='baz!bazuser@foo.host'))
        self.assertEqual(self._takeAll(), [],
                          'A net-exempt hostmask must not be banned/kicked on join.')

    def _channelLostItsBans(self):
        # Limnoria's state records the bans the bot itself sends; wipe it to
        # simulate a channel that was emptied and recreated (no +b left).
        self.irc.state.channels[self.channel].bans.clear()

    def _opBot(self):
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+o', self.irc.nick),
                                       prefix='anop!op@op.host'))

    def testBotOpResyncsMissingBansAndKicksMatches(self):
        self.assertNotError('chantools add foo somereason')
        self._drain()
        # foo got kicked by `add`; put him back in the state without a JOIN
        # (which would itself trigger doJoin) and drop the channel's bans.
        self.irc.state.channels[self.channel].addUser('foo')
        self._channelLostItsBans()
        self._opBot()
        msgs = self._takeAll()
        bans = [m for m in msgs if m.command == 'MODE' and '+b' in m.args[1]]
        self.assertTrue(any('*!*@foo.host' in m.args for m in bans),
                         'Expected the missing ban to be re-applied on op.')
        self.assertEqual(self._kicked(msgs), ['foo'])

    def testBotOpDoesNotReapplyBansAlreadyOnTheChannel(self):
        self.assertNotError('chantools add foo somereason')
        self._drain()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@foo.host'),
                                       prefix=self.irc.prefix))
        self._opBot()
        self.assertEqual(self._takeAll(), [])

    def testBotOpResyncSkipsLiftedEntries(self):
        self._firedLift()          # banlistExpiry lifted the +b on purpose
        self._opBot()
        self.assertEqual(self._takeAll(), [],
                          'A ban lifted by banlistExpiry must wait for the next join.')

    def testBotOpResyncSkipsManuallyUnbannedEntries(self):
        self.assertNotError('chantools add foo somereason')
        self._drain()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@foo.host'),
                                       prefix=self.irc.prefix))
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('-b', '*!*@foo.host'),
                                       prefix='anop!op@op.host'))
        bucket = self._cb().db['channels'][self.channel.lower()]
        self.assertTrue(bucket['entries']['*!*@foo.host'].get('lifted'),
                         'A manual -b of a bot entry must mark it lifted.')
        self._opBot()
        self.assertEqual(self._takeAll(), [],
                          "An op's deliberate -b must not be undone by a resync.")

    def testResyncOnlyWhenTheBotItselfGainsOps(self):
        self.assertNotError('chantools add foo somereason')
        self._drain()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+o', 'foo'),
                                       prefix='anop!op@op.host'))
        self.assertEqual(self._takeAll(), [])

    def testEndOfBanListResyncsWhenAlreadyOpped(self):
        self.assertNotError('chantools add foo somereason')
        self._drain()
        self._channelLostItsBans()
        self.irc.state.channels[self.channel].ops.add(self.irc.nick)
        self.irc.feedMsg(ircmsgs.IrcMsg(prefix='irc.server', command='368',
                                         args=(self.irc.nick, self.channel,
                                               'End of channel ban list')))
        bans = [m for m in self._takeAll()
                if m.command == 'MODE' and '+b' in m.args[1]]
        self.assertTrue(any('*!*@foo.host' in m.args for m in bans),
                         'Join-time sync (end of ban list) should re-apply it.')

    def testEndOfBanListDoesNothingWhenNotOpped(self):
        self.assertNotError('chantools add foo somereason')
        self._drain()
        self.irc.feedMsg(ircmsgs.IrcMsg(prefix='irc.server', command='368',
                                         args=(self.irc.nick, self.channel,
                                               'End of channel ban list')))
        self.assertEqual(self._takeAll(), [])

    def testBotOpResyncsNetBlacklistToo(self):
        self.assertNotError('chantools net add foo netreason')
        self._drain()
        self._channelLostItsBans()
        self._opBot()
        bans = [m for m in self._takeAll()
                if m.command == 'MODE' and '+b' in m.args[1]]
        self.assertTrue(any('*!*@foo.host' in m.args for m in bans))

    def testNickBanEnforcedOnNickChange(self):
        # `add *cunt*` -> *cunt*!*@*; a member who changes into a matching
        # nick after joining must be caught too (Eggdrop re-checks on NICK).
        self.assertNotError('chantools add *cunt* offensive')
        self._drain()
        self.assertTrue('*cunt*!*@*' in
                         self._cb().db['channels'][self.channel.lower()]['entries'])
        self.irc.feedMsg(ircmsgs.nick('cuntface', prefix='foo!foouser@foo.host'))
        msgs = self._takeAll()
        self.assertEqual(self._kicked(msgs), ['cuntface'])
        self.assertTrue(any(m.command == 'MODE' and '*cunt*!*@*' in m.args
                             for m in msgs))

    def testNickChangeIntoCleanNickIsLeftAlone(self):
        self.assertNotError('chantools add *cunt* offensive')
        self._drain()
        self.irc.feedMsg(ircmsgs.nick('fooey', prefix='foo!foouser@foo.host'))
        self.assertEqual(self._takeAll(), [])

    def testNickChangeHonoursExempt(self):
        self.assertNotError('chantools add *cunt* offensive')
        self._drain()
        self.assertNotError('chantools exempt add *!*@foo.host')
        self._drain()
        self.irc.feedMsg(ircmsgs.nick('cuntface', prefix='foo!foouser@foo.host'))
        self.assertEqual(self._takeAll(), [])

    # -------------------------------------------------------------
    # Self-ban protection (Eggdrop's "I'm not going to ban myself" and
    # got_ban's immediate -b), plus kickOnSelfBan for whoever tried it.
    # -------------------------------------------------------------

    def _selfMask(self):
        return self._cb()._botHostmask(self.irc)

    def _joinAnop(self):
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='anop!op@op.__no_testcap__.host'))
        self._drain()

    def _botIsOpped(self):
        # Straight into the state: a +o MODE would trigger the ban resync.
        self.irc.state.channels[self.channel].ops.add(self.irc.nick)

    def testCommandsRefuseToBanTheBot(self):
        for cmd in ('add', 'timer', 'net add', 'net timer'):
            for target in ('*!*@*', self._selfMask()):
                self.assertRegexp('chantools %s %s' % (cmd, target),
                                   r'not going to ban myself')
                self._drain()
        cb = self._cb()
        bucket = cb.db['channels'].get(self.channel.lower())
        self.assertTrue(not bucket or not bucket['entries'])
        self.assertEqual(cb.db['net']['entries'], {})

    def testReactToSelfBanKicksAnIrcOnlyOp(self):
        self._joinAnop()
        self._botIsOpped()
        msg = ircmsgs.privmsg(self.channel, 'x', prefix='anop!op@op.__no_testcap__.host')
        self._cb()._reactToSelfBan(self.irc, msg, self.channel)
        msgs = self._takeAll()
        self.assertEqual(self._kicked(msgs), ['anop'])
        kick = [m for m in msgs if m.command == 'KICK'][0]
        self.assertEqual(
            kick.args[2],
            conf.supybot.plugins.ChanTools.kickOnSelfBanReason.getValue(),
            'The kick must use kickOnSelfBanReason.')

    def testReactToSelfBanRespectsTheOption(self):
        self._joinAnop()
        self._botIsOpped()
        msg = ircmsgs.privmsg(self.channel, 'x', prefix='anop!op@op.__no_testcap__.host')
        conf.supybot.plugins.ChanTools.kickOnSelfBan.setValue(False)
        try:
            self._cb()._reactToSelfBan(self.irc, msg, self.channel)
            self.assertEqual(self._takeAll(), [])
        finally:
            conf.supybot.plugins.ChanTools.kickOnSelfBan.setValue(True)

    def testManualBanOnTheBotIsUndoneAndSetterKicked(self):
        self._joinAnop()
        self._botIsOpped()
        mask = self._selfMask()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', mask),
                                       prefix='anop!op@op.__no_testcap__.host'))
        msgs = self._takeAll()
        self.assertTrue(any(m.command == 'MODE' and '-b' in m.args[1]
                             and mask in m.args for m in msgs),
                         'Expected the ban on the bot to be removed at once.')
        self.assertEqual(self._kicked(msgs), ['anop'])
        bucket = self._cb().db['channels'].get(self.channel.lower())
        self.assertTrue(not bucket or mask not in bucket['entries'],
                         'A ban on the bot must never be recorded.')

    def testManualBanOnTheBotWithoutKickOption(self):
        self._joinAnop()
        self._botIsOpped()
        conf.supybot.plugins.ChanTools.kickOnSelfBan.setValue(False)
        try:
            self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@*'),
                                           prefix='anop!op@op.__no_testcap__.host'))
            msgs = self._takeAll()
        finally:
            conf.supybot.plugins.ChanTools.kickOnSelfBan.setValue(True)
        self.assertTrue(any(m.command == 'MODE' and '-b' in m.args[1] for m in msgs))
        self.assertEqual(self._kicked(msgs), [])

    def testServerSetBanOnTheBotIsUndoneWithoutKick(self):
        self._botIsOpped()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@*'),
                                       prefix='irc.server'))
        msgs = self._takeAll()
        self.assertTrue(any(m.command == 'MODE' and '-b' in m.args[1] for m in msgs))
        self.assertEqual(self._kicked(msgs), [])

    def testBanOnTheBotIgnoredWhenNotOpped(self):
        self._joinAnop()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@*'),
                                       prefix='anop!op@op.__no_testcap__.host'))
        self.assertEqual(self._takeAll(), [],
                          "Without ops the bot can neither unban nor kick.")

    def testResyncNeverReappliesAMaskMatchingTheBot(self):
        self._cb()._internal_add(self.channel, '*!*@*', 'someop', 'old entry',
                                  is_bot_cmd=True)
        self._channelLostItsBans()
        self._opBot()
        self.assertEqual(self._takeAll(), [])

    def _botUser(self, name, *caps):
        """A user with the bot, recognised by a hostmask the capability
        system takes seriously (testing short-circuits every hostmask that
        lacks __no_testcap__)."""
        u = ircdb.users.newUser()
        u.name = name
        u.addHostmask('%s!%s@%s.__no_testcap__.host' % (name, name, name))
        for cap in caps:
            u.addCapability(cap)
        ircdb.users.setUser(u)
        return '%s!%s@%s.__no_testcap__.host' % (name, name, name)

    def _channelMessages(self, msgs):
        return [m for m in msgs if m.command == 'PRIVMSG' and m.args[0] == self.channel]

    def testBotRegisteredOpIsNotKickedJustToldOff(self):
        prefix = self._botUser('trusty', '%s,op' % self.channel)
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix=prefix))
        self._drain()
        self._botIsOpped()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@*'), prefix=prefix))
        msgs = self._takeAll()
        self.assertTrue(any(m.command == 'MODE' and '-b' in m.args[1] for m in msgs),
                         'The ban on the bot is still undone.')
        self.assertEqual(self._kicked(msgs), [])
        said = self._channelMessages(msgs)
        self.assertEqual(len(said), 1)
        reason = conf.supybot.plugins.ChanTools.kickOnSelfBanReason.getValue()
        self.assertEqual(said[0].args[1], 'trusty: ' + reason)

    def testBotAdminIsNotKickedEither(self):
        prefix = self._botUser('boss', 'admin')
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix=prefix))
        self._drain()
        self._botIsOpped()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@*'), prefix=prefix))
        msgs = self._takeAll()
        self.assertEqual(self._kicked(msgs), [])
        self.assertEqual(len(self._channelMessages(msgs)), 1)

    def testOpOfAnotherChannelIsStillAnIrcOnlyOp(self):
        prefix = self._botUser('elsewhere', '#other,op')
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix=prefix))
        self._drain()
        self._botIsOpped()
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@*'), prefix=prefix))
        self.assertEqual(self._kicked(self._takeAll()), ['elsewhere'])

    def testCustomSelfBanReasonIsUsed(self):
        self._joinAnop()
        self._botIsOpped()
        conf.supybot.plugins.ChanTools.kickOnSelfBanReason.setValue('Not today.')
        try:
            self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@*'),
                                           prefix='anop!op@op.__no_testcap__.host'))
            kick = [m for m in self._takeAll() if m.command == 'KICK'][0]
        finally:
            conf.supybot.plugins.ChanTools.kickOnSelfBanReason.setValue(
                conf.supybot.plugins.ChanTools.kickOnSelfBanReason._default)
        self.assertEqual(kick.args[2], 'Not today.')

    def testOptionOffSilencesTheTrustedReplyToo(self):
        prefix = self._botUser('quiet', '%s,op' % self.channel)
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix=prefix))
        self._drain()
        self._botIsOpped()
        conf.supybot.plugins.ChanTools.kickOnSelfBan.setValue(False)
        try:
            self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@*'), prefix=prefix))
            msgs = self._takeAll()
        finally:
            conf.supybot.plugins.ChanTools.kickOnSelfBan.setValue(True)
        self.assertTrue(any(m.command == 'MODE' and '-b' in m.args[1] for m in msgs))
        self.assertEqual(self._channelMessages(msgs), [])

    # -------------------------------------------------------------
    # Extban handling: add/timer/net add/net timer reject them with a
    # clear error; doMode's manual-ban auto-sync silently ignores them.
    # -------------------------------------------------------------

    def testExtbanRejectedOnAdd(self):
        self.assertRegexp('chantools add ~account:baduser',
                           r'nick!user@host')
        self.assertRegexp('chantools timer ~account:baduser',
                           r'nick!user@host')
        self.assertRegexp('chantools net add ~account:baduser',
                           r'nick!user@host')
        self.assertRegexp('chantools net timer ~account:baduser',
                           r'nick!user@host')

    def testExtbanLookalikesStillRejected(self):
        for bad in ('~account:baduser', '$a:baduser', 'account:baduser',
                    '~baduser', 'z:fingerprint'):
            self.assertRegexp('chantools add %s' % bad, r'nick!user@host')

    def testNonAsciiMasksRejected(self):
        # Nicks are case-mapped in US-ASCII, so non-ASCII bans can't match
        # reliably: rejected both as a bare nick and as a full mask.
        for bad in ('caf\u00e9*', 'caf\u00e9*!*@*', '*!*@h\u00f6st.example'):
            self.assertRegexp('chantools add %s' % bad, r'ASCII only')
            self.assertRegexp('chantools timer %s' % bad, r'ASCII only')
            self.assertRegexp('chantools net add %s' % bad, r'ASCII only')
        bucket = self._cb().db['channels'].get(self.channel.lower())
        self.assertTrue(not bucket or not bucket['entries'])

    def testOnlyNicksAreCompleted(self):
        full = ('*!*@some.host', '*!baduser@*.isp.net')
        nicks = ('bob', 'bob*', 'carol?', '*word*', '[a]\\`_^{|}-9')
        for arg in nicks + full:
            self.assertEqual(self._cb()._completeMask(arg),
                             arg if arg in full else arg + '!*@*')
        for arg in ('ident@some.host', 'carl!cident', '5', '1.2.3.4', 'some.host',
                    '@host', 'nick!', '~account:x', '$a:x'):
            self.assertIsNone(self._cb()._completeMask(arg), arg)
        for cmd in ('add', 'timer', 'net add', 'net timer'):
            for arg in ('ident@some.host', 'carl!cident'):
                self.assertRegexp('chantools %s %s' % (cmd, arg),
                                  r'isn\'t a nick or a full banmask.*\*!\*@bad\.host\.com')
        self.assertNotError('chantools add bob* why')
        self._drain()
        self.assertEqual(list(self._cb().db['channels'][self.channel.lower()]['entries']),
                         ['bob*!*@*'])

    def testCbanFollowsTheSameMaskRule(self):
        self.assertRegexp('cban ident@some.host', "isn't a nick or a full banmask")
        self._drain()
        self.assertNotError('cban carol?')
        self._drain()
        self.assertEqual(list(self._cb().db['channels'][self.channel.lower()]['entries']),
                         ['carol?!*@*'])

    def testUnknownNickCompletesForTimerAndNet(self):
        self.assertNotError('chantools timer dave 5 why')
        self._drain()
        self.assertNotError('chantools net add erin why')
        self._drain()
        cb = self._cb()
        self.assertTrue('dave!*@*' in
                         cb.db['channels'][self.channel.lower()]['entries'])
        self.assertTrue('erin!*@*' in cb.db['net']['entries'])

    def testKnownNickStillResolvesToItsHostmask(self):
        # foo is on the channel: the maskNumber template (default 2) is used,
        # not the lame nick ban.
        self.assertNotError('chantools add foo why')
        self._drain()
        bucket = self._cb().db['channels'][self.channel.lower()]
        self.assertTrue('*!*@foo.host' in bucket['entries'])
        self.assertFalse('foo!*@*' in bucket['entries'])

    def testExtbanBareNickStillWorks(self):
        # A bare nick (no '@' at all) is legitimate input for add/timer --
        # it's a nick to resolve, not an attempted mask -- so it must NOT
        # be caught by the extban guard.
        self.assertNotError('chantools add foo stillworks')
        self._drain()

    def testExtbanIPv6HostNotRejected(self):
        # A ':' AFTER the '@' (IPv6 literal host) must never be flagged --
        # only a ':' before the '@' means "not a plain hostmask".
        self.assertNotError('chantools add *!*@2001:db8::1 ipv6reason')
        self._drain()
        self.assertRegexp('chantools list', r'2001:db8::1')

    def testBanRedirectIsLeftAlone(self):
        # InspIRCd's banredirect: nick!user@host#channel. Not an extban,
        # but not a plain mask either (hosts can't contain '#').
        cb = self._cb()
        self.assertTrue(cb._looksLikeExtban('*!*@bad.host#jail'))
        self.assertIsNone(cb._completeMask('*!*@bad.host#jail'))
        self.assertIsNone(cb._completeMask('user@bad.host#jail'))
        self.assertRegexp('chantools add *!*@bad.host#jail r',
                          "isn't a nick or a full banmask")
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '*!*@bad.host#jail'),
                                       prefix='anop!op@op.host'))
        bucket = cb._get_channel_bucket(self.channel)
        self.assertTrue(bucket is None or '*!*@bad.host#jail' not in bucket['entries'])

    def testEveryIrcdExtbanFormIsLeftAlone(self):
        # Forms from UnrealIRCd 6, InspIRCd 4, Solanum and Ergo docs/source.
        cb = self._cb()
        for mask in ('~quiet:*!*@h', '~q:*!*@h', '~time:3:*!*@h',
                     '~time:60:~join:~country:BD', '~account:foo', '~a:foo',
                     '~msgbypass:external:*!*@h', '~forward:#x:*!*@h',
                     '~channel:@#trusted', '~certfp:0011aabb',
                     'mute:*!*@h', 'm:*!*@h', '!account:foo', 'R:foo',
                     'realmask:*!*@h+*bot*', 'a:*!*@h+*bot*',
                     'blockinvite:*!*@h', 'A:*!*@h', 'redirect:#x:*!*@h',
                     'd:#x:*!*@h', '$a:foo', '$~a', '$j:#chan', '$x:*!*@h#*bot*',
                     'm:host!*@*', '*!*@bad.host$#jail'):
            self.assertTrue(cb._looksLikeExtban(mask), mask)
        for mask in ('*!*@h', 'nick!*@*', '*!*@2001:db8::1', '*!user@*.isp.net'):
            self.assertFalse(cb._looksLikeExtban(mask), mask)

    def testDoModeIgnoresExtban(self):
        # No prior +b -> the channel bucket is legitimately never created;
        # the ignored-extban assertion IS that it stays that way.
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', '~account:baduser'),
                                       prefix='anop!op@op.host'))
        self.irc.feedMsg(ircmsgs.mode(self.channel, ('+b', 'account:baduser'),
                                       prefix='anop!op@op.host'))
        bucket = self._cb()._get_channel_bucket(self.channel)
        self.assertTrue(bucket is None or (
            '~account:baduser' not in bucket['entries'] and
            'account:baduser' not in bucket['entries']),
            'Extban-shaped +b (with or without a leading prefix char) must never be tracked.')

    # -------------------------------------------------------------
    # ircd limits: ISUPPORT MODES stacking and MAXLIST/MAXBANS room
    # -------------------------------------------------------------

    def _isupport(self, **tokens):
        """Sets ISUPPORT tokens the way Limnoria's do005 stores them
        (values as captured from PTirc, Teranova and Libera)."""
        for k, v in tokens.items():
            self.irc.state.supported[k] = v

    def _storeBans(self, n):
        cb = self._cb()
        for i in range(n):
            cb._internal_add(self.channel, f'*!*@h{i}.example', 'someop',
                             'r', is_bot_cmd=True)

    def _modeLines(self, msgs, sign):
        return [m for m in msgs if m.command == 'MODE' and sign in m.args[1]]

    def testResyncStacksPerIsupportModes(self):
        self._isupport(modes=12)  # PTirc / UnrealIRCd
        self._storeBans(13)
        self._channelLostItsBans()
        self._opBot()
        lines = self._modeLines(self._takeAll(), '+b')
        self.assertEqual([len(m.args) - 2 for m in lines], [12, 1])

    def testResyncStacksThreeWithoutModesToken(self):
        self.irc.state.supported.pop('modes', None)
        self._storeBans(4)
        self._channelLostItsBans()
        self._opBot()
        lines = self._modeLines(self._takeAll(), '+b')
        self.assertEqual([len(m.args) - 2 for m in lines], [3, 1])

    def testClearStacksUnbans(self):
        self._isupport(modes=4)  # Libera / Solanum
        self._storeBans(5)
        msgs = self._takeAll(self.assertNotError(f'chantools clear {self.channel} confirm'))
        lines = self._modeLines(msgs, '-b')
        self.assertEqual([len(m.args) - 2 for m in lines], [4, 1])

    def testModeLinesStayShort(self):
        long_masks = ['*!*@' + 'x' * 60 + f'{i}.example' for i in range(12)]
        msgs = self._cb()._modeMsgs(self.irc, self.channel, long_masks)
        self.assertTrue(len(msgs) > 1)
        for m in msgs:
            self.assertTrue(len(' '.join(m.args)) < 450, m)

    def testBanRoomReadsMaxlistAndMaxbans(self):
        cb = self._cb()
        self.assertIsNone(cb._banRoom(self.irc, self.channel))
        self._isupport(maxlist={'b': 120, 'e': 120, 'I': 120})
        self.assertEqual(cb._banRoom(self.irc, self.channel), 120)
        del self.irc.state.supported['maxlist']
        self._isupport(maxbans=45)  # ircu (Undernet/QuakeNet) style
        self.irc.state.channels[self.channel].bans.add('*!*@x')
        self.assertEqual(cb._banRoom(self.irc, self.channel), 44)

    def testAddWithFullBanListKicksButSkipsTheBan(self):
        self._isupport(maxlist={'b': 1})
        self.irc.state.channels[self.channel].bans.add('*!*@already.there')
        msgs = self._takeAll(self.assertNotError('chantools add foo r'))
        self.assertRegex(msgs[-1].args[1], 'ban list is full')
        self.assertEqual(self._modeLines(msgs, '+b'), [])
        self.assertEqual(self._kicked(msgs), ['foo'])
        e = self._cb()._get_channel_bucket(self.channel)['entries']['*!*@foo.host']
        self.assertTrue(e['lifted'])

    def testResyncWithLimitedRoomKeepsTheMostRecentlyActive(self):
        self._isupport(maxlist={'b': 2})
        self._storeBans(3)
        entries = self._cb()._get_channel_bucket(self.channel)['entries']
        entries['*!*@h0.example']['last_hit'] = time.time()  # recently active
        entries['*!*@h1.example']['created_at'] = time.time() - 9 * 86400
        entries['*!*@h2.example']['created_at'] = time.time() - 1 * 86400
        entries['*!*@h0.example']['created_at'] = time.time() - 30 * 86400
        self._channelLostItsBans()
        self._opBot()
        lines = self._modeLines(self._takeAll(), '+b')
        applied = [a for m in lines for a in m.args[2:]]
        self.assertEqual(sorted(applied), ['*!*@h0.example', '*!*@h2.example'])
        self.assertTrue(entries['*!*@h1.example']['lifted'])

    def testBanListFullNumericMarksEntryLifted(self):
        self.assertNotError('chantools add foo r')
        self._drain()
        self.irc.feedMsg(ircmsgs.IrcMsg(prefix='irc.server', command='478',
            args=(self.irc.nick, self.channel, '*!*@foo.host',
                  'Channel ban list is full')))
        e = self._cb()._get_channel_bucket(self.channel)['entries']['*!*@foo.host']
        self.assertTrue(e['lifted'])

    # -------------------------------------------------------------
    # CHGHOST re-check
    # -------------------------------------------------------------

    def testChghostIntoABannedHostIsEnforced(self):
        self._cb()._internal_add(self.channel, '*!*@bad.vhost', 'someop',
                                 'vhost ban', is_bot_cmd=True)
        self.irc.feedMsg(ircmsgs.IrcMsg(prefix='foo!foouser@foo.host',
                                         command='CHGHOST',
                                         args=('foouser', 'bad.vhost')))
        msgs = self._takeAll()
        self.assertEqual(self._kicked(msgs), ['foo'])
        self.assertTrue(any('*!*@bad.vhost' in m.args
                            for m in self._modeLines(msgs, '+b')))

    def testChghostIntoACleanHostIsLeftAlone(self):
        self._cb()._internal_add(self.channel, '*!*@bad.vhost', 'someop',
                                 'vhost ban', is_bot_cmd=True)
        self.irc.feedMsg(ircmsgs.IrcMsg(prefix='foo!foouser@foo.host',
                                         command='CHGHOST',
                                         args=('foouser', 'good.vhost')))
        self.assertEqual(self._takeAll(), [])

    # -------------------------------------------------------------
    # Hit tracking and stale
    # -------------------------------------------------------------

    def testAddCountsTheKicksAsHits(self):
        self._joinBaz()
        self.assertNotError('chantools add foo r')
        self._drain()
        e = self._cb()._get_channel_bucket(self.channel)['entries']['*!*@foo.host']
        self.assertEqual(e['hits'], 2)
        self.assertRegexp('chantools list', r'2 hits, last \d+s ago')

    def testJoinCountsAHit(self):
        self._cb()._internal_add(self.channel, '*!*@bad.host', 'someop', 'r',
                                 is_bot_cmd=True)
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='x!y@bad.host'))
        self._drain()
        e = self._cb()._get_channel_bucket(self.channel)['entries']['*!*@bad.host']
        self.assertEqual(e['hits'], 1)

    def testNetHitsAreCounted(self):
        self._joinBaz()
        self.assertNotError('chantools net add foo r')
        self._drain()
        self.assertEqual(self._cb().db['net']['entries']['*!*@foo.host']['hits'], 2)

    def testStaleListsQuietEntriesOldestFirst(self):
        cb = self._cb()
        self._storeBans(3)
        entries = cb._get_channel_bucket(self.channel)['entries']
        now = time.time()
        entries['*!*@h0.example']['created_at'] = now - 90 * 86400
        entries['*!*@h0.example']['hits'] = 1
        entries['*!*@h0.example']['last_hit'] = now - 40 * 86400
        entries['*!*@h1.example']['created_at'] = now - 60 * 86400
        entries['*!*@h2.example']['created_at'] = now - 60 * 86400
        entries['*!*@h2.example']['hits'] = 1
        entries['*!*@h2.example']['last_hit'] = now - 86400
        self.assertResponse('chantools stale',
            '[2] *!*@h1.example (never hit, added 60d ago) | '
            '[1] *!*@h0.example (last hit 40d ago, added 90d ago)')
        self.assertRegexp('chantools stale 50', r'h1\.example')
        self.assertNotRegexp('chantools stale 50', r'h0\.example')

    def testStaleWithNothingStale(self):
        self.assertNotError('chantools add foo r')
        self._drain()
        self.assertResponse('chantools stale',
                            'Every entry has caught someone in the last 30 days.')

    def testNetStale(self):
        self._cb()._net_add('*!*@old.example', 'someop', 'r')
        self._cb().db['net']['entries']['*!*@old.example']['created_at'] -= 31 * 86400
        self.assertRegexp('chantools net stale', r'old\.example \(never hit')

    def testStatsMentionsNeverHitAndListUsage(self):
        self._isupport(maxlist={'b': 100})
        self._storeBans(2)
        self.assertRegexp('chantools stats',
                          r'2 of them never caught anyone\. Channel ban list: 0/100\.')

    # -------------------------------------------------------------
    # Too-broad guard
    # -------------------------------------------------------------

    def _crowd(self, n, host='crowd.example'):
        for i in range(n):
            self.irc.feedMsg(ircmsgs.join(self.channel, prefix=f'c{i}!u@{host}'))
        self._drain()

    def testTooBroadMaskRefused(self):
        self._crowd(6)
        self.assertRegexp('chantools add *!*@crowd.example r',
                          r'matches 6 people .*maxBanMatches is 5.*--force')
        self.assertIsNone(self._cb()._get_channel_bucket(self.channel))

    def testTooBroadMaskAllowedWithForce(self):
        self._crowd(6)
        self.assertNotError('chantools add --force *!*@crowd.example r')
        self.assertEqual(len(self._kicked(self._takeAll())), 6)

    def testTooBroadCheckCanBeDisabled(self):
        self._crowd(6)
        with conf.supybot.plugins.ChanTools.maxBanMatches.context(0):
            self.assertNotError('chantools timer *!*@crowd.example 5 r')

    def testNetTooBroadMaskRefused(self):
        self._crowd(6)
        self.assertRegexp('chantools net add *!*@crowd.example r', r'matches 6 people')
        self.assertEqual(self._cb().db['net']['entries'], {})

    # -------------------------------------------------------------
    # Redundant masks
    # -------------------------------------------------------------

    def testMaskCovers(self):
        covers = self._cb()._maskCovers
        self.assertTrue(covers('*!*@*.isp.net', '*!*@foo.isp.net'))
        self.assertTrue(covers('*!*@*', 'nick!*@host'))
        self.assertTrue(covers('NICK!*@*', 'nick!*@*'))
        self.assertTrue(covers('*!*@h?st', '*!*@host'))
        self.assertFalse(covers('*!*@foo.isp.net', '*!*@*.isp.net'))
        self.assertFalse(covers('*!*@h?st', '*!*@h*st'))
        self.assertFalse(covers('nick!*@*', '*!*@*'))

    def testCoveredMaskRefused(self):
        self.assertNotError('chantools add *!*@*.example wide')
        self._drain()
        self.assertRegexp('chantools add *!*@foo.example narrow',
                          r'already covered by \[1\] \*!\*@\*\.example')
        self.assertNotError('chantools add --force *!*@foo.example narrow')

    def testTimedWideEntryDoesNotCoverAPermanentOne(self):
        self.assertNotError('chantools timer *!*@*.example 5 wide')
        self._drain()
        self.assertNotError('chantools add *!*@foo.example narrow')

    def testPermanentWideEntryCoversATimedOne(self):
        self.assertNotError('chantools add *!*@*.example wide')
        self._drain()
        self.assertRegexp('chantools timer *!*@foo.example 5 narrow', 'already covered')

    def testWiderMaskNamesTheEntriesItMakesRedundant(self):
        self._replyTo('chantools add *!*@a.example r')
        self._replyTo('chantools add *!*@b.example r')
        self.assertRegex(self._replyTo('chantools add *!*@*.example wide'),
                          r'covers \[1\] \*!\*@a\.example, \[2\] \*!\*@b\.example; delete them')

    def testReaddingTheSameMaskIsNotCovered(self):
        self.assertNotError('chantools add *!*@x.example one')
        self._drain()
        self.assertNotError('chantools add *!*@x.example two')
        self._drain()
        self.assertRegexp('chantools list', 'two')

    def testNetCoveredMaskRefused(self):
        self.assertNotError('chantools net add *!*@*.example wide')
        self._drain()
        self.assertRegexp('chantools net add *!*@foo.example narrow',
                          r'already covered by network entry \[1\]')

    # -------------------------------------------------------------
    # rotateBans: a full ban list makes room by lifting the least
    # recently active ban the plugin owns
    # -------------------------------------------------------------

    def _fullListOfOurBans(self):
        """A 2-slot ban list holding two plugin entries: h0 (stale) and h1
        (recently active)."""
        self._isupport(maxlist={'b': 2})
        self._storeBans(2)
        entries = self._cb()._get_channel_bucket(self.channel)['entries']
        entries['*!*@h0.example']['created_at'] = time.time() - 50 * 86400
        entries['*!*@h1.example']['created_at'] = time.time() - 60 * 86400
        entries['*!*@h1.example']['last_hit'] = time.time() - 3600
        bans = self.irc.state.channels[self.channel].bans
        bans.update(['*!*@h0.example', '*!*@h1.example'])
        return entries

    def testFullListRotatesOutTheLeastRecentlyActiveBan(self):
        entries = self._fullListOfOurBans()
        msgs = self._takeAll(self.assertNotError('chantools add foo r'))
        self.assertRegex(msgs[-1].args[1], r'lifted \*!\*@h0\.example to make room')
        self.assertTrue(any(m.args[1:] == ('-b', '*!*@h0.example') for m in msgs))
        self.assertTrue(any(m.args[1:] == ('+b', '*!*@foo.host') for m in msgs))
        self.assertTrue(entries['*!*@h0.example']['lifted'])
        self.assertFalse(entries['*!*@foo.host']['lifted'])

    def testRotationReleasesATimedBanEarly(self):
        entries = self._fullListOfOurBans()
        entries['*!*@h0.example']['expire_at'] = time.time() + 3600
        entries['*!*@h0.example']['expire_mode'] = 'full'
        msgs = self._takeAll(self.assertNotError('chantools add foo r'))
        self.assertRegex(msgs[-1].args[1], r'released timed ban \*!\*@h0\.example early')
        self.assertTrue(any(m.args[1:] == ('-b', '*!*@h0.example') for m in msgs))
        self.assertNotIn('*!*@h0.example', entries)

    def testRotationOnlyLiftsAPermanentIrcOnlyEntry(self):
        entries = self._fullListOfOurBans()
        entries['*!*@h0.example']['expire_at'] = time.time() + 3600
        entries['*!*@h0.example']['expire_mode'] = 'irc_only'
        self._takeAll(self.assertNotError('chantools add foo r'))
        self.assertTrue(entries['*!*@h0.example']['lifted'])
        self.assertIsNone(entries['*!*@h0.example']['expire_at'])

    def testRotationNeverTouchesForeignBans(self):
        self._isupport(maxlist={'b': 1})
        self.irc.state.channels[self.channel].bans.add('*!*@set.by.an.op')
        msgs = self._takeAll(self.assertNotError('chantools add foo r'))
        self.assertEqual(self._modeLines(msgs, '-b'), [])
        self.assertRegex(msgs[-1].args[1], 'ban list is full')

    def testRotationCanBeTurnedOff(self):
        self._fullListOfOurBans()
        with conf.supybot.plugins.ChanTools.rotateBans.context(False):
            msgs = self._takeAll(self.assertNotError('chantools add foo r'))
        self.assertEqual(self._modeLines(msgs, '-b'), [])
        self.assertRegex(msgs[-1].args[1], 'ban list is full')

    def testJoinRotatesToo(self):
        entries = self._fullListOfOurBans()
        self._cb()._internal_add(self.channel, '*!*@bad.host', 'someop', 'r',
                                 is_bot_cmd=True)
        entries['*!*@bad.host']['lifted'] = True
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix='x!y@bad.host'))
        msgs = self._takeAll()
        self.assertTrue(any(m.args[1:] == ('-b', '*!*@h0.example') for m in msgs))
        self.assertTrue(any(m.args[1:] == ('+b', '*!*@bad.host') for m in msgs))
        self.assertEqual(self._kicked(msgs), ['x'])

    # -- Taking over from Blacklist ------------------------------------

    def testOldCommandNameStillWorks(self):
        self.assertNotError('blacklist add foo somereason')
        self._drain()
        self.assertRegexp('blacklist list', r'\[1\].*somereason')
        self.assertNotError('blacklist exempt add baz!*@*')
        self.assertRegexp('blacklist exempt list', r'baz!\*@\*')
        self.assertResponse('blacklist net list', 'Network blacklist is empty.')
        self.assertRegexp('help blacklist add', 'Adds a mask')

    def testRefusesToLoadNextToBlacklist(self):
        class FakeIrc:
            def getCallback(self, name):
                return object() if name == 'Blacklist' else None
        self.assertRaises(callbacks.Error, type(self._cb()), FakeIrc())

    def testUnloadCancelsOnlyOurTimers(self):
        self._takeAll(self.assertNotError('chantools timer foo 60 spamming'))
        name = self._cb()._event_name('channel', self.channel, 1)
        self.assertIn(name, schedule.schedule.events)
        schedule.addEvent(lambda: None, time.time() + 3600, name='SomeoneElse:1')
        try:
            self._cb()._stopBans()
            self.assertNotIn(name, schedule.schedule.events)
            self.assertIn('SomeoneElse:1', schedule.schedule.events)
        finally:
            schedule.removeEvent('SomeoneElse:1')

    def testImportsBlacklistBansAndSettings(self):
        data = str(conf.supybot.directories.data)
        old = os.path.join(data, 'Blacklist', 'blacklist.json')
        new = os.path.join(data, 'ChanTools', 'imported.json')
        os.makedirs(os.path.dirname(old), exist_ok=True)
        db = {'channels': {self.channel: {'next_id': 8, 'exempt': [], 'entries': {
                  '*!*@old.host': {'id': 7, 'adder': 'op', 'created_at': 1,
                                   'reason': 'r', 'is_bot_cmd': True,
                                   'expire_at': None, 'expire_mode': None}}}},
              'net': {'next_id': 1, 'entries': {}, 'exempt': ['a!*@*']}}
        with open(old, 'w') as f:
            json.dump(db, f)
        prefix = 'supybot.plugins.Blacklist.'
        settings = {'banTimerExpiry': '77', 'banTimerExpiry.#other': '88',
                    'banTimerExpiry.:test.#other': '99',
                    'banReason': 'Go away: now', 'nosuchsetting': 'x',
                    'maskNumber': '999'}
        for k, v in settings.items():
            registry._cache[prefix + k] = v
        schedule.addEvent(lambda: None, time.time() + 3600,
                          name='Blacklist:channel:%s:7' % self.channel)
        ours = conf.supybot.plugins.ChanTools
        migrate = sys.modules[type(self._cb()).__module__
                              .rsplit('.', 1)[0] + '.migrate']
        try:
            self.assertTrue(migrate.fromBlacklist(new))
            with open(new) as f:
                self.assertEqual(json.load(f), db)
            self.assertTrue(os.path.exists(old))
            self.assertEqual(ours.banTimerExpiry(), 77)
            self.assertEqual(ours.banTimerExpiry.get('#other')(), 88)
            self.assertEqual(
                ours.banTimerExpiry.get(':test').get('#other')(), 99)
            self.assertEqual(ours.banReason(), 'Go away: now')
            # Out of range: reported and skipped.
            self.assertEqual(ours.maskNumber(), 2)
            saved = [n for n, _ in ours.getValues(getChildren=True)]
            self.assertIn('supybot.plugins.ChanTools.banTimerExpiry.#other', saved)
            self.assertNotIn('Blacklist:channel:%s:7' % self.channel,
                             schedule.schedule.events)
            # Only ever once.
            ours.banTimerExpiry.setValue(5)
            self.assertFalse(migrate.fromBlacklist(new))
            self.assertEqual(ours.banTimerExpiry(), 5)
        finally:
            for k in settings:
                registry._cache.pop(prefix + k, None)
            ours.banTimerExpiry.unregister(':test')
            ours.banTimerExpiry.unregister('#other')
            ours.banTimerExpiry.setValue(30)
            ours.banReason.setValue('User has been banned from the channel.')
            os.remove(old)
            os.remove(new)

    # -- The c* commands -----------------------------------------------

    def _entries(self):
        return self._cb()._get_channel_bucket(self.channel)['entries']

    def testParseTime(self):
        parse = self._cb()._parseTime
        for token, minutes in (('30m', 30), ('2h', 120), ('7D', 10080),
                               ('1w', 10080), ('1h30m', 90), ('3', None),
                               ('0m', None), ('2hours', None), ('spam', None)):
            self.assertEqual(parse(token), minutes, token)

    def testCbanWithTimeIsTemporary(self):
        msgs = self._takeAll(self.assertNotError('cban foo 2h being rude'))
        self.assertEqual(self._kicked(msgs), ['foo'])
        e = self._entries()['*!*@foo.host']
        self.assertEqual((e['reason'], e['expire_mode']), ('being rude', 'full'))
        self.assertAlmostEqual(e['expire_at'], time.time() + 7200, delta=10)

    def testCbanWithoutTimeIsStored(self):
        self._takeAll(self.assertNotError('cban foo 3 warnings already'))
        e = self._entries()['*!*@foo.host']
        self.assertEqual((e['reason'], e['expire_mode']),
                         ('3 warnings already', 'irc_only'))

    def testCbanTakesChannelAndForceInAnyOrder(self):
        for i, start in enumerate(('%s --force', '--force %s')):
            self._takeAll(self.assertNotError(
                'cban %s *!u%d@some.host' % (start % self.channel, i)))
            self.assertIn('*!u%d@some.host' % i, self._entries())

    def testCbansAndCunban(self):
        self._takeAll(self.assertNotError('cban foo needle'))
        self.assertRegexp('cbans', r'\[1\].*needle')
        self.assertRegexp('cbans needle', r'\[1\]')
        self.assertResponse('cbans nothere', 'No matching entries found.')
        self._takeAll(self.assertNotError('cunban 1'))
        self.assertResponse('cbans', 'List is empty.')

    def testCeditban(self):
        self._takeAll(self.assertNotError('cban foo first'))
        self.assertNotError('ceditban 1 second reason')
        e = self._entries()['*!*@foo.host']
        self.assertEqual((e['reason'], e['expire_mode']), ('second reason', 'irc_only'))
        self.assertNotError('ceditban 1 1d')
        e = self._entries()['*!*@foo.host']
        self.assertEqual((e['reason'], e['expire_mode']), ('second reason', 'full'))
        self.assertAlmostEqual(e['expire_at'], time.time() + 86400, delta=10)
        self.assertNotError('ceditban 1 5m third')
        self.assertEqual(self._entries()['*!*@foo.host']['reason'], 'third')
        self.assertError('ceditban 99 5m')
        self.assertRegexp('ceditban 1', 'mask|ID')

    def testNetOption(self):
        self._takeAll(self.assertNotError('cban --net foo 2h netreason'))
        e = self._cb().db['net']['entries']['*!*@foo.host']
        self.assertEqual((e['reason'], e['expire_mode']), ('netreason', 'full'))
        self.assertNotError('ceditban --net 1 1d better')
        self.assertEqual(e['reason'], 'better')
        self.assertRegexp('cbans --net', 'better')
        self.assertResponse('cbans', 'List is empty.')
        self._takeAll(self.assertNotError('cunban --net 1'))
        self.assertResponse('cbans --net', 'Network blacklist is empty.')

    def testCexempt(self):
        self.assertNotError('cexempt foo')
        self.assertResponse('cexempts', 'foo: *!*@foo.host')
        self.assertError('cban foo nope')
        self.assertNotError('cexempt Mimi *!*@a.host')
        self.assertResponse('cexempts mimi', 'Mimi: *!*@a.host')
        self.assertNotError('cunexempt foo')
        self.assertResponse('cexempts', 'Mimi: *!*@a.host')
        self.assertError('cexempt nobodyhere')
        self.assertNotError('cexempt --net foo')
        self.assertResponse('cexempts --net', 'foo: *!*@foo.host')
        self.assertNotError('cunexempt --net foo')

    def testCkick(self):
        msgs = self._takeAll(self.assertNotError('ckick foo out'))
        self.assertEqual(self._kicked(msgs), ['foo'])

    def testCommandsNeedTheirCapability(self):
        self._takeAll(self.assertNotError('cban foo r'))
        self._takeAll(self.assertNotError('cban --net x!*@* r'))
        # Test mode grants every capability, except to a __no_testcap__ host.
        for i, cmd in enumerate(('cban bar!*@*', 'cban bar!*@* 2h', 'cunban 1', 'cbans',
                    'cbaninfo 1', 'ceditban 1 hacked', 'ckick foo', 'cexempt foo',
                    'cunexempt foo', 'cexempts', 'cflood', 'cflood preset strict',
                    'cbadword add xyz', 'cbadwords', 'cban --net bar!*@*',
                    'cban --net bar!*@* 2h', 'cunban --net 1', 'cbans --net',
                    'ceditban --net 1 hacked', 'cexempt --net foo',
                    'cunexempt --net foo', 'cexempts --net')):
            # A new host each time, or the bot's flood limit kicks in.
            m = self.getMsg(cmd, frm='s%d!s@s%d.__no_testcap__.host' % (i, i))
            self.assertIn('capability', m.args[1], cmd)
            self._drain()
        self.assertEqual([e['reason'] for e in self._entries().values()], ['r'])
        self.assertEqual([e['reason'] for e in
                          self._cb().db['net']['entries'].values()], ['r'])

    # -- Lists: notices, links, pages ----------------------------------

    def _notices(self, command, **kwargs):
        msgs = self._takeAll(self.getMsg(command, **kwargs))
        for m in msgs:
            self.assertEqual((m.command, m.args[0]), ('NOTICE', self.nick), m)
        return [m.args[1] for m in msgs]

    def _noPaste(self):
        return conf.supybot.plugins.ChanTools.pastebinUrl.context('')

    def _publicUrl(self, url='https://bot.example/chantools/'):
        return conf.supybot.plugins.ChanTools.publicUrl.context(url)

    def testListsGoByNoticeToTheAsker(self):
        self._takeAll(self.assertNotError('cban foo r'))
        self._takeAll(self.assertNotError('cexempt a!*@*'))
        for cmd in ('cbans', 'cbans foo', 'cbans nothing', 'cbaninfo 1',
                    'cexempts', 'chantools list', 'chantools search foo'):
            self.assertEqual(len(self._notices(cmd)), 1, cmd)

    def testListsCanStayInTheChannel(self):
        self._takeAll(self.assertNotError('cban foo r'))
        with conf.supybot.plugins.ChanTools.listsByNotice.context(False):
            m = self.getMsg('cbans')
        self.assertEqual((m.command, m.args[0]), ('PRIVMSG', self.channel))

    def testRefusalsNamingMasksAreNotices(self):
        self._takeAll(self.assertNotError('cban *!*@*.example wide'))
        self.assertRegex(self._notices('cban *!*@a.example')[0], 'already covered')

    def testLongListWithoutLinkOrPasteComesInPages(self):
        self._storeBans(12)
        entries = self._entries()
        for i, e in enumerate(entries.values()):
            e['created_at'] = 1000 + i
        with self._noPaste():
            lines = self._notices('cbans')
            self.assertRegex(lines[0], r'^%s has 12 bans\. Page 1/3:$' % self.channel)
            self.assertEqual(len(lines), 7)
            self.assertIn('h11.example', lines[1])      # newest first
            self.assertRegex(lines[-1], r'cbans --page 2$')
            lines = self._notices('cbans --page 3')
            self.assertEqual(len(lines), 3)             # header and the last two
            self.assertIn('h0.example', lines[-1])
            self.assertRegex(self._notices('cbans --page 99')[0], 'Page 3/3')
            self.assertRegex(self._notices('cbans example')[-1],
                             r'cbans --page 2 example$')
            self.assertRegex(self._notices('cbans h1')[0], r'\[2\].*h1\.example')
        self.assertRegexp('cbans --page x', 'number')

    def testFailedUploadFallsBackToPages(self):
        self._storeBans(6)
        with conf.supybot.plugins.ChanTools.pastebinUrl.context(
                'http://127.0.0.1:1/'):
            self.assertRegex(self._notices('cbans')[0], 'Page 1/2')

    def testLongListGetsAPrivateLink(self):
        self._storeBans(6)
        self._entries()['*!*@h0.example']['reason'] = '<script>alert(1)</script>'
        with self._publicUrl():
            lines = self._notices('cbans')
            self.assertEqual(len(lines), 1)
            self.assertRegex(lines[0], r'has 6 bans\. Full list, for 15 minutes: '
                             r'https://bot\.example/chantools/l/[\w-]{24}$')
            path = lines[0].split('/chantools', 1)[1]
            cb = self._cb()
            status, page, private = cb._webPage(path)
            self.assertEqual((status, private), (200, True))
            self.assertIn('h5.example', page)
            self.assertNotIn('<script>alert', page)
            self.assertEqual(cb._webPage(path[:-1])[0], 404)
            self.assertEqual(cb._webPage('/l/')[0], 404)
            code = path.rsplit('/', 1)[1]
            cb._webLists[code] = (time.time() - 1, page)
            status, page, _ = cb._webPage(path)
            self.assertEqual(status, 404)
            self.assertNotIn('h5.example', page)

    def testOldLinksAreDropped(self):
        with self._publicUrl():
            cb = self._cb()
            for i in range(cb._MAX_LISTS + 5):
                cb._makeListPage('t', ('Mask',), [['x']])
            self.assertEqual(len(cb._webLists), cb._MAX_LISTS)
            for code, (_, page) in list(cb._webLists.items()):
                cb._webLists[code] = (0, page)
            cb._makeListPage('t', ('Mask',), [['x']])
            self.assertEqual(len(cb._webLists), 1)

    def testHelpPageCoversEveryCommandAndNoBans(self):
        self._takeAll(self.assertNotError('cban foo secretreason'))
        cb = self._cb()
        page = cb._webPage('/chantools')[1]
        self.assertEqual(page, cb._webPage('/')[1])
        ours = [c for c in cb.listCommands() if c.startswith('c')
                and c not in ('clear', 'chelp')]
        self.assertGreater(len(ours), 8)
        for name in ours:
            self.assertRegex(page, r'<h3>[^<]*%s</h3>' % name)
        self.assertNotIn('foo.host', page)
        self.assertNotIn('secretreason', page)

    def testPagesFollowPublicUrl(self):
        cb = self._cb()
        self.assertFalse(cb._webHooked)
        with self._publicUrl():
            self.assertTrue(cb._webHooked)
            self.assertRegexp('chelp', r'https://bot\.example/chantools/$')
        self.assertFalse(cb._webHooked)
        self.assertNotRegexp('chelp', 'http')

    def testPagesOverHttp(self):
        import http.client
        import http.server
        web = sys.modules[type(self._cb()).__module__.rsplit('.', 1)[0] + '.web']
        callback = web.WebCallback()
        callback._plugin = self._cb()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                for name in ('send_response', 'send_header', 'end_headers',
                             'rfile', 'wfile', 'headers'):
                    setattr(callback, name, getattr(self, name, None))
                callback.doGet(self, '/' + self.path.split('/', 2)[-1])

            def log_message(self, *args):
                pass
        server = http.server.HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            self._storeBans(6)
            with self._publicUrl():
                path = '/chantools' + self._notices('cbans')[0].split('/chantools')[1]
            for path, status, private in (('/chantools', 200, False),
                                          ('/chantools/', 200, False),
                                          (path, 200, True),
                                          ('/chantools/l/nope', 404, True)):
                c = http.client.HTTPConnection(*server.server_address)
                c.request('GET', path)
                r = c.getresponse()
                body = r.read().decode()
                self.assertEqual(r.status, status, path)
                self.assertEqual(r.getheader('X-Robots-Tag') is not None, private)
                self.assertIn("default-src 'none'",
                              r.getheader('Content-Security-Policy'))
                self.assertNotIn('{nonce}', body)
                if status == 200:
                    nonce = r.getheader('Content-Security-Policy') \
                        .split("'nonce-")[1].split("'")[0]
                    self.assertIn('<script nonce="%s">' % nonce, body)
                c.close()
        finally:
            server.shutdown()
            server.server_close()

    # -- Flood protection and bad words --------------------------------

    def _someone(self, nick, host):
        """Joins someone the bot doesn't know; test mode trusts the rest."""
        prefix = '%s!u@%s.__no_testcap__.host' % (nick, host)
        self.irc.feedMsg(ircmsgs.join(self.channel, prefix=prefix))
        return prefix

    def _say(self, prefix, text, build=ircmsgs.privmsg):
        self.irc.feedMsg(build(self.channel, text, prefix=prefix))

    def _setup(self, *commands):
        self._botIsOpped()
        for command in commands:
            self._takeAll(self.assertNotError(command))

    def testFloodSettings(self):
        self._botIsOpped()
        self.assertRegexp('cflood', 'off.*cflood preset normal')
        self.assertRegexp('cflood chan 8:10', r'chan 8:10 \(warn,kick,ban 30m\)')
        self.assertRegexp('cflood nick 3:60 ban 1h', r'nick 3:60 \(ban 1h\)')
        self.assertRegexp('cflood massjoin 5:10 lock 3m', r'massjoin 5:10 \(lock 3m\)')
        self.assertNotRegexp('cflood nick off', r'nick 3:60')
        self.assertRegexp('cflood preset strict', r'chan 5:8 .*Off: kick, deop\.')
        self.assertRegexp('cflood off', r': off\.')
        for bad in ('chan 1:10', 'chan 8', 'chan 8:0', 'chan 8:10 explode',
                    'chan 8:10 ban soon', 'chan 8:10 ban,kick',
                    'chan 8:10 kick,', 'chan 8:10 kick,lock',
                    'chan 8:10 warn,warn,warn,warn,warn,ban', 'massjoin 5:10 lock soon', 'nosuch 8:10', 'preset wild',
                    'massjoin 5:10 kick', 'chan 8:10 lock'):
            self.assertError('cflood ' + bad)
        self.irc.state.channels[self.channel].ops.discard(self.irc.nick)
        self.assertRegexp('cflood preset normal', "not an op")

    def testFloodKicksThenBans(self):
        self._setup('cflood chan 3:10 kick,ban')
        bad = self._someone('bad', 'one')
        for i in range(2):
            self._say(bad, 'line %d' % i)
        self.assertEqual(self._takeAll(), [])
        self._say(bad, 'line 3')
        self._say(bad, 'still on its way')
        msgs = self._takeAll()
        self.assertEqual([m.command for m in msgs], ['KICK'])
        self.assertIn('3 lines from one host in 10 seconds', msgs[0].args[2])
        bad = self._someone('bad', 'one')
        for i in range(3):
            self._say(bad, 'again %d' % i)
        msgs = self._takeAll()
        self.assertEqual(self._kicked(msgs), ['bad'])
        self.assertEqual(len(self._modeLines(msgs, '+b')), 1)
        e = self._entries()['*!*@one.__no_testcap__.host']
        self.assertEqual(e['expire_mode'], 'full')
        self.assertAlmostEqual(e['expire_at'], time.time() + 1800, delta=10)

    def testLadderSyntax(self):
        self._botIsOpped()
        for given, shown in (
                ('warn,kick,ban 1h', 'warn,kick,ban 1h'),
                ('WARN, kick , ban 1h30m', 'warn,kick,ban 1h30m'),
                ('warn,ban', 'warn,ban 30m'),
                ('warn,warn,kick', 'warn,warn,kick'),
                ('warn,kick 1h', 'warn,kick'),          # no ban: time ignored
                ('kick 2d', 'kick'),
                ('ban 2d', 'ban 2d')):
            self.assertRegexp('cflood chan 8:10 ' + given,
                              r'chan 8:10 \(%s\)' % shown)

    def _act(self, cb, prefix, rule):
        """One offence; returns what the bot did about it."""
        cb._handled.clear()
        cb._punish(self.irc, self.channel, 'bad', prefix, 'r', rule, ('kick',))
        msgs = self._takeAll()
        return 'ban' if self._modeLines(msgs, '+b') else \
            {'KICK': 'kick', 'NOTICE': 'warn'}[msgs[0].command]

    def testLadderMemory(self):
        self._setup()
        cb = self._cb()
        rule = {'steps': ['warn', 'kick', 'ban'], 'minutes': 1440}
        bad = self._someone('bad', 'one')
        def pass_(minutes):
            for k, v in cb._offences.items():
                cb._offences[k] = [t - minutes * 60 for t in v]
        self.assertEqual(self._act(cb, bad, rule), 'warn')
        pass_(59)
        self.assertEqual(self._act(cb, bad, rule), 'kick')
        pass_(2)    # the warning is forgotten, the kick isn't
        self.assertEqual(self._act(cb, bad, rule), 'kick')
        self.assertEqual(self._act(cb, bad, rule), 'ban')
        pass_(1440 + 59)    # back from a day's ban, not a first offender
        self.assertEqual(self._act(cb, bad, rule), 'ban')
        pass_(1440 + 61)
        self.assertEqual(self._act(cb, bad, rule), 'warn')
        other = self._someone('bad', 'two')
        self.assertEqual(self._act(cb, other, rule), 'warn')

    def testPasteIsWarnedOnceNotKicked(self):
        self._setup('cflood preset normal')
        newbie = self._someone('newbie', 'one')
        log = ['starting unrealircd', 'loading modules', 'error in line 12',
               'set::cloak-keys missing', 'see the documentation', 'aborting now']
        for i in range(24):
            self._say(newbie, '%d %s' % (i * 7919, log[i % 6][i % 5:]))
        msgs = self._takeAll()
        self.assertEqual([m.command for m in msgs], ['NOTICE'])
        # The pause is over and they carry on: the full limit applies again.
        self._cb()._handled.clear()
        for i in range(7):
            self._say(newbie, log[i % 6] + ' %d' % i)
        self.assertEqual(self._takeAll(), [])
        self._say(newbie, 'one more')
        self.assertEqual(self._kicked(self._takeAll()), ['newbie'])

    def testFloodersTakingTurnsAreBothCaught(self):
        self._setup('cflood chan 3:10 kick,ban')
        a, b = self._someone('a', 'one'), self._someone('b', 'two')
        for i in range(3):
            self._say(a, 'a%d' % i)
            self._say(b, 'b%d' % i, ircmsgs.notice)
        self.assertEqual(self._kicked(self._takeAll()), ['a', 'b'])

    def testOldLinesDontCount(self):
        self._setup('cflood chan 3:10')
        cb = self._cb()
        bad = self._someone('bad', 'one')
        self._say(bad, '1')
        self._say(bad, '2')
        for hits in cb._hits.values():
            for i, (t, v) in enumerate(hits):
                hits[i] = (t - 11, v)
        self._say(bad, '3')
        self.assertEqual(self._takeAll(), [])

    def testFloodSparesOpsExemptAndTrusted(self):
        self._setup('cflood chan 2:10', 'cexempt *!*@good.__no_testcap__.host')
        op, good = self._someone('op', 'three'), self._someone('good', 'good')
        self.irc.state.channels[self.channel].ops.add('op')
        for who in (op, good, 'foo!foouser@foo.host', self.irc.prefix):
            for i in range(4):
                self._say(who, 'x%d' % i)
        self.assertEqual(self._takeAll(), [])

    def testNothingHappensWithoutOps(self):
        self._setup('cflood chan 2:10', 'cbadword add darn kick')
        self.irc.state.channels[self.channel].ops.discard(self.irc.nick)
        bad = self._someone('bad', 'one')
        for i in range(4):
            self._say(bad, 'darn')
        self.assertEqual(self._takeAll(), [])

    def testCtcpFloodAndActionsAreLines(self):
        self._setup('cflood ctcp 2:10', 'cflood chan 3:10 kick')
        a, b = self._someone('a', 'one'), self._someone('b', 'two')
        for i in range(2):
            self._say(a, '\x01VERSION\x01')
            self._say(b, '\x01ACTION waves %d\x01' % i)
        self.assertEqual(self._kicked(self._takeAll()), ['a'])
        self._say(b, '\x01ACTION waves again\x01')
        self.assertEqual(self._kicked(self._takeAll()), ['b'])

    def testRepeat(self):
        self._setup('cflood repeat 3:30')
        a = self._someone('a', 'one')
        for text in ('Hey', '\x02hey\x02', ' HEY '):
            self._say(a, text)
        self.assertEqual(self._kicked(self._takeAll()), ['a'])
        # Different people: long lines only.
        people = [self._someone('p%d' % i, 'h%d' % i) for i in range(4)]
        for p in people:
            self._say(p, 'lol')
        self.assertEqual(self._takeAll(), [])
        for p in people:
            self._say(p, 'visit example.com for free coins')
        self.assertEqual(self._kicked(self._takeAll()), ['p2', 'p3'])

    def testRepeatCatchesChangingLines(self):
        self._setup('cflood repeat 4:30')
        bots = [self._someone('b%d' % i, 'h%d' % i) for i in range(4)]
        junk = ['kxqzv', '48213', 'plomw', 'zzzzz', 'qwert', '90777', 'abcde']
        # A wave of 4 bots is over after 7 lines, chat in between or not.
        chatter = self._someone('human', 'home')
        for i, bot in enumerate(bots + bots[:3]):
            self._say(bot, 'join #freecoins now for free bitcoin ' + junk[i])
            self._say(chatter, ['hi all', 'what is this', 'ops?', 'thanks',
                                'finally', 'so many', 'bots'][i])
        self.assertEqual(self._kicked(self._takeAll()), ['b0', 'b1', 'b2', 'b3'])

    def testRepeatLeavesNormalChatAlone(self):
        self._setup('cflood repeat 4:30')
        user = self._someone('user', 'one')
        for distro in ('ubuntu', 'debian', 'fedora'):
            self._say(user, 'how do i install the plugin on %s?' % distro)
        for text in ('good morning everyone, how are you?',
                     'did anyone see the game last night',
                     'i need help with my unrealircd config'):
            self._say(user, text)
        self.assertEqual(self._takeAll(), [])

    def testRepeatSimilarityIsConfigurable(self):
        self._setup('cflood repeat 3:30')
        value = conf.supybot.plugins.ChanTools.repeatSimilarity
        self.assertRaises(registry.InvalidRegistryValue, value.set, '20')
        user = self._someone('user', 'one')
        with value.context(100):
            for word in ('one', 'two', 'six'):
                self._say(user, 'visit example.com for free coins ' + word)
            self.assertEqual(self._takeAll(), [])
        self._say(user, 'visit example.com for free coins ten')
        self.assertEqual(self._kicked(self._takeAll()), ['user'])

    def testComparingLinesIsBounded(self):
        protect = sys.modules[type(self._cb()).__module__
                              .rsplit('.', 1)[0] + '.protect']
        # Same letters, other order: the slowest kind to compare.
        lines = [('ab' * 60)[i % 50:] + ('ba' * 60)[:i % 50] + str(i)
                 for i in range(500)]
        start = time.time()
        similar = protect.similarTo('ba' * 200, 85)
        for line in lines:
            similar(line)
        self.assertLess(time.time() - start, .5)
        self.assertTrue(similar('ba' * 200))

    def testNickAndJoinFlood(self):
        self._setup('cflood nick 2:60', 'cflood join 3:60')
        host = 'one.__no_testcap__.host'
        self._someone('n0', 'one')
        self.irc.feedMsg(ircmsgs.nick('n1', prefix='n0!u@' + host))
        self.irc.feedMsg(ircmsgs.nick('n2', prefix='n1!u@' + host))
        self.assertEqual(self._kicked(self._takeAll()), ['n2'])
        for i in range(3):
            c = self._someone('cycler', 'two')
            self.irc.feedMsg(ircmsgs.part(self.channel, prefix=c))
        self.assertIn('*!*@two.__no_testcap__.host', self._entries())

    def testKickAndDeopFlood(self):
        self._setup('cflood kick 2:10', 'cflood deop 2:10')
        rogue = self._someone('rogue', 'one')
        for nick in ('x', 'y'):
            self._someone(nick, nick)
        self.irc.state.channels[self.channel].ops.update(('rogue', 'x', 'y'))
        for _ in range(2):  # the same person twice is one
            self.irc.feedMsg(ircmsgs.deop(self.channel, 'x', prefix=rogue))
        self.assertEqual(self._takeAll(), [])
        self.irc.feedMsg(ircmsgs.deop(self.channel, 'y', prefix=rogue))
        self.assertEqual(self._kicked(self._takeAll()), ['rogue'])
        self._someone('rogue', 'one')
        self.irc.feedMsg(ircmsgs.kick(self.channel, 'x,y', prefix=rogue))
        self.assertEqual(self._kicked(self._takeAll()), ['rogue'])

    def testOpCaughtByABanRuleIsKickedToo(self):
        self._setup('cflood kick 2:10 ban 5m')
        rogue = self._someone('rogue', 'one')
        self.irc.state.channels[self.channel].ops.add('rogue')
        for nick in ('x', 'y'):
            self._someone(nick, nick)
            self.irc.feedMsg(ircmsgs.kick(self.channel, nick, prefix=rogue))
        msgs = self._takeAll()
        self.assertEqual(self._kicked(msgs), ['rogue'])
        self.assertEqual(len(self._modeLines(msgs, '+b')), 1)

    def testMassJoinLocksAndUnlocks(self):
        self._setup('cflood massjoin 3:10 lock 2m')
        for i in range(5):
            self._someone('j%d' % i, 'h%d' % i)
        msgs = self._takeAll()
        self.assertEqual([m.args for m in msgs if m.command == 'MODE'],
                         [(self.channel, '+i')])
        cb = self._cb()
        lock = cb._get_channel_bucket(self.channel)['lock']
        self.assertAlmostEqual(lock['until'], time.time() + 120, delta=5)
        self.assertIn('ChanTools:unlock:' + self.channel, schedule.schedule.events)
        cb._unlock(self.irc.network, self.channel)      # too early
        self.assertEqual(self._takeAll(), [])
        # Over, but the bot lost its ops: lifted when it gets them back.
        lock['until'] = time.time() - 1
        self.irc.state.channels[self.channel].ops.discard(self.irc.nick)
        cb._unlock(self.irc.network, self.channel)
        self.assertEqual(self._takeAll(), [])
        self._opBot()
        self.assertEqual([m.args for m in self._takeAll()], [(self.channel, '-i')])
        self.assertNotIn('lock', cb._get_channel_bucket(self.channel))

    def testMassJoinLeavesALockedChannelAlone(self):
        self._setup('cflood massjoin 2:10')
        self.irc.state.channels[self.channel].setMode('i', None)
        for i in range(3):
            self._someone('j%d' % i, 'h%d' % i)
        self.assertEqual(self._takeAll(), [])

    def testNetsplitIsNotAMassJoin(self):
        self._setup('cflood massjoin 3:10')
        people = [self._someone('j%d' % i, 'h%d' % i) for i in range(2)]
        self._cb()._hits.clear()
        people += [self._someone('k%d' % i, 'g%d' % i) for i in range(2)]
        self._cb()._hits.clear()
        for p in people:
            self.irc.feedMsg(ircmsgs.quit('irc.a.net irc.b.net', prefix=p))
        for p in people:
            self.irc.feedMsg(ircmsgs.join(self.channel, prefix=p))
        self.assertEqual(self._takeAll(), [])

    def testLockModeRefusesDangerousModes(self):
        value = conf.supybot.plugins.ChanTools.lockMode
        for bad in ('i', '+b', '+o', '+k', '-i', '+i x', ''):
            self.assertRaises(registry.InvalidRegistryValue, value.set, bad)
        with value.context('+iR'):
            self.assertEqual(value(), '+iR')

    def testBadwordPatterns(self):
        protect = sys.modules[type(self._cb()).__module__
                              .rsplit('.', 1)[0] + '.protect']
        def hit(pattern, text):
            return bool(protect.compileWord(pattern)
                        .search(protect.plainText(text)))
        for pattern, text, expected in (
                ('fuck', 'what the fuck?', True),
                ('fuck', 'FUCK', True),
                ('fuck', '*fuck*', True),
                ('fuck', '_fuck_', True),
                ('fuck', '\x0304fu\x02ck\x0f!', True),
                ('fuck', '\uff46\uff55\uff43\uff4b', True),
                ('fuck', 'motherfucker', False),
                ('fuck', 'fucking', False),
                ('fuck*', 'fucking hell', True),
                ('fuck*', 'motherfucker', False),
                ('*fuck*', 'motherfucker', True),
                ('*fuck*', 'what the fuck?', True),
                ('f?ck', 'fxck', True),
                ('f?ck', 'fck', False),
                ('ass', 'class password', False),
                ('*ass*', 'class', True),
                ('free bitcoin', 'get FREE - bitcoin now', True),
                ('free bitcoin', 'bitcoin is free', False),
                ('\u00e7\u00e3o', 'C\u00c3O \u00c7\u00c3O', True),
                ('c++', 'i like c++ a lot', True)):
            self.assertEqual(hit(pattern, text), expected, (pattern, text))
        # Must not take forever on a line made to be hard to match.
        start = time.time()
        for pattern in ('*a*a*a*a*a*b', '*a*a*a* *a*a*b', '*a?a*a?a*b'):
            for text in ('a' * 450, 'a ' * 225, 'aa ' * 150):
                hit(pattern, text)
        self.assertLess(time.time() - start, 1)

    def testBadwordWarnsKicksBans(self):
        with conf.supybot.plugins.ChanTools.warnPause.context(0):
            self._badwordLadder()

    def _badwordLadder(self):
        self._setup('cbadword add *fuck*')
        bad = self._someone('bad', 'one')
        self._say(bad, 'hello')
        self.assertEqual(self._takeAll(), [])
        self._say(bad, 'what the fuck?')
        m, = self._takeAll()
        self.assertEqual((m.command, m.args[0]), ('NOTICE', 'bad'))
        self._say(bad, '\x01ACTION says fuck\x01')
        self.assertEqual(self._kicked(self._takeAll()), ['bad'])
        bad = self._someone('bad', 'one')
        self._say(bad, 'motherfucker')
        self.assertEqual(len(self._modeLines(self._takeAll(), '+b')), 1)
        self.assertRegexp('cbadwords', r'\*fuck\* \(warn,kick,ban 30m, 3 hits\)')

    def testBadwordCommands(self):
        self._setup('cbadword add Free  Bitcoin ban 1d', 'cbadword add spam kick')
        self.assertRegexp('cbadwords',
                          r'free bitcoin \(ban 1d, 0 hits\) \| spam \(kick, 0 hits\)')
        self.assertRegexp('cbadword test get free bitcoin', r'matches free bitcoin \(ban 1d')
        self.assertRegexp('cbadword test nothing here', 'matches nothing')
        self.assertNotError('cbadword del SPAM')
        self.assertError('cbadword del spam')
        for bad in ('add *', 'add a', 'add a*b*c*d*e*f*g*h', 'explode x', 'add'):
            self.assertError('cbadword ' + bad)
        replies = [m.args[1] for m in self._takeAll(self.getMsg('cbadword add *ass*'))]
        self.assertRegex(replies[-1], 'innocent words')
        bad = self._someone('bad', 'one')
        self._say(bad, 'FREE bitcoin')
        self._takeAll()
        self.assertAlmostEqual(self._entries()['*!*@one.__no_testcap__.host']
                               ['expire_at'], time.time() + 86400, delta=10)

    def testBadwordsOnLeave(self):
        self._setup('cbadword add darn ban 5m')
        for on in (False, True):
            with conf.supybot.plugins.ChanTools.badwordsOnLeave.context(on):
                bad = self._someone('bad', 'one')
                self.irc.feedMsg(ircmsgs.quit('Quit: darn', prefix=bad))
            msgs = self._takeAll()
            self.assertEqual(len(self._modeLines(msgs, '+b')), int(on))
            self.assertEqual(self._kicked(msgs), [])

    def testSharedHostGetsAKickNotABan(self):
        self._setup('cbadword add darn ban')
        people = [self._someone('w%d' % i, 'webchat') for i in range(7)]
        self._say(people[0], 'darn')
        msgs = self._takeAll()
        self.assertEqual(self._kicked(msgs), ['w0'])
        self.assertEqual(self._modeLines(msgs, '+b'), [])

    def testAutomaticBanKeepsAStoredOne(self):
        self._setup('cbadword add darn ban 5m')
        bad = self._someone('bad', 'one')
        mask = '*!*@one.__no_testcap__.host'
        self._cb()._internal_add(self.channel, mask, 'someop', 'stored', is_bot_cmd=True)
        self._say(bad, 'darn')
        self.assertEqual(self._kicked(self._takeAll()), ['bad'])
        e = self._entries()[mask]
        self.assertEqual((e['adder'], e['reason']), ('someop', 'stored'))
        self.assertNotEqual(e['expire_mode'], 'full')

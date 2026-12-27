###
# Copyright (c) 2026, TehPeGaSuS
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the above copyright notice and
# this list of conditions are retained. See plugin.py for the full licence.
###

from supybot import conf, ircmsgs, schedule
from supybot.test import *

CHAN = '#need'


class Helpers:
    _people = 0     # already in the channel, besides the bot

    def setUp(self):
        super().setUp()
        self.cfg = conf.supybot.plugins.ChanNeed
        self.net = conf.supybot.networks.get(self.irc.network)
        self.net.channels().add(CHAN)
        self._undo = []
        self._set(self.cfg.enabled.get(CHAN), True)
        # Jumping ahead in time would look like a ping timeout.
        self._set(conf.supybot.protocols.irc.ping, False)
        self.irc.feedMsg(self._line('376 %s :End of /MOTD'))
        self._sent()

    def tearDown(self):
        for value, old in reversed(self._undo):
            value.setValue(old)
        self.net.channels().discard(CHAN)
        super().tearDown()

    def _line(self, text):
        return ircmsgs.IrcMsg(':irc.example ' + (text % self.irc.nick if '%s' in text else text))

    def _set(self, value, new):
        self._undo.append((value, value()))
        value.setValue(new)

    def _ask(self, *names):
        for name in names:
            self._set(self.cfg.ask.get(name).get(CHAN), True)

    def _sent(self):
        """What was sent, without the queries Limnoria makes after a join."""
        out = []
        m = self.irc.takeMsg()
        while m is not None:
            if m.command not in ('WHO', 'PING') and not (m.command == 'MODE' and len(m.args) < 3
                                                         and m.args[-1] in (CHAN, 'b', '+b')):
                out.append(' '.join((m.command,) + tuple(m.args)))
            m = self.irc.takeMsg()
        return out

    def _fail(self, numeric):
        self.irc.feedMsg(self._line(numeric + ' %s ' + CHAN + ' :Cannot join channel'))
        return self._sent()

    def _after(self, seconds):
        timeFastForward(seconds)
        schedule.run()
        return self._sent()

    def _joined(self, modes=None):
        self.irc.feedMsg(ircmsgs.join(CHAN, prefix=self.irc.prefix))
        if self._people:
            self.irc.feedMsg(self._line('353 %s = ' + CHAN + ' :' +
                                        ' '.join('user%d' % i for i in range(self._people))))
        if modes:
            self.irc.feedMsg(self._line('324 %s ' + CHAN + ' ' + modes))
        return self._sent()

    def _mode(self, change, by='someone!u@h', nick=None):
        self.irc.feedMsg(ircmsgs.mode(CHAN, (change, nick or self.irc.nick), prefix=by))
        return self._sent()


class ChanNeedTestCase(Helpers, PluginTestCase):
    plugins = ('ChanNeed', 'Channel', 'Admin', 'Config')

    # ---- getting in -------------------------------------------------

    def testRetriesWithLongerWaits(self):
        self.assertEqual(self._fail('474'), [])
        for wait in (60, 120, 240, 480, 600, 600, 600):
            self.assertEqual(self._after(wait - 2), [], wait)
            self.assertEqual(self._after(3), ['JOIN ' + CHAN], wait)
            self.assertEqual(self._fail('474'), [])

    def testStopsOnceIn(self):
        self._fail('474')
        self._after(61)
        self._joined()
        self.assertEqual(self._after(3000), [])

    def testStopsWhenToldToPart(self):
        self._fail('474')
        self.assertNotError('part ' + CHAN)
        self.assertEqual(self._after(61), [])
        self.assertEqual(self._after(3000), [])

    def testChannelNotInTheListIsLeftAlone(self):
        self.net.channels().discard(CHAN)
        self._ask('unban')
        self.assertEqual(self._fail('474'), [])
        self.assertEqual(self._after(3000), [])

    def testDoesNothingUnlessEnabled(self):
        self.assertFalse(self.cfg.enabled._default)
        self._set(self.cfg.enabled.get(CHAN), False)
        self._ask('op', 'unban', 'invite')
        self.assertEqual(self._fail('474'), [])
        self.assertEqual(self._after(3000), [])
        self._joined()
        self.assertEqual(self._after(10), [])
        self._mode('+o')
        self.assertEqual(self._mode('-o'), [])
        self.assertRegexp('channeed status', 'not waiting')
        self.assertRegexp('channeed retry ' + CHAN, 'ChanNeed.enabled on')

    def testStopsWhenDisabledMeanwhile(self):
        self._fail('474')
        self._set(self.cfg.enabled.get(CHAN), False)
        self.assertEqual(self._after(3000), [])

    def testRetryOff(self):
        self._set(self.cfg.retry.get(CHAN), False)
        self._fail('474')
        self.assertEqual(self._after(3000), [])

    def testKeepsTryingWhenTheServerIsSilent(self):
        self._fail('474')
        self.assertEqual(self._after(61), ['JOIN ' + CHAN])
        self.assertEqual(self._after(601), ['JOIN ' + CHAN])

    def testAsksThenJoins(self):
        self._ask('unban', 'invite', 'limit', 'key')
        for numeric, command in (('474', 'UNBAN'), ('473', 'INVITE'), ('471', 'INVITE'), ('475', 'INVITE')):
            self.assertEqual(self._fail(numeric), ['CS %s %s' % (command, CHAN)])
            self.assertEqual(self._after(4), ['JOIN ' + CHAN])
            # Still refused: wait before asking again.
            self.assertEqual(self._fail(numeric), [])
            self.assertEqual(self._after(50), [])
            self.assertEqual(self._after(10), ['JOIN ' + CHAN])
            self.assertEqual(self._fail(numeric), ['CS %s %s' % (command, CHAN)])
            self._after(4)
            self._joined()
            self.irc.feedMsg(ircmsgs.part(CHAN, prefix=self.irc.prefix))
            self._after(5000)

    def testBanFightIsSlowedDown(self):
        self._ask('unban')
        self.assertEqual(self._fail('474'), ['CS UNBAN ' + CHAN])
        self._after(4)
        self._joined()
        self.irc.feedMsg(ircmsgs.kick(CHAN, self.irc.nick, prefix='op!u@h'))
        self._sent()
        self.assertEqual(self._fail('474'), [])
        self.assertEqual(self._after(60), ['JOIN ' + CHAN])
        self.assertEqual(self._fail('474'), ['CS UNBAN ' + CHAN])

    def testRequestIsASingleArgument(self):
        # `CS UNBAN :#need` would reach ChanServ as a channel named :#need.
        self._ask('unban')
        self.irc.feedMsg(self._line('474 %s ' + CHAN + ' :Banned'))
        m = self.irc.takeMsg()
        self.assertEqual((m.command, m.args), ('CS', ('UNBAN ' + CHAN,)))
        self.irc.feedMsg(self._line('421 %s CS :Unknown command'))
        m = self.irc.takeMsg()
        self.assertEqual((m.command, m.args), ('CHANSERV', ('UNBAN ' + CHAN,)))

    def testOwnCommands(self):
        self._ask('unban')
        self._set(self.cfg.commands.unban, 'PRIVMSG X@services.example :UNBAN %channel% *!*@%host%')
        host = self.irc.prefix.split('@')[1]
        self.assertEqual(self._fail('474'), ['PRIVMSG X@services.example UNBAN %s *!*@%s' % (CHAN, host)])

    def testEmptyCommandNeverAsks(self):
        self._ask('unban')
        self._set(self.cfg.commands.unban, '')
        self.assertEqual(self._fail('474'), [])
        self.assertEqual(self._after(61), ['JOIN ' + CHAN])

    def testFallsBackToChanserv(self):
        self._ask('unban')
        self._fail('474')
        self.irc.feedMsg(self._line('421 %s CS :Unknown command'))
        self.assertEqual(self._sent(), ['CHANSERV UNBAN ' + CHAN])
        self.irc.feedMsg(self._line('421 %s CHANSERV :Unknown command'))
        self.assertEqual(self._sent(), [])
        self._after(4)
        self._fail('474')
        self._after(61)
        self.assertEqual(self._fail('474'), ['CHANSERV UNBAN ' + CHAN])

    def testReconnectStartsAfresh(self):
        self._fail('474')
        self.irc.feedMsg(self._line('001 %s :Welcome'))
        self.assertEqual([m for m in self._after(3000) if m.startswith('JOIN')], [])

    # ---- the mode that kept us out ----------------------------------

    def _enter(self, why, numeric, modes):
        self._ask(why)
        self._fail(numeric)
        self._after(4)
        self._joined(modes)
        out = self._mode('+o', by='ChanServ!s@s')
        return out + self._after(6)

    def testModeIsLeftByDefault(self):
        self.assertEqual(self._enter('invite', '473', '+nti'), [])

    def testRemoveInvite(self):
        self._set(self.cfg.afterInvite.get(CHAN), 'remove')
        self.assertEqual(self._enter('invite', '473', '+nti'), ['MODE %s -i' % CHAN])

    def testNothingToRemove(self):
        self._set(self.cfg.afterInvite.get(CHAN), 'remove')
        self.assertEqual(self._enter('invite', '473', '+nt'), [])

    def testRaiseLimit(self):
        self._set(self.cfg.afterLimit.get(CHAN), 'raise')
        self._people = 34
        self.assertEqual(self._enter('limit', '471', '+ntl 30'), ['MODE %s +l 45' % CHAN])

    def testRaiseNeverLowersTheLimit(self):
        self._set(self.cfg.afterLimit.get(CHAN), 'raise')
        self.assertEqual(self._enter('limit', '471', '+ntl 60'), [])

    def testReplaceKeyAndRememberIt(self):
        self._set(self.cfg.afterKey.get(CHAN), 'replace')
        self._set(self.cfg.newKey.get(CHAN), 'fresh')
        self._set(self.net.channels.key.get(CHAN), 'stale')
        self.assertEqual(self._enter('key', '475', '+ntk secret'),
                         ['MODE %s -k secret' % CHAN, 'MODE %s +k fresh' % CHAN])
        self.assertEqual(self.net.channels.key.get(CHAN)(), 'fresh')

    def testModeWaitsForOp(self):
        self._set(self.cfg.afterInvite.get(CHAN), 'remove')
        self._ask('invite', 'op')
        self._fail('473')
        self._after(4)
        self._joined('+i')
        self.assertEqual(self._after(6), ['CS OP ' + CHAN])
        self.assertEqual(self._mode('+o', by='ChanServ!s@s'), ['MODE %s -i' % CHAN])

    # ---- op ---------------------------------------------------------

    def testAsksForOpWhenDeopped(self):
        self._ask('op')
        self._joined()
        self._mode('+o')
        self.assertEqual(self._after(6), [])
        self.assertEqual(self._mode('-o'), ['CS OP ' + CHAN])
        # Opped and deopped again at once: no rush.
        self._mode('+o')
        self.assertEqual(self._mode('-o'), [])
        self.assertEqual(self._after(61), ['CS OP ' + CHAN])
        # No answer: ask again, less and less often.
        self.assertEqual(self._after(100), [])
        self.assertEqual(self._after(21), ['CS OP ' + CHAN])
        self._mode('+o')
        self.assertEqual(self._after(3000), [])

    def testOpIsOffByDefaultAndIgnoresOthers(self):
        self._joined()
        self._mode('+o')
        self.assertEqual(self._mode('-o'), [])
        self._ask('op')
        self.assertEqual(self._mode('-o', nick='bob'), [])
        self._mode('+o')
        self.assertEqual(self._mode('-o', by=self.irc.prefix), [])

    # ---- commands ---------------------------------------------------

    def testStatusAndRetry(self):
        self.assertRegexp('channeed status', 'not waiting')
        self._fail('474')
        self.assertRegexp('channeed status', r"#need \(can't join: I'm banned; next try in \d+s\)")
        self.irc.feedMsg(ircmsgs.privmsg(self.irc.nick, 'channeed retry ' + CHAN, prefix=self.prefix))
        self.assertIn('JOIN ' + CHAN, self._sent())
        self._joined()
        self.assertRegexp('channeed retry ' + CHAN, 'ask.op on')
        self._mode('+o')
        self.assertRegexp('channeed retry ' + CHAN, 'already in')
        self._set(self.cfg.enabled.get('#other'), True)
        self.assertRegexp('channeed retry #other', "isn't in my channel list")

    def testReloadPicksUpWhereItWas(self):
        self._fail('474')
        self.irc.getCallback('ChanNeed').die()
        self.assertEqual(self._after(61), [])
        cb = self.irc.getCallback('ChanNeed')
        cb.__init__(self.irc)
        self.assertEqual(self._after(4), ['JOIN ' + CHAN])


class ChanNeedWithServicesTestCase(Helpers, PluginTestCase):
    """With Limnoria's Services plugin, which already asks ChanServ about
    bans and invites."""
    plugins = ('ChanNeed', 'Channel', 'Admin', 'Config', 'Services')

    def testNothingIsAskedTwice(self):
        self._ask('unban', 'limit')
        self.assertEqual(self._fail('474'), ['PRIVMSG ChanServ unban ' + CHAN])
        # Joins by itself, whatever language ChanServ answers in.
        self.assertEqual(self._after(4), ['JOIN ' + CHAN])

    def testAsksWhatServicesDoesNot(self):
        self._ask('limit')
        self.assertEqual(self._fail('471'), ['CS INVITE ' + CHAN])

    def testOwnCommandIsStillUsed(self):
        self._ask('unban')
        self._set(self.cfg.commands.unban, 'PRIVMSG X :UNBAN %channel%')
        self.assertIn('PRIVMSG X UNBAN ' + CHAN, self._fail('474'))


# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:

###
# Copyright (c) 2026, TehPeGaSuS
# All rights reserved. See plugin.py for the licence.
###

import io
import json
import os
import tempfile
import threading
import time
import urllib.error
from unittest import mock

from supybot.test import *
from supybot import conf

from . import plugin

KEY = 'SECRETKEY123'


class HoroscopeTestCase(ChannelPluginTestCase):
    plugins = ('Horoscope', 'Config', 'Utilities')
    config = {'supybot.reply.whenAddressedBy.chars': '@'}

    def setUp(self):
        super().setUp()
        g = conf.supybot.plugins.Horoscope
        g.apiKey.setValue(KEY)
        g.dailyLimit.setValue(90)
        g.refreshHours.setValue(8)
        g.cooldown.setValue(0)
        g.enabled.setValue(True)
        g.fullReply.setValue(True)
        g.maxLines.setValue(3)
        self.cb = self.irc.getCallback('Horoscope')
        self.cb.store = plugin.Store(
            os.path.join(tempfile.mkdtemp(), 'x', 'h.json'))
        self.urls = []
        self.answer = None
        p = mock.patch.object(plugin.urllib.request, 'urlopen', self._open)
        p.start()
        self.addCleanup(p.stop)

    def _open(self, request, timeout=None):
        self.urls.append(request.full_url)
        if isinstance(self.answer, Exception):
            raise self.answer
        if self.answer is not None:
            return io.BytesIO(self.answer)
        return io.BytesIO(json.dumps({
            'ok': True, 'type': 'daily', 'language': 'english', 'sign': 'Leo',
            'title': 'Leo Horoscope for Tuesday, December 22, 2026',
            'link': 'https://fyf.example/leo.html', 'white_label': '',
            'content': 'Text %i &amp; <b>more</b>.\n\x02Bye.'
            % len(self.urls)}).encode())

    def _age(self, key, seconds):
        self.cb.store.data['cache'][key]['fetched'] -= seconds

    def testHoroscope(self):
        self.assertResponse('horoscope LEO', 'Leo Horoscope for Tuesday, '
                            'December 22, 2026 :: https://fyf.example/leo.html'
                            ' :: Text 1 & more. Bye.')
        self.assertIn('type=daily&sign=leo&format=json&apikey=' + KEY,
                      self.urls[0])

    def testFormat(self):
        with conf.supybot.plugins.Horoscope.format.context(
                '[$sign] $content ($link) $nope'):
            self.assertResponse('horoscope leo', '[Leo] Text 1 & more. Bye. '
                                '(https://fyf.example/leo.html) $nope')

    def _lines(self, words, command='horoscope leo', checkSize=True):
        self.answer = json.dumps({
            'ok': True, 'title': 'T', 'link': 'L',
            'content': ' '.join('é%i' % i for i in range(words))}).encode()
        self.cb.store.data['cache'].clear()
        # Not getMsg, it removes the nick prefix.
        self.irc.feedMsg(ircmsgs.privmsg(
            self.channel, '@' + command, prefix=self.prefix))
        msgs = []
        end = time.time() + 1
        while time.time() < end:
            drivers.run()
            m = self.irc.takeMsg()
            if m:
                msgs.append(m)
            time.sleep(0.01)
        if checkSize:
            for m in msgs:
                sent = ':%s@%s %s' % (
                    self.irc.prefix.split('@')[0], 'h' * 63, m)
                self.assertLessEqual(len(sent.encode()), 512)
        return [m.args[1] for m in msgs]

    def testFullReply(self):
        with conf.supybot.reply.withNickPrefix.context(True):
            lines = self._lines(200)
        self.assertIn(len(lines), (2, 3))
        self.assertTrue(lines[0].startswith(self.nick + ': T :: L :: é0 é1 '))
        self.assertFalse(lines[1].startswith(self.nick))
        for line in lines:
            self.assertEqual(line, line.strip())
        # nothing lost, no word cut
        words = ' '.join(lines).split()
        self.assertEqual(words[5:], ['é%i' % i for i in range(200)])

    def testFullReplyStopsAtMaxLines(self):
        lines = self._lines(1000)
        self.assertEqual(len(lines), 3)
        self.assertRegex(lines[-1], 'é\\d+…$')
        with conf.supybot.plugins.Horoscope.maxLines.context(1):
            self.assertEqual(len(self._lines(1000)), 1)

    def testWithoutFullReply(self):
        with conf.supybot.plugins.Horoscope.fullReply.context(False):
            lines = self._lines(200, checkSize=False)
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], 'more message')

    def testNested(self):
        # Limnoria splits this one itself, and can be a byte over.
        lines = self._lines(200, 'echo [horoscope leo]', checkSize=False)
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], 'more message')

    def testEntryWithOtherFields(self):
        self.cb.store.data['cache']['leo'] = {
            'fetched': time.time(), 'sections': [['', 'old']]}
        self.assertRegexp('horoscope leo', 'Text 1')

    def testAskingAgainCostsNothing(self):
        for i in range(5):
            self.assertRegexp('horoscope leo', 'Text 1')
        self.assertEqual(len(self.urls), 1)
        self.assertRegexp('horoscope aries', 'Text 2')

    def testRefresh(self):
        noon = 1798027200 // 86400 * 86400 + 12 * 3600
        with mock.patch.object(plugin.time, 'time', lambda: noon):
            fresh = self.cb._isFresh
            self.assertTrue(fresh({'fetched': noon - 7 * 3600}))
            self.assertFalse(fresh({'fetched': noon - 9 * 3600}))
        just = noon - 12 * 3600 + 60        # 00:01 UTC
        with mock.patch.object(plugin.time, 'time', lambda: just):
            self.assertFalse(fresh({'fetched': just - 120}))

    def testNoSignOrUnknownSign(self):
        self.assertRegexp('horoscope', '^Use \x02@horoscope <sign>\x02, for '
                          'example \x02@horoscope leo\x02. Signs: aries, .*pisces')
        self.assertRegexp('horoscope dragon', '^I don\'t know the sign "dragon". Use \x02@')
        self.assertRegexp('horoscope leo love', 'the sign "leo love"')
        self.assertEqual(self.urls, [])

    def testDailyLimit(self):
        with conf.supybot.plugins.Horoscope.dailyLimit.context(2):
            self.assertRegexp('horoscope leo', 'Text')
            self.assertRegexp('horoscope aries', 'Text')
            self.assertRegexp('horoscope virgo', 'used all my horoscope requests')
            self.assertRegexp('horoscope leo', 'Text 1')
            # survives a restart
            self.cb.store = plugin.Store(self.cb.store.path)
            self.assertRegexp('horoscope virgo', 'used all')
            self.assertEqual(len(self.urls), 2)
            self.cb.store.data['requests']['day'] = '2020-01-01'
            self.assertRegexp('horoscope virgo', 'Text 3')

    def testFailure(self):
        self.answer = OSError('down')
        self.assertRegexp('horoscope leo', "can't get the Leo horoscope")
        self.assertRegexp('horoscope leo', "can't get")
        self.assertEqual(len(self.urls), 1)     # no hammering
        self.answer = None
        self.cb.failures.clear()
        self.assertRegexp('horoscope leo', 'Text 2')
        self._age('leo', 2 * 86400)
        self.answer = b'<html>oops'
        self.assertRegexp('horoscope leo', 'December 22, 2026 :: .* :: Text 2')

    def testNoKey(self):
        with conf.supybot.plugins.Horoscope.apiKey.context(''):
            self.assertRegexp('horoscope leo', 'need a FindYourFate API key')
        self.assertRegexp('horoscope leo', 'Text 1')

    def testKeyIsNeverShown(self):
        url = 'https://x/?apikey=' + KEY
        logged = []
        with mock.patch.object(self.cb.log, 'warning',
                               lambda s, *a: logged.append(s % a)):
            for e in (urllib.error.HTTPError(url, 401, url, {}, None),
                      urllib.error.URLError(url), ValueError(url)):
                self.answer = e
                self.cb.failures.clear()
                self.assertNotRegexp('horoscope leo', KEY)
        self.assertEqual(len(logged), 3)
        self.assertNotIn(KEY, ' '.join(logged))
        self.assertIn('HTTP 401', logged[0])
        self.assertNotRegexp('help horoscope', KEY)
        self.assertNotRegexp('config plugins.Horoscope.apiKey', KEY,
                             frm='alice!a@__no_testcap__.example')

    def testCooldown(self):
        with conf.supybot.plugins.Horoscope.cooldown.context(10):
            self.assertRegexp('horoscope leo', 'Text')
            m = self.getMsg('horoscope leo')
            self.assertEqual(m.command, 'NOTICE')
            self.assertEqual(m.args[0], self.nick)
            self.assertRegex(m.args[1], 'wait \\d+ s, then use \x02@horoscope leo\x02')
            self.cb.lastUse.clear()
            self.assertRegexp('horoscope leo', 'Text 1')

    def testDisabled(self):
        with conf.supybot.plugins.Horoscope.enabled.context(False):
            self.assertNoResponse('horoscope leo', timeout=1)

    def testSimultaneousRequestsFetchOnce(self):
        threads = [threading.Thread(target=self.cb._get, args=('leo',))
                   for i in range(8)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(len(self.urls), 1)


# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:

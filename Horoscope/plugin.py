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

"""
Horoscope: "horoscope <sign>", from the FindYourFate API (needs a key). They
are saved to disk, so the number of requests doesn't depend on how often
people ask.
"""

import os
import re
import json
import time
import string
import threading
import urllib.error
import urllib.parse
import urllib.request

from supybot import callbacks, conf, ircutils, utils
from supybot.commands import wrap, optional
try:
    from supybot.i18n import PluginInternationalization
    _ = PluginInternationalization('Horoscope')
except ImportError:
    _ = lambda x: x


SIGNS = ('aries', 'taurus', 'gemini', 'cancer', 'leo', 'virgo', 'libra',
         'scorpio', 'sagittarius', 'capricorn', 'aquarius', 'pisces')

TIMEOUT = 15
MAX_BYTES = 512 * 1024
HOST_LENGTH = 63        # longest host a server shows
RETRY_AFTER = 300       # seconds before trying again after a failure

MESSAGES = {
    'usage': 'Use %(cmd)s, for example %(example)s. Signs: %(signs)s.',
    'unknown': 'I don\'t know the sign "%(word)s". ',
    'failed': "I can't get the %(sign)s horoscope right now, try again in a "
              'few minutes.',
    'limit': 'I have used all my horoscope requests for today, try %(sign)s '
             'again tomorrow.',
    'nokey': 'Horoscopes need a FindYourFate API key, and the bot owner has '
             'not set one yet.',
    'wait': 'Please wait %(seconds)i s, then use %(cmd)s again.',
}


def clean(html):
    """HTML to one line of plain text, without IRC control characters."""
    text = ' '.join(utils.web.htmlToText(html).split())
    return re.sub(r'[\x00-\x1f\x7f]', '', text)


def today(now=None):
    return time.strftime('%Y-%m-%d', time.gmtime(now))


class FetchError(Exception):
    """`kind` is a key of MESSAGES. The text never contains the URL, which
    has the API key in it."""
    def __init__(self, kind, detail=''):
        super().__init__(detail or kind)
        self.kind = kind


def download(url):
    request = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (compatible; Limnoria)'})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as fd:
            return fd.read(MAX_BYTES)
    except urllib.error.HTTPError as e:
        raise FetchError('failed', 'HTTP %s' % e.code) from None
    except Exception as e:
        raise FetchError('failed', type(e).__name__) from None


def parse(data):
    """Returns {'title', 'link', 'content'}."""
    try:
        d = json.loads(data.decode('utf-8', 'replace'))
        horoscope = {k: clean(d[k]) for k in ('title', 'link', 'content')}
        ok = d.get('ok') and horoscope['title'] and horoscope['content']
    except Exception:
        ok = False
    if not ok:
        raise FetchError('failed', 'unexpected answer')
    return horoscope


class Store(object):
    """Saved horoscopes and today's request count, in a JSON file."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = {}
        try:
            if os.path.exists(path):
                with open(path, 'r', encoding='utf-8') as f:
                    self.data = json.load(f)
        except Exception as e:
            callbacks.log.error('Horoscope: cannot load %s: %s', path, e)
        if not isinstance(self.data, dict):
            self.data = {}
        self.data.setdefault('cache', {})
        self.data.setdefault('requests', {'day': '', 'count': 0})

    def save(self):
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, self.path)

    def get(self, key):
        with self.lock:
            entry = self.data['cache'].get(key)
            # skip entries saved by a version with other fields
            return entry if entry and 'content' in entry else None

    def put(self, key, horoscope):
        with self.lock:
            entry = dict(horoscope, fetched=time.time())
            self.data['cache'][key] = entry
            self.save()
            return entry

    def spend(self, limit):
        """Counts one request. False when today's budget is used up."""
        with self.lock:
            r = self.data['requests']
            if r['day'] != today():
                r['day'], r['count'] = today(), 0
            if r['count'] >= limit:
                return False
            r['count'] += 1
            self.save()
            return True


class Horoscope(callbacks.Plugin):
    """Daily horoscopes: "horoscope <sign>"."""
    threaded = True

    def __init__(self, irc):
        super().__init__(irc)
        self.store = Store(conf.supybot.directories.data.dirize(
            os.path.join('Horoscope', 'horoscopes.json')))
        self.fetchLock = threading.Lock()
        self.failures = {}      # sign -> (time, FetchError)
        self.lastUse = {}       # (network, channel) -> time

    ##########
    # Getting horoscopes

    def _isFresh(self, entry):
        now = time.time()
        return today(entry['fetched']) == today(now) and \
            now - entry['fetched'] < self.registryValue('refreshHours') * 3600

    def _fetch(self, sign):
        key = self.registryValue('apiKey').strip()
        if not key:
            raise FetchError('nokey')
        if not self.store.spend(self.registryValue('dailyLimit')):
            raise FetchError('limit')
        return parse(download(
            'https://www.findyourfate.com/api/horoscope.php?' +
            urllib.parse.urlencode({'type': 'daily', 'sign': sign,
                                    'format': 'json', 'apikey': key})))

    def _get(self, sign):
        """Returns the saved or fetched entry. An old one is better than
        none, so FetchError is only raised when nothing was ever saved."""
        # One fetch at a time: two people asking for the same sign at once
        # must not cost two requests.
        with self.fetchLock:
            entry = self.store.get(sign)
            if entry and self._isFresh(entry):
                return entry
            (when, error) = self.failures.get(sign, (0, None))
            if time.time() - when >= RETRY_AFTER:
                try:
                    entry = self.store.put(sign, self._fetch(sign))
                    self.failures.pop(sign, None)
                    return entry
                except FetchError as e:
                    error = e
                    if e.kind == 'failed':
                        self.failures[sign] = (time.time(), e)
                    self.log.warning('Horoscope: no new %s: %s', sign, e)
            if entry:
                return entry
            raise error

    ##########
    # Replies

    def _command(self, irc, msg, args):
        """The exact command to type here, in bold."""
        prefix = ''
        if msg.channel:
            chars = conf.supybot.reply.whenAddressedBy.chars.getSpecific(
                network=irc.network, channel=msg.channel)()
            prefix = chars[0] if chars else irc.nick + ': '
        return ircutils.bold('%shoroscope %s' % (prefix, args))

    def _sendFull(self, irc, msg, text):
        """Sends the text as up to maxLines messages, without 'more'."""
        # Room for the nick prefix is kept on every line, only the first
        # one has it.
        length = 512 - irc._replyOverhead(msg, prefixNick=None)
        # Limnoria doesn't notice when our own host changes (cloak, vhost),
        # so leave room for the longest one.
        host = irc.prefix.rpartition('@')[2]
        length -= max(0, HOST_LENGTH - len(host))
        maximum = self.registryValue('maxLines', msg.channel, irc.network)
        lines = ircutils.wrap(text, length)
        if len(lines) > maximum:
            # Split again with room for the ellipsis.
            lines = ircutils.wrap(text, length - len('…'.encode()))[:maximum]
            lines[-1] = lines[-1].rstrip() + '…'
        for (i, line) in enumerate(lines):
            irc.reply(line.strip(), prefixNick=False if i else None,
                      noLengthCheck=True)

    def _usage(self, irc, msg, problem=''):
        irc.reply(problem + MESSAGES['usage'] % {
            'cmd': self._command(irc, msg, '<sign>'),
            'example': self._command(irc, msg, 'leo'),
            'signs': ', '.join(SIGNS)})

    def horoscope(self, irc, msg, args, text):
        """<sign>

        Shows today's horoscope for <sign>, for example leo.
        """
        channel = msg.channel
        if channel and not self.registryValue('enabled', channel, irc.network):
            return
        text = (text or '').strip()
        if not text:
            self._usage(irc, msg)
            return
        sign = text.lower()
        if sign not in SIGNS:
            self._usage(irc, msg, MESSAGES['unknown'] % {'word': text})
            return

        place = (irc.network, ircutils.toLower(channel)) if channel else None
        if place:
            cooldown = self.registryValue('cooldown', channel, irc.network)
            left = self.lastUse.get(place, 0) + cooldown - time.time()
            if left > 0:
                irc.reply(MESSAGES['wait'] % {
                    'seconds': int(left) + 1,
                    'cmd': self._command(irc, msg, sign)},
                    notice=True, private=True)
                return

        name = sign.capitalize()
        try:
            entry = self._get(sign)
        except FetchError as e:
            irc.reply(MESSAGES[e.kind] % {'sign': name})
            return
        if place:
            self.lastUse[place] = time.time()

        # An old horoscope needs no warning, the title has its date.
        template = self.registryValue('format', channel, irc.network)
        text = string.Template(template).safe_substitute(
            title=entry['title'], link=entry['link'],
            content=entry['content'], sign=name)
        # Another command that takes the output needs it in one piece.
        if self.registryValue('fullReply', channel, irc.network) and \
                not irc.nested:
            self._sendFull(irc, msg, text)
        else:
            irc.reply(text)
    horoscope = wrap(horoscope, [optional('text')])


Class = Horoscope


# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:

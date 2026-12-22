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

from supybot import conf, registry
try:
    from supybot.i18n import PluginInternationalization
    _ = PluginInternationalization("Horoscope")
except ImportError:
    _ = lambda x: x


def configure(advanced):
    conf.registerPlugin("Horoscope", True)


Horoscope = conf.registerPlugin('Horoscope')

conf.registerGlobalValue(Horoscope, 'apiKey',
    registry.String('', _("""FindYourFate API key. Set it in a private
    message."""), private=True))

conf.registerGlobalValue(Horoscope, 'dailyLimit',
    registry.NonNegativeInteger(90, _("""Most requests sent to FindYourFate
    per day (UTC). The free plan allows 100 per day and 3000 per month.""")))

conf.registerGlobalValue(Horoscope, 'refreshHours',
    registry.PositiveInteger(8, _("""A saved horoscope is fetched again on a
    new day (UTC), or when it is older than this many hours, in case the site
    had not updated yet. Only happens when someone asks.""")))

conf.registerChannelValue(Horoscope, 'enabled',
    registry.Boolean(True, _("""Whether the horoscope command works in this
    channel.""")))

conf.registerChannelValue(Horoscope, 'format',
    registry.String('$title :: $link :: $content', _("""What a horoscope
    looks like. Variables: $title, $link, $content and $sign.""")))

conf.registerChannelValue(Horoscope, 'fullReply',
    registry.Boolean(True, _("""Send a long horoscope as several messages at
    once, whatever supybot.reply.mores.instant says. If False, people use the
    'more' command for the rest.""")))

conf.registerChannelValue(Horoscope, 'maxLines',
    registry.PositiveInteger(3, _("""Most messages sent for one horoscope
    when fullReply is on. A longer one is cut and ends with "…".""")))

conf.registerChannelValue(Horoscope, 'cooldown',
    registry.NonNegativeInteger(10, _("""Seconds between two horoscopes in
    the same channel. 0 disables it.""")))


# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:

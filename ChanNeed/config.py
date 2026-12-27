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
    _ = PluginInternationalization('ChanNeed')
except ImportError:
    _ = lambda x: x


def configure(advanced):
    conf.registerPlugin('ChanNeed', True)


class LeaveRemove(registry.OnlySomeStrings):
    validStrings = ('leave', 'remove')


class LeaveRemoveRaise(registry.OnlySomeStrings):
    validStrings = ('leave', 'remove', 'raise')


class LeaveRemoveReplace(registry.OnlySomeStrings):
    validStrings = ('leave', 'remove', 'replace')


ChanNeed = conf.registerPlugin('ChanNeed')

conf.registerChannelValue(ChanNeed, 'enabled',
    registry.Boolean(False, _("""Whether the plugin does anything for this channel. The other settings only matter
    where this is on.""")))
conf.registerChannelValue(ChanNeed, 'retry',
    registry.Boolean(True, _("""Whether the bot keeps trying to join this channel, if it's in the bot's list, after
    a failed join.""")))
conf.registerNetworkValue(ChanNeed, 'retryInterval',
    registry.PositiveInteger(60, _("""Seconds until the second attempt (to join, or to be opped). The wait doubles
    after each attempt, up to retryMaxInterval.""")))
conf.registerNetworkValue(ChanNeed, 'retryMaxInterval',
    registry.PositiveInteger(600, _("""The longest wait, in seconds, between two attempts.""")))
conf.registerNetworkValue(ChanNeed, 'joinDelay',
    registry.PositiveInteger(3, _("""Seconds between asking services for an unban or invite and trying to join.""")))

conf.registerGroup(ChanNeed, 'ask')
conf.registerChannelValue(ChanNeed.ask, 'op',
    registry.Boolean(False, _("""Whether to ask services for op when the bot has none.""")))
conf.registerChannelValue(ChanNeed.ask, 'unban',
    registry.Boolean(False, _("""Whether to ask services for an unban when the bot is banned.""")))
conf.registerChannelValue(ChanNeed.ask, 'invite',
    registry.Boolean(False, _("""Whether to ask services for an invite when the channel is invite-only (+i).""")))
conf.registerChannelValue(ChanNeed.ask, 'limit',
    registry.Boolean(False, _("""Whether to ask services for an invite when the channel is full (+l).""")))
conf.registerChannelValue(ChanNeed.ask, 'key',
    registry.Boolean(False, _("""Whether to ask services for an invite when the channel has a key the bot doesn't
    know (+k).""")))

# The forms Anope and Atheme share: without a nick, they act on whoever asks.
conf.registerGroup(ChanNeed, 'commands')
for _name, _command in (('op', 'OP'), ('unban', 'UNBAN'), ('invite', 'INVITE'),
                        ('limit', 'INVITE'), ('key', 'INVITE')):
    conf.registerNetworkValue(ChanNeed.commands, _name,
        registry.String('CS %s %%channel%%' % _command, _("""The raw line sent to services for this request.
        %channel%, %nick% and %host% become the channel and the bot's own nick and host. Empty: never ask.""")))

conf.registerChannelValue(ChanNeed, 'afterInvite',
    LeaveRemove('leave', _("""What to do with +i once services let the bot in: 'leave' or 'remove'.""")))
conf.registerChannelValue(ChanNeed, 'afterLimit',
    LeaveRemoveRaise('leave', _("""What to do with +l once services let the bot in: 'leave', 'remove', or 'raise' it
    to leave newLimit free places.""")))
conf.registerChannelValue(ChanNeed, 'newLimit',
    registry.PositiveInteger(10, _("""How many free places to leave above the number of people in the
    channel when afterLimit is 'raise'.""")))
conf.registerChannelValue(ChanNeed, 'afterKey',
    LeaveRemoveReplace('leave', _("""What to do with +k once services let the bot in: 'leave', 'remove', or 'replace'
    it with newKey.""")))
conf.registerChannelValue(ChanNeed, 'newKey',
    registry.String('', _("""The key set when afterKey is 'replace' (empty: a random one). The bot remembers it for
    its next join."""), private=True))


# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:

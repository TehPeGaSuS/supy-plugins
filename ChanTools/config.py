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

from .bans import BanEngine

import re

from supybot import conf, registry
try:
    from supybot.i18n import PluginInternationalization
    _ = PluginInternationalization("ChanTools")
except:
    # Placeholder that allows to run the plugin on a bot
    # without the i18n module
    _ = lambda x: x

def configure(advanced):
    # This will be called by supybot to configure this module.  advanced is
    # a bool that specifies whether the user identified themself as an advanced
    # user or not.  You should effect your configuration by manipulating the
    # registry as appropriate.
    from supybot.questions import expect, anything, something, yn
    conf.registerPlugin("ChanTools", True)

class ManualBanMode(registry.OnlySomeStrings):
    validStrings = ('forget', 'remember', 'keep')

class BanmaskNumber(registry.Integer):
    def setValue(self, num):
        if num > max(BanEngine.banmasks):
            raise registry.InvalidRegistryValue(f"Number must be between 0 and {max(BanEngine.banmasks)}.")
        super().setValue(num)

class LockMode(registry.String):
    """Must be channel modes without a parameter, such as +i or +iR."""
    def setValue(self, s):
        # No list or parameter modes, and nothing that gives anyone status.
        if not re.fullmatch(r'\+[A-Za-z]{1,5}', s) or set(s) & set('beIklohvaqfjLH'):
            self.error()
        super().setValue(s)

class Percentage(registry.Integer):
    """Must be a number from 50 to 100."""
    def setValue(self, n):
        if not 50 <= n <= 100:
            self.error()
        super().setValue(n)

ChanTools = conf.registerPlugin('ChanTools')

conf.registerChannelValue(ChanTools, 'maxInlineEntries',
        registry.PositiveInteger(5, """Maximum number of entries to show directly on IRC. A longer list becomes a private link (publicUrl), a paste (pastebinUrl), or pages of this size."""))

conf.registerChannelValue(ChanTools, 'enabled',
        registry.Boolean(False, """Sets whether to enable the blacklist database in a channel."""))

conf.registerChannelValue(ChanTools, 'banlistExpiry',
        registry.PositiveInteger(180, """Sets the number of minutes before a ban is removed from the channel's banlist. Applies to
        entries made with `add` (the entry is kept and re-applied on a matching join) and to bans set by
        ops directly on IRC, as manualBans says."""))

conf.registerChannelValue(ChanTools, 'banTimerExpiry',
        registry.PositiveInteger(30, """Sets the number of minutes before a timed ban expires if none is given."""))

conf.registerChannelValue(ChanTools, 'maskNumber',
        BanmaskNumber(2, """Sets the default banmask number if none is given."""))

conf.registerChannelValue(ChanTools, 'banReason',
        registry.String("User has been banned from the channel.", """Sets the default blacklist message if none is given."""))

conf.registerChannelValue(ChanTools, 'addManualBans',
        registry.Boolean(True, """Sets whether to watch for channel bans directly added by users (not using the bot) to the database."""))

conf.registerChannelValue(ChanTools, 'manualBans',
        ManualBanMode('forget', """Sets what happens to a ban an op sets directly on IRC (needs addManualBans).
        'forget': after banlistExpiry minutes the +b is lifted and the entry dropped (like Eggdrop's dynamicbans
        on a user's ban). 'remember': the +b is lifted after banlistExpiry but the entry is kept and re-applied
        on the next matching join, exactly like an entry made with `add`; an op's -b only lifts it too, so use
        `delete` to get rid of it. 'keep': the +b is never lifted; an op's -b drops the entry."""))

conf.registerChannelValue(ChanTools, 'deleteOnManualUnban',
        registry.Boolean(False, """Sets whether an op's -b on IRC deletes the matching entry for good, even one made
        with `cban`. When off, those are kept and re-applied on the next matching join (a timed one
        until it expires)."""))

conf.registerChannelValue(ChanTools, 'trackExtbans',
        registry.Boolean(False, """Sets whether extended bans (~account:foo, $a:foo...) set on the channel are stored
        too (needs addManualBans). They are kept as they are, never expire or kick anyone, are set again if
        they went missing when the bot is opped, and are forgotten when an op removes them. `cbans` leaves
        them out; use `cbans extban`."""))

conf.registerChannelValue(ChanTools, 'kickOnSelfBan',
        registry.Boolean(True, """Sets whether to react to someone trying to ban the bot itself. The ban is always refused
        (commands) or removed again at once (a manual +b); this only controls the reaction: an IRC op with no
        account with the bot is kicked with kickOnSelfBanReason, while a user with #channel,op (or admin) on the bot
        just gets that message in the channel."""))

conf.registerChannelValue(ChanTools, 'kickOnSelfBanReason',
        registry.String("Nice try. The ban hammer doesn't swing at the one holding it.",
        """Sets the kick reason used when someone tries to ban the bot (see kickOnSelfBan). Users with #channel,op
        or admin on the bot are not kicked; the bot says this in the channel instead."""))

conf.registerChannelValue(ChanTools, 'enforceGlobal',
        registry.Boolean(False, """Sets whether this channel enforces the network-wide (net) blacklist:
        entries added with "net add"/"net timer" will be banned/kicked here, and joins are checked
        against the network blacklist in addition to this channel's own list."""))

conf.registerChannelValue(ChanTools, 'maxBanMatches',
        registry.NonNegativeInteger(5, """Sets how many people in the channel a new ban may match before
        add/timer (and net add/net timer, per enforcing channel) refuse it as too broad, e.g. a typo like
        *!*@*.com. Pass --force to go ahead anyway. 0 disables the check."""))

conf.registerChannelValue(ChanTools, 'rotateBans',
        registry.Boolean(True, """Sets whether a full channel ban list (ISUPPORT MAXLIST/MAXBANS) makes room for
        a new blacklist ban by lifting the least recently active ban this plugin set. A permanent entry stays in
        the blacklist and is re-applied on the next matching join; a timed one is released early, entry and
        all. Bans set outside the plugin are never touched. When off, or when there is nothing to lift, matching users are kicked without a +b."""))

conf.registerGlobalValue(ChanTools, 'netMaskNumber',
        BanmaskNumber(2, """Sets the default banmask number used for network-wide (net) blacklist entries."""))

conf.registerGlobalValue(ChanTools, 'netTimerExpiry',
        registry.PositiveInteger(30, """Sets the number of minutes before a "net timer" ban expires if none is given."""))

conf.registerChannelValue(ChanTools, 'lockMode',
        LockMode('+i', """Sets the channel mode(s) used to lock the channel against a mass join (cflood massjoin).
        +i keeps everyone out; if the network has a mode for registered users only, such as +r or +R, that one
        still lets regulars in."""))

conf.registerChannelValue(ChanTools, 'offenceMemory',
        registry.PositiveInteger(60, """Sets how many minutes an offence is remembered: another one in that time gets the
        next step (cflood, cbadword). After a ban it counts from the end of the ban."""))

conf.registerChannelValue(ChanTools, 'warnPause',
        registry.NonNegativeInteger(10, """Sets how many seconds someone is left alone after a warning, so they can read it, and
        lines that were already on their way don't get them kicked."""))

conf.registerChannelValue(ChanTools, 'repeatSimilarity',
        Percentage(85, """Sets how similar two lines have to be, in percent, to count as a repeat (cflood repeat).
        Spammers often change a word, a number or a link in each line. 100 only counts identical lines."""))

conf.registerChannelValue(ChanTools, 'badwordsOnLeave',
        registry.Boolean(False, """Sets whether bad words are also looked for in part and quit messages. As that person is
        already gone, only a ban is acted on; anything less just counts as an offence. It also isn't known any more
        whether they were an op on IRC, so ops without an account on the bot aren't spared."""))

conf.registerChannelValue(ChanTools, 'listsByNotice',
        registry.Boolean(True, """Sets whether lists of bans and exemptions, and other replies that show hosts, are sent
        by notice to whoever asked. When off they go where the command was used."""))

conf.registerGlobalValue(ChanTools, 'publicUrl',
        registry.String('', """The address ChanTools' web pages are reached at from outside, such as
        https://bot.example.com/chantools (the pages always live under /chantools on the bot's own HTTP server, see
        supybot.servers.http). Filling it in turns on the public help page and the private links for long lists;
        empty turns both off."""))

conf.registerGlobalValue(ChanTools, 'linkExpiry',
        registry.PositiveInteger(15, """Sets how many minutes the private link to a long list works."""))

conf.registerChannelValue(ChanTools, 'pastebinUrl',
        registry.String('https://dpaste.com/api/v2/', """URL of the paste service to use when a list is too long for IRC and publicUrl is not set.
        Empty for none: long lists are then shown in pages.
        Must accept multipart/form-data POST and return a plain URL in the response body.
        Set pastebinField and pastebinExtra to match."""))

conf.registerChannelValue(ChanTools, 'pastebinField',
        registry.String('content', """The form field name expected by the paste service:
        'content' for dpaste.com, 'file' for single_php_filehost and 0x0-style services. If the name has "file" in it
        the list is sent as a file, otherwise as text."""))

conf.registerChannelValue(ChanTools, 'pastebinExtra',
        registry.String('expiry_days=1', """Extra form fields for the paste service, as name=value separated by spaces.
        The default makes dpaste.com delete the list after a day."""))

# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:
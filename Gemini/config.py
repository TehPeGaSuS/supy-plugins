###
# Copyright (c) 2024, oddluck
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

    _ = PluginInternationalization("Gemini")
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

    conf.registerPlugin("Gemini", True)


Gemini = conf.registerPlugin("Gemini")
# This is where your configuration variables (if any) should go.  For example:
# conf.registerGlobalValue(Gemini, 'someConfigVariableName',
#     registry.Boolean(False, _("""Help for someConfigVariableName.""")))

conf.registerChannelValue(
    Gemini,
    "enabled",
    registry.Boolean(
        True,
        _("""Set False to disable the plugin, True to enable."""),
    ),
)

conf.registerChannelValue(
    Gemini,
    "api_key",
    registry.String(
        "",
        _("""Your GoogleAI API Key (required)"""),
        private=True,
    ),
)

conf.registerChannelValue(
    Gemini,
    "model",
    registry.String(
        "gemini-3.8-flash",
        _(
            """
            Gemini model to use, default: "gemini-3.8-flash". See
            https://ai.google.dev/gemini-api/docs/models for the current list.
            "gemini-flash-latest" always points at the newest Flash model.
            """
        ),
    ),
)


class ThinkingLevel(registry.OnlySomeStrings):
    validStrings = ("", "minimal", "low", "medium", "high")


conf.registerChannelValue(
    Gemini,
    "thinking_level",
    ThinkingLevel(
        "minimal",
        _(
            """
            How much the model thinks before answering (Gemini 3 models).
            Thinking tokens count towards max_tokens, so higher levels need a
            higher max_tokens or replies get cut short. "minimal" is not
            supported by Gemini 3 Pro models. Set to an empty string for
            models without thinking levels (Gemini 2.5 and older).
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "prompt",
    registry.String(
        "You are $botnick the IRC bot. Be brief, helpful. Keep each line of reply 400 characters or less. Do not prefix replies with your name.",
        _(
            """
            The prompt defining your bot's personality.
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "max_tokens",
    registry.PositiveInteger(
        200,
        _(
            """
            The maximum number of tokens to generate in the response
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "max_history",
    registry.Integer(
        50,
        _(
            """
            The maximum number of messages to keep in conversation history. 0 to disable.
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "nick_include",
    registry.Boolean(
        True,
        _(
            """
            Include user nicks in history/queries. Disabled will treat conversation as if from a single user.
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "nick_prefix",
    registry.Boolean(
        False,
        _(
            """
            Prefix nick on replies true/false...
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "nick_strip",
    registry.Boolean(
        True,
        _(
            """
            Prevent the bot from starting replies with a nick label, its own
            or someone else's ("nick: ", "* nick: ", "<nick> ").
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "error_reply",
    registry.Boolean(
        True,
        _(
            """
            Reply with a short error (busy, rate limited, timeout, bad API
            key...) when a command fails. Commands run directly always get
            the error; lines MessageParser turns into a command (nick
            mentions) get one at most every error_cooldown seconds.
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "error_cooldown",
    registry.NonNegativeInteger(
        600,
        _(
            """
            Seconds between error replies to lines MessageParser turns into
            a command (nick mentions), per channel, so a busy API doesn't
            spam the channel. 0 sends every error. Commands run directly
            always get their error.
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "timeout",
    registry.NonNegativeInteger(
        60,
        _(
            """
            Seconds to wait for Gemini before giving up and logging an error.
            0 waits forever (not recommended: a stalled request then hangs
            silently).
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "reply_intact",
    registry.Boolean(
        False,
        _(
            """
            Keep the answer's line breaks, one message per line. When False,
            the lines are joined with spaces into a single reply (still split
            when longer than one IRC line, see full_reply).
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "full_reply",
    registry.Boolean(
        True,
        _(
            """
            Send the whole answer at once, splitting long lines into several
            messages, instead of holding the rest back for the 'more' command
            (supybot.reply.mores.instant). supybot.reply.mores.maximum still
            caps the number of messages per answer.
            """
        ),
    ),
)

conf.registerChannelValue(
    Gemini,
    "search_api_key",
    registry.String(
        "",
        _(
            """
            API key used by the search command only. Google Search grounding
            needs a Google project with billing enabled, so this lets chat
            stay on a free project (api_key) while search uses a billed one.
            Empty uses api_key.
            """
        ),
        private=True,
    ),
)

conf.registerChannelValue(
    Gemini,
    "search_prompt",
    registry.String(
        "You are $botnick, an IRC bot answering with the help of Google "
        "Search. Search Google before answering anything that can change "
        "(weather, news, scores, prices, schedules, people's roles), even "
        "if earlier messages seem to answer it. Never say you will check or "
        "look something up: search, then give the answer in this reply. "
        "Give the facts plainly and neutrally, without jokes, apologies, "
        "insults or roleplay. Reply in plain text for IRC: no Markdown (no "
        "bold, headings, tables or bullet lists), no citation markers like "
        "[1], no footnotes and no URLs. "
        "Keep it short.",
        _(
            """
            System prompt for the search command, used instead of prompt so
            search answers stay factual whatever the bot's personality
            ($botnick works here too). Empty uses prompt.
            """
        ),
    ),
)

conf.registerGlobalValue(
    Gemini,
    "search_daily_limit",
    registry.NonNegativeInteger(
        150,
        _(
            """
            Maximum Google searches per day for the search command, across
            all networks, channels and keys (Google's days start at midnight
            Pacific time). A single answer can run several searches. 0
            disables searching. The default keeps a 31-day month under
            Google's 5,000 free searches a month.
            """
        ),
    ),
)

conf.registerGlobalValue(
    Gemini,
    "search_monthly_limit",
    registry.NonNegativeInteger(
        4800,
        _(
            """
            Maximum Google searches per month for the search command, across
            all networks, channels and keys. 0 disables searching. Keep it a
            bit under Google's 5,000 free searches a month, since the last
            answer before the limit can run a few searches.
            """
        ),
    ),
)

# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:

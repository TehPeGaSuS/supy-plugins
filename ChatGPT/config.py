###
# Copyright (c) 2023, oddluck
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

    _ = PluginInternationalization("ChatGPT")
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

    conf.registerPlugin("ChatGPT", True)


ChatGPT = conf.registerPlugin("ChatGPT")
# This is where your configuration variables (if any) should go.  For example:
# conf.registerGlobalValue(ChatGPT, 'someConfigVariableName',
#     registry.Boolean(False, _("""Help for someConfigVariableName.""")))

conf.registerChannelValue(
    ChatGPT,
    "enabled",
    registry.Boolean(
        True,
        _("""Set False to disable the plugin, True to enable."""),
    ),
)

conf.registerGlobalValue(
    ChatGPT,
    "api_key",
    registry.String(
        "",
        _("""Your OpenAI API Key (required)"""),
        private=True,
    ),
)

conf.registerGlobalValue(
    ChatGPT,
    "base_url",
    registry.String(
        "https://api.openai.com/v1/",
        _(
            """
            API server, for using a non-OpenAI model which has a compatible API, default: "https://api.openai.com/v1/"
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
    "prompt",
    registry.String(
        "You are $botnick the IRC bot. Be brief, helpful",
        _(
            """
            The prompt defining your bot's personality.
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
    "model",
    registry.String(
        "gpt-6-luna",
        _(
            """
            Model to use, default: "gpt-6-luna". See
            https://developers.openai.com/api/docs/models for the current
            list, or your provider's list when base_url points elsewhere.
            """
        ),
    ),
)


class ReasoningEffort(registry.OnlySomeStrings):
    validStrings = (
        "", "none", "minimal", "low", "medium", "high", "xhigh", "max",
    )


conf.registerChannelValue(
    ChatGPT,
    "reasoning_effort",
    ReasoningEffort(
        "none",
        _(
            """
            How much a reasoning model thinks before answering. Reasoning
            tokens count towards max_tokens, so higher efforts need a higher
            max_tokens or the answer comes back empty. Supported values
            depend on the model: gpt-6-luna takes none/low/medium/high/
            xhigh/max, older GPT-5 models take minimal instead of none. Set
            to an empty string for models or OpenAI-compatible servers
            without reasoning (it is then not sent at all).
            """
        ),
    ),
)


conf.registerChannelValue(
    ChatGPT,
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
    ChatGPT,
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
    ChatGPT,
    "temperature",
    registry.Float(
        1,
        _(
            """
            Only sent when changed from the default (reasoning models reject
            it). What sampling temperature to use, between 0 and 2. Higher values like 0.8 will make the output more random, while lower values like 0.2 will make it more focused and deterministic. We generally recommend altering this or top_p but not both.
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
    "top_p",
    registry.Float(
        1,
        _(
            """
            Only sent when changed from the default (reasoning models reject
            it). An alternative to sampling with temperature, called nucleus sampling, where the model considers the results of the tokens with top_p probability mass. So 0.1 means only the tokens comprising the top 10% probability mass are considered. We generally recommend altering this or temperature but not both.
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
    "max_tokens",
    registry.PositiveInteger(
        200,
        _(
            """
            The maximum number of tokens to generate, reasoning tokens
            included. Sent as max_completion_tokens to OpenAI and as
            max_tokens to other base_url servers.
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
    "presence_penalty",
    registry.Float(
        0,
        _(
            """
            Only sent when changed from the default (reasoning models reject
            it). Number between -2.0 and 2.0. Positive values penalize new tokens based on whether they appear in the text so far, increasing the model's likelihood to talk about new topics.
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
    "frequency_penalty",
    registry.Float(
        0,
        _(
            """
            Only sent when changed from the default (reasoning models reject
            it). Number between -2.0 and 2.0. Positive values penalize new tokens based on their existing frequency in the text so far, decreasing the model's likelihood to repeat the same line verbatim.
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
    "max_history",
    registry.NonNegativeInteger(
        10,
        _(
            """
            The maximum number of messages to keep in conversation history. 0 to disable.
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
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
    ChatGPT,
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
    ChatGPT,
    "timeout",
    registry.NonNegativeInteger(
        60,
        _(
            """
            Seconds to wait for the API before giving up (one retry is
            made). 0 uses the SDK default of 10 minutes.
            """
        ),
    ),
)

conf.registerChannelValue(
    ChatGPT,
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
    ChatGPT,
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
    ChatGPT,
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

# vim:set shiftwidth=4 tabstop=4 expandtab textwidth=79:

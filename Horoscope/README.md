# Horoscope

`!horoscope <sign>` for Limnoria, with the daily horoscopes of
[FindYourFate](https://www.findyourfate.com/rss/horoscope-feed.php). It needs
an API key; there is a free plan.

    load Horoscope
    config plugins.Horoscope.apiKey YOUR_KEY     (in a private message)
    horoscope leo

A missing or unknown sign gets a reply with the exact command to type.

## Requests

FindYourFate's free plan allows 100 requests per day and 3000 per month.
Horoscopes are saved in `<data>/Horoscope/horoscopes.json` and only fetched
when someone asks and the saved one is from another day (UTC) or older than
`refreshHours`. With the defaults that is at most 36 requests per day for the
12 signs, about 1100 per month, however often people ask.

`dailyLimit` is a hard stop on top of that, and survives restarts. When the
limit is reached or the site is down, the last saved horoscope is shown; its
title has the date. A failed sign is not tried again for 5 minutes.

The API key is a private setting: it isn't shown in help, replies or logs.

## Configuration

| Setting | Scope | Default | Meaning |
|---|---|---|---|
| `apiKey` | global | empty | FindYourFate API key. |
| `dailyLimit` | global | `90` | Most FindYourFate requests per day (UTC). |
| `refreshHours` | global | `8` | Fetch again after this many hours. |
| `enabled` | channel | `True` | Whether the command works in the channel. |
| `format` | channel | `$title :: $link :: $content` | What a horoscope looks like. `$sign` works too. |
| `fullReply` | channel | `True` | Send a long horoscope as several messages at once. If `False`, people use `more`. |
| `maxLines` | channel | `3` | Most messages per horoscope with `fullReply`; a longer one ends with `…`. |
| `cooldown` | channel | `10` | Seconds between horoscopes in a channel, `0` for none. |

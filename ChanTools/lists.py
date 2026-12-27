"""
Showing lists. They hold people's hosts, so by default they go by notice to
whoever asked. A long one becomes a private, temporary web page, else a paste,
else pages of notices: never one long dump on IRC.
"""

import time

from supybot import conf


class ListView:
    """Mixin for the plugin class, next to BanEngine and WebPages."""

    def _private(self, channel):
        """irc.reply()/irc.error() arguments for text that may show hosts."""
        if self.registryValue('listsByNotice', channel):
            return {'private': True, 'notice': True}
        return {}

    def _tell(self, irc, channel, text):
        irc.reply(text, **self._private(channel))

    def _commandPrefix(self, irc):
        """What to type before a command: '!', or 'botnick: ' if no prefix
        character is configured."""
        chars = conf.supybot.reply.whenAddressedBy.chars()
        return chars[0] if chars else '%s: ' % irc.nick

    def _span(self, seconds):
        """A duration in its two largest units: 2h, 1d3h, 45s."""
        seconds = max(int(seconds), 0)
        out = []
        for unit, size in (('d', 86400), ('h', 3600), ('m', 60), ('s', 1)):
            if seconds >= size:
                out.append('%d%s' % (seconds // size, unit))
                seconds %= size
                if len(out) == 2 or unit == 'm':
                    break
            elif out:
                break
        return ''.join(out) or '0s'

    def _showList(self, irc, channel, count, short, summary, lines, table,
                  paste=None, page=None, again=None):
        """Replies with a list of `count` things.
        short:   the whole list as one string, used when it is short
        summary: "#chan has 104 bans", the first line of a long one
        lines:   one string per item, for pages of notices
        table:   (headers, rows) for the web page; a cell is a string, or a
                 (string, sort key) pair
        paste:   the text for the paste service, if not just the lines
        page:    show this page of notices instead of a link
        again:   the command (without prefix) that lists this again
        """
        size = self.registryValue('maxInlineEntries', channel) or 5
        if count <= size and page is None:
            self._tell(irc, channel, short)
            return
        if page is None:
            url = self._makeListPage(summary, *table)
            if url:
                self._tell(irc, channel, '%s. Full list, for %d minutes: %s' % (
                    summary, self.registryValue('linkExpiry'), url))
                return
            url = self._createPastebin(channel, '%s:\n%s\n%s' % (
                summary, '=' * 45, paste or '\n'.join(lines) + '\n'))
            if url:
                self._tell(irc, channel, '%s. Full list: %s' % (summary, url))
                return
        pages = max((len(lines) + size - 1) // size, 1)
        page = min(page or 1, pages)
        self._tell(irc, channel, '%s. Page %d/%d:' % (summary, page, pages))
        for line in lines[(page - 1) * size:page * size]:
            self._tell(irc, channel, line)
        if page < pages and again:
            self._tell(irc, channel, 'Next: %s%s --page %d%s' % (
                self._commandPrefix(irc), again[0], page + 1,
                ' ' + again[1] if again[1] else ''))

    # -- Bans ----------------------------------------------------------

    def _expiryText(self, e, now):
        if not e.get('expire_at'):
            return ''
        left = e['expire_at'] - now
        if left <= 0:
            return 'expiring...'
        return '%s in %s' % ('IRC ban lifts' if e.get('expire_mode') == 'irc_only'
                             else 'expires', self._span(left))

    def _banLine(self, mask, e, now):
        reason = e['reason']
        if reason == '*manual ban':
            reason = ' [manual]'
        elif reason and reason != 'Temporary ban':
            reason = ': ' + reason
        else:
            reason = ''
        expiry = self._expiryText(e, now)
        return '[%d] %s (%s ago by %s%s)%s%s' % (
            e['id'], mask, self._ago(now - e['created_at']), e['adder'],
            self._hitText(e, now), ' [%s]' % expiry if expiry else '', reason)

    def _banRow(self, mask, e, now):
        day = lambda t: time.strftime('%Y-%m-%d %H:%M', time.gmtime(t))
        timed = e.get('expire_mode') == 'full' and e.get('expire_at')
        return [(str(e['id']), e['id']), mask,
                '(set by hand)' if e['reason'] == '*manual ban' else e['reason'],
                e['adder'], (day(e['created_at']), e['created_at']),
                (self._span(timed - now), timed) if timed else ('stored', 1e12),
                (str(e.get('hits', 0)), e.get('hits', 0)),
                (day(e['last_hit']), e['last_hit']) if e.get('last_hit')
                else ('never', 0)]

    _BAN_HEADERS = ('#', 'Mask', 'Reason', 'Set by', 'Set (UTC)', 'Time left',
                    'Hits', 'Last hit (UTC)')

    def _showBans(self, irc, msg, channel, text=None, page=None):
        """The bans of `channel`, or the network ones if it is None, or those
        of them with `text` in the mask, reason or adder."""
        bucket = self.db['net'] if channel is None \
            else self._get_channel_bucket(channel)
        with self._db_lock:
            items = [(m, dict(e)) for m, e in bucket['entries'].items()] \
                if bucket else []
        if text:
            items = [(m, e) for m, e in items if self._entryMatches(m, e, text)]
        else:
            # Tracked extbans aren't the bot's own: `cbans extban` has them.
            items = [(m, e) for m, e in items if not self._looksLikeExtban(m)]
        if not items:
            self._tell(irc, channel, 'No matching entries found.' if text else
                       'List is empty.' if channel else
                       'Network blacklist is empty.')
            return
        now = time.time()
        timed = sum(1 for _, e in items if e.get('expire_mode') == 'full')
        n = '%d ban%s' % (len(items), '' if len(items) == 1 else 's')
        summary = '%s has %s%s%s' % (
            channel or 'The network list', n,
            ' matching "%s"' % text if text else '',
            ', %d temporary' % timed if timed else '')
        newest = sorted(items, key=lambda i: i[1]['created_at'], reverse=True)
        again = 'cbans' + self._scopeArgs(msg, channel)
        self._showList(
            irc, channel, len(items),
            ' | '.join(self._banLine(m, e, now) for m, e in items), summary,
            [self._banLine(m, e, now) for m, e in newest],
            (self._BAN_HEADERS, [self._banRow(m, e, now) for m, e in newest]),
            page=page, again=(again, text))

    def _scopeArgs(self, msg, channel):
        """How to point a c* command at `channel` from where `msg` was sent."""
        if channel is None:
            return ' --net'
        return '' if msg.channel and msg.channel.lower() == channel.lower() \
            else ' ' + channel

    def _showBan(self, irc, channel, mask, e):
        """Everything about one ban, in one line."""
        now = time.time()
        text = self._banLine(mask, e, now) + '. Set %s UTC.' % time.strftime(
            '%Y-%m-%d %H:%M', time.gmtime(e['created_at']))
        if channel:
            try:
                state = irc.state.channels[channel]
                there = mask.lower() in {b.lower() for b in state.bans}
                text += ' The +b is %s the channel right now.' % (
                    'on' if there else 'not on')
            except KeyError:
                pass
            hit = self._matchingMembers(irc, channel, mask, lambda hm: False)
            if hit:
                text += ' Matches %s%s.' % (', '.join(hit[:5]), (
                    ' and %d more' % (len(hit) - 5)) if len(hit) > 5 else '')
        self._tell(irc, channel, text)

    def _replyStale(self, irc, channel, items, days, title):
        """The entries that haven't caught anyone in `days` days (never-hit
        entries count from when they were added), least recently active
        first."""
        now = time.time()
        active = lambda e: e.get('last_hit') or e['created_at']
        stale = sorted(((m, e) for m, e in items
                        if active(e) <= now - days * 86400
                        and not self._looksLikeExtban(m)),
                       key=lambda i: active(i[1]))
        if not stale:
            irc.reply('Every entry has caught someone in the last %d days.' % days)
            return
        lines = ['[%d] %s (%s, added %s ago)' % (
                     e['id'], m, 'last hit %s ago' % self._ago(now - e['last_hit'])
                     if e.get('last_hit') else 'never hit',
                     self._ago(now - e['created_at'])) for m, e in stale]
        self._showList(irc, channel, len(lines), ' | '.join(lines),
                       '%s: %d' % (title, len(lines)), lines,
                       (self._BAN_HEADERS, [self._banRow(m, e, now)
                                            for m, e in stale]))

    # -- Exemptions ----------------------------------------------------

    def _replyExemptList(self, irc, msg, store, channel, label, page=None):
        """The exempt masks of a store, 'Mimi: m1, m2 | Bob: m3 | m4, m5', or
        only those filed under `label`."""
        groups = self._exemptGroups(store, label)
        total = sum(len(masks) for _, masks in groups)
        if not total:
            if label:
                irc.error('No exempt masks under %s.' % label)
            else:
                irc.reply('No exempt masks for this channel.' if channel else
                          'No exempt masks on the network blacklist.')
            return
        flat = [(m, name) for name, masks in groups for m in masks]
        self._showList(
            irc, channel, total,
            ' | '.join(('%s: ' % name if name else '') + ', '.join(masks)
                       for name, masks in groups),
            '%s has %d exempt mask%s' % (channel or 'The network list', total,
                                         '' if total == 1 else 's'),
            ['%s (%s)' % i if i[1] else i[0] for i in flat],
            (('Mask', 'Name'), [[m, name or ''] for m, name in flat]),
            paste=''.join('%s:\n' % (name or '(no name)')
                          + ''.join('  %s\n' % m for m in masks)
                          for name, masks in groups),
            page=page, again=('cexempts' + self._scopeArgs(msg, channel), label))

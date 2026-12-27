"""
The web side, on Limnoria's own HTTP server: a public help page, and private
list pages behind a random, short-lived link. Nothing here changes anything
on the bot. Every page is self-contained and lives under /chantools.
"""

import html
import secrets
import threading
import time

import supybot.httpserver as httpserver
from supybot import conf, ircutils

# (section, [(command, example arguments)]); syntax and help text come from
# the commands' own docstrings.
GUIDE = (
    ('Bans', (
        ('cban', 'BadNick 2h flooding'),
        ('cunban', '12'),
        ('cbans', 'bad.host'),
        ('cbaninfo', '12'),
        ('ceditban', '12 7d still at it'),
        ('ckick', 'BadNick calm down'),
    )),
    ('Exemptions', (
        ('cexempt', 'GoodNick'),
        ('cunexempt', 'GoodNick'),
        ('cexempts', ''),
    )),
    ('Protection', (
        ('cflood', 'chan 8:10 warn,kick,ban 1h'),
        ('cbadword', 'add *badword* warn,ban 1d'),
        ('cbadwords', ''),
    )),
)

_STYLE = '''
:root{color-scheme:light dark;--bg:#f7f7f5;--card:#fff;--fg:#1d2327;--dim:#5b666e;
--line:#dcdfe1;--accent:#0b6e6e;--code:#eef1f1}
@media(prefers-color-scheme:dark){:root{--bg:#14181a;--card:#1c2225;--fg:#e4e8ea;
--dim:#9aa6ad;--line:#313a3f;--accent:#5cc8c0;--code:#262e32}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.55 system-ui,sans-serif}
main{max-width:60rem;margin:0 auto;padding:2rem 1rem 4rem}
main.wide{max-width:90rem}
h1{font-size:1.7rem;margin:0 0 .25rem}h2{margin:2.5rem 0 .75rem;font-size:1.25rem}
p{margin:.5rem 0}.dim{color:var(--dim)}
code{font:.92em ui-monospace,monospace;background:var(--code);padding:.12em .4em;
border-radius:4px;overflow-wrap:anywhere}
input{width:100%;margin:1.25rem 0 .5rem;padding:.65rem .8rem;font:inherit;
color:inherit;background:var(--card);border:1px solid var(--line);border-radius:6px}
input:focus-visible,button:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.cmd{background:var(--card);border:1px solid var(--line);border-radius:8px;
padding:.9rem 1.1rem;margin:.75rem 0}
.cmd h3{margin:0;font:600 1.05rem ui-monospace,monospace;color:var(--accent)}
.scroll{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%;font-size:.92rem}
th,td{text-align:left;padding:.5rem .75rem;border-bottom:1px solid var(--line);
vertical-align:top}tr:last-child td{border-bottom:0}
th button{all:unset;cursor:pointer;font-weight:600;white-space:nowrap}
th[aria-sort=ascending] button::after{content:" \\2191"}
th[aria-sort=descending] button::after{content:" \\2193"}
.mask{font-family:ui-monospace,monospace;overflow-wrap:anywhere;min-width:14rem}
td[data-k]{white-space:nowrap}.reason{min-width:12rem}
[hidden]{display:none!important}
'''

_FILTER = '''
const box=document.querySelector('input'),none=document.getElementById('none');
const items=[...document.querySelectorAll('[data-item]')];
box.addEventListener('input',()=>{const q=box.value.trim().toLowerCase();let n=0;
for(const i of items){i.hidden=!i.textContent.toLowerCase().includes(q);n+=!i.hidden}
for(const s of document.querySelectorAll('section'))
s.hidden=!s.querySelector('[data-item]:not([hidden])');none.hidden=n>0});
'''

_SORT = '''
const body=document.querySelector('tbody');
document.querySelectorAll('th button').forEach((b,c)=>b.addEventListener('click',()=>{
const th=b.parentNode,up=th.getAttribute('aria-sort')!=='ascending';
document.querySelectorAll('th').forEach(t=>t.removeAttribute('aria-sort'));
th.setAttribute('aria-sort',up?'ascending':'descending');
const key=r=>{const d=r.cells[c];return 'k' in d.dataset?+d.dataset.k:d.textContent.toLowerCase()};
[...body.rows].sort((x,y)=>{const a=key(x),b=key(y);return (a<b?-1:a>b?1:0)*(up?1:-1)})
.forEach(r=>body.append(r))}));
'''


def _esc(s):
    return html.escape(ircutils.stripFormatting(str(s)))


def _page(title, body, script='', wide=False):
    """A whole document; {nonce} is filled in for every request."""
    return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s</title><style>%s</style></head><body><main%s>%s</main>%s'
            '</body></html>\n' % (
                _esc(title), _STYLE, ' class="wide"' if wide else '', body,
                '<script nonce="{nonce}">%s</script>' % script if script else ''))


class WebCallback(httpserver.SupyHTTPServerCallback):
    name = 'ChanTools'
    defaultResponse = 'Nothing here.'

    def doGetOrHead(self, handler, path, write_content):
        status, page, private = self._plugin._webPage(path)
        nonce = secrets.token_urlsafe(16)
        page = page.replace('<script nonce="{nonce}">',
                            '<script nonce="%s">' % nonce).encode('utf-8')
        handler.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(page)))
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; style-src 'unsafe-inline'; "
                         "script-src 'nonce-%s'; base-uri 'none'; "
                         "form-action 'none'; frame-ancestors 'none'" % nonce)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        if private:
            self.send_header('X-Robots-Tag', 'noindex, nofollow')
            self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if write_content:
            self.wfile.write(page)


class WebPages:
    """Mixin for the plugin class. The pages are served while the publicUrl
    setting is filled in."""

    _MAX_LISTS = 100

    def _startWeb(self, irc):
        self._webIrc = irc
        self._webLists = {}  # code -> (expires at, page)
        self._webLock = threading.Lock()
        self._webHooked = False
        # One bound method object: removeCallback compares with `is`.
        self._webConf = self._syncWeb
        conf.supybot.plugins.ChanTools.publicUrl.addCallback(self._webConf)
        self._syncWeb()

    def _stopWeb(self):
        conf.supybot.plugins.ChanTools.publicUrl.removeCallback(self._webConf)
        if self._webHooked:
            httpserver.unhook('chantools')
            self._webHooked = False

    def _syncWeb(self):
        wanted = bool(self.registryValue('publicUrl'))
        if wanted and not self._webHooked:
            callback = WebCallback()
            callback._plugin = self
            httpserver.hook('chantools', callback)
        elif not wanted and self._webHooked:
            httpserver.unhook('chantools')
        self._webHooked = wanted

    def _webPage(self, path):
        """(HTTP status, page, is it private) for a path below /chantools."""
        path = path.split('?', 1)[0].rstrip('/')
        if path in ('', '/chantools'):
            return 200, self._helpPage(), False
        if path.startswith('/l/'):
            with self._webLock:
                expires, page = self._webLists.get(path[3:], (0, None))
            if expires > time.time():
                return 200, page, True
            return 404, _page('Link expired', '<h1>This link has expired</h1>'
                              '<p>Lists are only kept for a few minutes. Ask '
                              'the bot for a new one.</p>'), True
        return 404, _page('Not found', '<h1>Nothing here</h1>'), True

    def _makeListPage(self, title, headers, rows):
        """Publishes a table behind a random link. Returns its URL, or None
        if there is no public address."""
        base = self.registryValue('publicUrl')
        if not base:
            return None
        minutes = self.registryValue('linkExpiry')
        now = time.time()

        def cell(header, value):
            text, key = value if isinstance(value, tuple) else (value, None)
            return '<td%s%s>%s</td>' % (
                ' class="%s"' % header.lower() if header in ('Mask', 'Reason')
                else '',
                '' if key is None else ' data-k="%s"' % _esc(key), _esc(text))
        body = (
            '<h1>%s</h1><p class="dim">As of %s UTC. This page disappears after '
            '%d minutes. Anyone with the link can read it, so don\'t share it.</p>'
            '<input type="search" placeholder="Filter" aria-label="Filter">'
            '<div class="scroll"><table><thead><tr>%s</tr></thead><tbody>%s'
            '</tbody></table></div><p id="none" hidden>No matches.</p>' % (
                _esc(title), time.strftime('%Y-%m-%d %H:%M', time.gmtime(now)),
                minutes,
                ''.join('<th scope="col"><button type="button">%s</button></th>'
                        % _esc(h) for h in headers),
                ''.join('<tr data-item>%s</tr>' % ''.join(
                    cell(h, v) for h, v in zip(headers, row)) for row in rows)))
        page = _page(title, body, _FILTER + _SORT, wide=True)
        code = secrets.token_urlsafe(18)
        with self._webLock:
            for old in [c for c, (t, _) in self._webLists.items() if t <= now]:
                del self._webLists[old]
            while len(self._webLists) >= self._MAX_LISTS:
                del self._webLists[next(iter(self._webLists))]
            self._webLists[code] = (now + minutes * 60, page)
        return '%s/l/%s' % (base.rstrip('/'), code)

    def _helpPage(self):
        """The public page: how to use the commands, nothing about who or
        what is banned."""
        prefix = self._commandPrefix(self._webIrc)
        out = [
            '<h1>Channel tools</h1>'
            '<p class="dim">Bans and protection for IRC channels.</p>'
            '<h2>Quick start</h2>'
            '<p>Remove someone for two hours: <code>%(p)scban BadNick 2h '
            'flooding</code></p>'
            '<p>Keep them out for good: <code>%(p)scban BadNick flooding</code></p>'
            '<p>See who is banned: <code>%(p)scbans</code></p>'
            '<p>Turn on flood protection: <code>%(p)scflood preset normal</code></p>'
            '<h2>Good to know</h2>'
            '<p><strong>Who can use this:</strong> people with the '
            '<code>#channel,op</code> capability on the bot. Being an op on IRC '
            'is not enough. <code>--net</code> needs <code>admin</code>.</p>'
            '<p><strong>Times:</strong> <code>30m</code> <code>2h</code> '
            '<code>7d</code> <code>1w</code> <code>1h30m</code>. A plain number '
            'counts as part of the reason.</p>'
            '<p><strong>Masks:</strong> a nick in the channel becomes its real '
            'host. Anything else is completed: <code>bob</code> is '
            '<code>bob!*@*</code>, <code>user@host</code> is '
            '<code>*!user@host</code>.</p>'
            '<p><strong>Another channel:</strong> put it first, as in '
            '<code>%(p)scbans #channel</code>. That also works in a private '
            'message.</p>'
            '<h2>Adapting flood protection</h2>'
            '<p>The presets are only a starting point: set one, then change '
            'what doesn\'t fit the channel. The kick reason says which limit '
            'was reached, and <code>%(p)scflood</code> shows what is set.</p>'
            '<p><strong>People paste logs or configs?</strong> Turn the line '
            'limit off with <code>%(p)scflood chan off</code>, and give repeats '
            'more room, as log lines often look alike: <code>%(p)scflood repeat '
            '6:30 warn,kick,ban</code>. Set the preset first, as it turns '
            '<code>chan</code> back on.</p>'
            '<input type="search" placeholder="Find a command" '
            'aria-label="Find a command">' % {'p': _esc(prefix)}]
        for section, commands in GUIDE:
            out.append('<section><h2>%s</h2>' % section)
            for name, example in commands:
                syntax, text = self._commandDoc(name)
                out.append(
                    '<div class="cmd" data-item><h3>%s%s</h3>'
                    '<p><code>%s</code></p><p>%s</p>'
                    '<p class="dim">Example: <code>%s</code></p></div>' % (
                        _esc(prefix), name, _esc(('%s %s' % (name, syntax)).strip()),
                        _esc(text), _esc(('%s%s %s' % (prefix, name, example)).strip())))
            out.append('</section>')
        out.append('<p id="none" hidden>No such command.</p>')
        return _page('Channel tools', ''.join(out), _FILTER)

    def _commandDoc(self, name):
        """(syntax, help text) from a command's docstring."""
        syntax, _, text = getattr(self, name).__doc__.strip().partition('\n')
        return ('' if syntax == 'takes no arguments' else syntax.strip(),
                ' '.join(text.split()))

    def chelp(self, irc, msg, args):
        """takes no arguments
        Lists the commands, and links to the page that explains them.
        """
        prefix = self._commandPrefix(irc)
        text = 'Commands: %s. Details: %shelp cban' % (
            ', '.join(name for _, cmds in GUIDE for name, _ in cmds), prefix)
        url = self.registryValue('publicUrl')
        irc.reply(text + (', or %s/' % url.rstrip('/') if url else '.'))

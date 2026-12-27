"""
Blacklist's messages in other languages.

The English text in the code is the key. {names} are filled in afterwards, so
a translation may put them in any order but must not rename them. Anything
missing here is said in English. To add a language, add its table to
LANGUAGES; a test checks that no message was forgotten.
"""

PT = {
    # Commands: results (English uses Limnoria's own success message)
    'Ban added.': 'Ban adicionado.',
    'Temporary ban added.': 'Ban temporário adicionado.',
    'Ban removed.': 'Ban removido.',
    'Reason changed.': 'Motivo alterado.',
    'Exemption added.': 'Excepção adicionada.',
    'Exemption removed.': 'Excepção removida.',
    'Expiry for {mask} set to {minutes} minutes from now.':
        '{mask} expira daqui a {minutes} minutos.',
    'Cleared {n} entries from {channel}.':
        'Lista de bans de {channel} limpa ({n} removidos).',
    'Added to the network blacklist. ': 'Adicionado à lista de bans da rede. ',
    'Added to the network blacklist for {minutes} minutes. ':
        'Adicionado à lista de bans da rede durante {minutes} minutos. ',
    'Cleared {n} entries from the network blacklist.':
        'Lista de bans da rede limpa ({n} removidos).',

    # Commands: errors
    '"{target}" isn\'t a nick or a full banmask (ASCII only). Use a nick (bob, or bob* with wildcards) '
    'or nick!user@host, for example: *!*@bad.host.com or *!baduser@*.isp.net':
        '"{target}" não é um nick nem uma mask completa (só ASCII). Usa um nick (bob, ou bob* com wildcards) '
        'ou nick!user@host, por exemplo: *!*@bad.host.com ou *!baduser@*.isp.net',
    'Could not create hostmask.': 'Não foi possível criar a mask.',
    'That hostmask is exempt from the blacklist.':
        'Essa mask está na lista de excepções e não pode ser banida.',
    'That hostmask is exempt from the network blacklist.':
        'Essa mask está na lista de excepções da rede e não pode ser banida.',
    'Please specify minutes or set a default banTimerExpiry > 0.':
        'Indica os minutos ou define um banTimerExpiry maior que 0.',
    'Please specify minutes or set netTimerExpiry > 0.':
        'Indica os minutos ou define um netTimerExpiry maior que 0.',
    'Ban not found for: {target}': '{target} não existe na lista de bans.',
    'Not found in the network blacklist: {target}':
        '{target} não existe na lista de bans da rede.',
    'This removes every entry for the channel. Re-run as: clear <channel> confirm':
        'Isto remove todos os bans do canal. Para confirmar, usa: clear <canal> confirm',
    'This removes every network-wide entry. Re-run as: net clear confirm':
        'Isto remove todos os bans da rede. Para confirmar, usa: net clear confirm',
    '{nick} is not in the channel.': '{nick} não está no canal.',
    "I'm not going to ban myself.": 'Não me vou banir.',
    '{mask} matches {n} people in {channel} (maxBanMatches is {limit}). Add --force if you really mean it.':
        '{mask} corresponde a {n} pessoas no {channel} (o maxBanMatches é {limit}). '
        'Adiciona --force se estiveres mesmo decidido a fazê-lo.',
    "{mask} is already covered by [{id}] {other}. Add --force to store it anyway.":
        '{mask} já está abrangida por [{id}] {other}. Usa --force para a adicionar na mesma.',
    '{mask} is already covered by network entry [{id}] {other}. Add --force to store it anyway.':
        '{mask} já está abrangida pelo ban da rede [{id}] {other}. Usa --force para a adicionar na mesma.',

    # Notes after a ban
    ' It also covers {names}; delete it to free ban list slots.':
        ' Também abrange {names}; podes removê-lo para libertar espaço na lista de bans.',
    ' It also covers {names}; delete them to free ban list slots.':
        ' Também abrange {names}; podes removê-los para libertar espaço na lista de bans.',
    '{names} and {n} more': '{names} e mais {n}',
    " {channel}'s ban list was full, so I released timed ban {mask} early to make room.":
        ' A lista de bans de {channel} estava cheia, por isso removi mais cedo o ban temporário {mask}.',
    " {channel}'s ban list was full, so I lifted {mask} to make room (it comes back on a matching join).":
        ' A lista de bans de {channel} estava cheia, por isso tirei {mask} do canal '
        '(volta a ser posto se entrar alguém que corresponda).',
    " {channel}'s ban list is full, so I couldn't set the +b; it's stored, and matching users are kicked on join.":
        ' A lista de bans de {channel} está cheia e não consegui pôr o +b; o ban fica guardado '
        'e quem corresponder é kickado ao entrar.',

    # Where a network ban landed
    'Banned in {channels}.': 'Banido em {channels}.',
    "I'm not op in any channel, so it won't be applied anywhere.":
        'Não sou op em nenhum canal, por isso o ban não vai ser aplicado.',
    "I'm not op in {channels}, so it won't be applied there.":
        'Não sou op em {channels}, por isso o ban não vai ser aplicado aí.',
    'Not enforced anywhere yet: enforceGlobal is off in 1 channel.':
        'Ainda não é aplicado em lado nenhum: o enforceGlobal está desactivado em 1 canal.',
    'Not enforced anywhere yet: enforceGlobal is off in {n} channels.':
        'Ainda não é aplicado em lado nenhum: o enforceGlobal está desactivado em {n} canais.',
    'Not enforced anywhere yet.': 'Ainda não é aplicado em lado nenhum.',
    'The ban list is full in {channels}, so matching users are only kicked there.':
        'A lista de bans está cheia em {channels}, por isso aí quem corresponder é só kickado.',

    # Lists
    'List is empty.': 'A lista de bans está vazia.',
    'List is already empty.': 'A lista de bans já está vazia.',
    'Network blacklist is empty.': 'A lista de bans da rede está vazia.',
    'Network blacklist is already empty.': 'A lista de bans da rede já está vazia.',
    'No matching entries found.': 'Nenhum ban encontrado.',
    'Numbered Ban List for {channel} ({n} entries):': 'Lista de bans de {channel} ({n} bans):',
    'Network Ban List ({n} entries):': 'Lista de bans da rede ({n} bans):',
    'Ban list too large ({n} entries). View here: {url}':
        'A lista tem {n} bans e pode ser consultada aqui: {url}',
    'Network ban list too large ({n} entries). View here: {url}':
        'A lista da rede tem {n} bans e pode ser consultada aqui: {url}',
    'Error: Pastebin service unavailable.': 'não foi possível carregar a lista.',
    '{ago} ago by {who}{hits}': 'há {ago} por {who}{hits}',
    ', 1 hit, last {ago} ago': ', alcançou 1 pessoa, há {ago}',
    ', {n} hits, last {ago} ago': ', alcançou {n} pessoas, a última há {ago}',
    'IRC ban lifts in {n}m': 'O ban do canal é removido daqui a {n}m',
    'expires in {n}m': 'expira daqui a {n}m',
    '{n}m left': 'faltam {n}m',
    'expiring...': 'a expirar...',
    'manual': 'manual',
    '(no reason)': '(sem motivo)',
    'Channel {channel} has {n} bans in the blacklist ({net} in the network blacklist).':
        '{channel} tem {n} bans na lista ({net} na lista da rede).',
    ' {n} of them never caught anyone.': ' {n} nunca alcançaram ninguém.',
    ' Channel ban list: {used}/{size}.': ' Bans no canal: {used}/{size}.',
    'Every entry has caught someone in the last {days} days.':
        'Cada entrada alcançou alguém nos últimos {days} dias.',
    'last hit {ago} ago': 'alcançou alguém pela última vez há {ago}',
    'never hit': 'nunca alcançou ninguém',
    '[{id}] {mask} ({seen}, added {ago} ago)': '[{id}] {mask} ({seen}, adicionado há {ago})',
    'Stale bans for {channel} (no hits in {days} days)':
        'Bans de {channel} que não alcançaram ninguém em {days} dia(s)',
    'Stale network bans (no hits in {days} days)':
        'Bans da rede que não alcançaram ninguém em {days} dia(s)',
    '{title} ({n} entries):': '{title} ({n} bans):',
    '{n} stale entries. View here: {url}':
        '{n} bans sem alcançar ninguém. Podem ser consultados aqui: {url}',

    # Exemptions
    'Must be a nick!user@host mask (wildcards allowed, ASCII only).':
        'Tem de ser uma mask nick!user@host (podes usar wildcards, só ASCII).',
    'The name must be a plain ASCII label (usually a nick), not a mask.':
        'O nome tem de ser simples e em ASCII (normalmente um nick), não uma mask.',
    "That mask isn't listed under {name}.": 'Essa mask não está associada a {name}.',
    'No exempt mask or name matches {name}.': '{name} não existe na lista de excepções.',
    'No exempt masks under {name}.': 'Não há excepções para {name}.',
    'This channel has no exempt list.': 'Este canal não tem excepções.',
    'No exempt masks for this channel.': 'Este canal não tem excepções.',
    'No exempt masks on the network blacklist.': 'A rede não tem excepções.',
    'Exempt masks for {channel}': 'Excepções de {channel}',
    'Network exempt masks': 'Excepções da rede',
    '{title} ({n} masks):': '{title} ({n} masks):',
    '(no name):': '(sem nome):',
    'Exempt list too large ({n} masks). View here: {url}':
        'A lista de excepções tem {n} masks e pode ser consultada aqui: {url}',

    # Default kick reasons, when nobody gave or configured another
    'User has been banned from the channel.': 'Foste banido do canal.',
    'Temporary ban': 'Foste banido temporariamente do canal.',
    'Network-wide ban.': 'Foste banido de todos os canais da rede.',
    'Temporary network-wide ban.': 'Foste banido temporariamente de todos os canais da rede.',
    'Kicked by an operator.': 'Foste kickado por um operador do canal.',
    "Nice try. The ban hammer doesn't swing at the one holding it.":
        'Boa tentativa... Mas o martelo dos bans não atinge quem o empunha.',
}

# Stored and configured texts that are translated when shown, if unchanged.
DEFAULT_REASONS = (
    'User has been banned from the channel.', 'Temporary ban',
    'Network-wide ban.', 'Temporary network-wide ban.', 'Kicked by an operator.',
    "Nice try. The ban hammer doesn't swing at the one holding it.",
)

LANGUAGES = {'en': {}, 'pt': PT}


def translate(lang, text, **values):
    text = LANGUAGES.get(lang, {}).get(text, text)
    return text.format(**values) if values else text

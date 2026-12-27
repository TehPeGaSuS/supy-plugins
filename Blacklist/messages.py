"""
Blacklist's messages in other languages.

The English text in the code is the key. {names} are filled in afterwards, so
a translation may put them in any order but must not rename them. Anything
missing here is said in English. To add a language, add its tables to
LANGUAGES and HELP; tests check that nothing was forgotten.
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
    "{target} isn't in {channel}'s ban list.":
        '{target} não existe na lista de bans de {channel}.',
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
    "{channel}'s ban list is empty.":
        'A lista de bans de {channel} está vazia.',
    "{channel}'s ban list is already empty.":
        'A lista de bans de {channel} já está vazia.',
    'Network blacklist is empty.': 'A lista de bans da rede está vazia.',
    'Network blacklist is already empty.': 'A lista de bans da rede já está vazia.',
    'No matching entries found in {channel}.':
        'Nenhum ban encontrado em {channel}.',
    'No matching entries found in the network blacklist.':
        'Nenhum ban encontrado na lista de bans da rede.',
    'Numbered Ban List for {channel} ({n} entries):': 'Lista de bans de {channel} ({n} bans):',
    'Network Ban List ({n} entries):': 'Lista de bans da rede ({n} bans):',
    "{channel}'s ban list has {n} entries. View here: {url}":
        'A lista de bans de {channel} tem {n} bans e pode ser consultada aqui: {url}',
    'The network ban list has {n} entries. View here: {url}':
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
    'Every entry in {channel} has caught someone in the last {days} days.':
        'Cada entrada de {channel} alcançou alguém nos últimos {days} dias.',
    'Every network entry has caught someone in the last {days} days.':
        'Cada entrada da rede alcançou alguém nos últimos {days} dias.',
    'last hit {ago} ago': 'alcançou alguém pela última vez há {ago}',
    'never hit': 'nunca alcançou ninguém',
    '[{id}] {mask} ({seen}, added {ago} ago)': '[{id}] {mask} ({seen}, adicionado há {ago})',
    'Stale bans for {channel} (no hits in {days} days)':
        'Bans de {channel} que não alcançaram ninguém em {days} dia(s)',
    'Stale network bans (no hits in {days} days)':
        'Bans da rede que não alcançaram ninguém em {days} dia(s)',
    '{title} ({n} entries):': '{title} ({n} bans):',
    '{channel} has {n} stale entries. View here: {url}':
        '{channel} tem {n} bans sem alcançar ninguém. Podem ser consultados aqui: {url}',
    'The network blacklist has {n} stale entries. View here: {url}':
        'A lista da rede tem {n} bans sem alcançar ninguém. Podem ser consultados aqui: {url}',

    # Exemptions
    'Must be a nick!user@host mask (wildcards allowed, ASCII only).':
        'Tem de ser uma mask nick!user@host (podes usar wildcards, só ASCII).',
    'The name must be a plain ASCII label (usually a nick), not a mask.':
        'O nome tem de ser simples e em ASCII (normalmente um nick), não uma mask.',
    "That mask isn't listed under {name}.": 'Essa mask não está associada a {name}.',
    'No exempt mask or name matches {name}.': '{name} não existe na lista de excepções.',
    'No exempt masks under {name}.': 'Não há excepções para {name}.',
    '{channel} has no exempt masks.':
        '{channel} não tem excepções.',
    'No exempt masks on the network blacklist.': 'A rede não tem excepções.',
    'Exempt masks for {channel}': 'Excepções de {channel}',
    'Network exempt masks': 'Excepções da rede',
    '{title} ({n} masks):': '{title} ({n} masks):',
    '(no name):': '(sem nome):',
    "{channel}'s exempt list has {n} masks. View here: {url}":
        'A lista de excepções de {channel} tem {n} masks e pode ser consultada aqui: {url}',
    'The network exempt list has {n} masks. View here: {url}':
        'A lista de excepções da rede tem {n} masks e pode ser consultada aqui: {url}',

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

# Command help: the arguments, then the description (empty if the English help
# has none). Words outside <...> are typed as they are, so they stay the same.
HELP_PT = {
    'bantype': ('Mostra os tipos de mask disponíveis.', ''),
    'add': ('[<canal>] [--force] <nick|mask> [<motivo>]',
        'Adiciona uma mask à lista de bans. O ban fica guardado, mas o +b é removido do canal ao fim de '
        'algum tempo. Recusa masks que correspondam a mais pessoas do que o maxBanMatches permite, ou que '
        'já estejam abrangidas por outro ban, a não ser que uses --force.'),
    'delete': ('[<canal>] <mask|ID>',
        'Remove um ban da lista, pela mask ou pelo número (ID).'),
    'timer': ('[<canal>] [--force] <nick|mask> [<minutos>] [<motivo>]',
        'Adiciona um ban temporário. Se não indicares os minutos, usa o banTimerExpiry. Com --force, ignora '
        'o maxBanMatches e os bans que já abrangem a mask, tal como no add.'),
    'reason': ('[<canal>] <mask|ID> <motivo>',
        'Altera o motivo de um ban que já está na lista.'),
    'extend': ('[<canal>] <mask|ID> <minutos>',
        'Faz com que um ban expire daqui a <minutos>. Quando expirar, é removido do canal e da lista.'),
    'search': ('[<canal>] <texto>',
        'Procura na lista de bans do canal as entradas com <texto> na mask, no motivo ou no nome de quem as '
        'adicionou (não distingue maiúsculas de minúsculas).'),
    'clear': ('<canal> confirm',
        'Limpa TODA a lista de bans de <canal> e remove do canal todos os bans que lá estavam. Tens mesmo de '
        'escrever a palavra "confirm".'),
    'stats': ('[<canal>]', ''),
    'stale': ('[<canal>] [<dias>]',
        'Mostra as entradas que não alcançaram ninguém nos últimos <dias> dias (30 por omissão), começando '
        'pelas mais antigas. Para as que nunca alcançaram ninguém, conta a data em que foram adicionadas. São '
        'boas candidatas a remover, para manter curta a lista de bans do canal.'),
    'list': ('[<canal>]',
        'Mostra a lista de bans, há quanto tempo foram adicionados e quanto tempo lhes falta.'),
    'kick': ('[<canal>] <nick> [<motivo>]', ''),

    'exempt add': ('[<canal>] <nick> <mask> | [<canal>] <mask>',
        'Adiciona <mask> às excepções do canal, sem substituir as que já existem. Se indicares <nick>, fica '
        'associada a esse nome. Quem corresponder não pode ser banido com add ou timer, os bans manuais que o '
        'abranjam não são guardados e pode entrar no canal à vontade.'),
    'exempt remove': ('[<canal>] <nick> [<mask>] | [<canal>] <mask>',
        'Remove <mask> das excepções do canal ou, se indicares só <nick>, todas as masks associadas a esse nome.'),
    'exempt list': ('[<canal>] [<nick>]',
        'Mostra as excepções do canal, agrupadas por nome, ou só as de <nick>.'),

    'net add': ('[--force] <nick|mask> [<motivo>]',
        'Adiciona <nick|mask> à lista de bans da rede e aplica logo o ban e o kick em todos os canais que usam '
        'essa lista. Recusa masks que correspondam a mais pessoas do que o maxBanMatches de um canal permite, '
        'ou que já estejam abrangidas por outro ban da rede, a não ser que uses --force.'),
    'net delete': ('<mask|ID>', ''),
    'net timer': ('[--force] <nick|mask> [<minutos>] [<motivo>]',
        'Adiciona um ban temporário em toda a rede. Se não indicares os minutos, usa o netTimerExpiry. Com '
        '--force, ignora o maxBanMatches e os bans que já abrangem a mask, tal como no net add.'),
    'net list': ('não precisa de argumentos', ''),
    'net search': ('<texto>', ''),
    'net clear': ('confirm',
        'Limpa TODA a lista de bans da rede. Tens mesmo de escrever a palavra "confirm".'),
    'net stale': ('[<dias>]',
        'Mostra as entradas da rede que não alcançaram ninguém nos últimos <dias> dias (30 por omissão), '
        'começando pelas mais antigas. Para as que nunca alcançaram ninguém, conta a data em que foram '
        'adicionadas.'),
    'net exemptadd': ('<nick> <mask> | <mask>',
        'Adiciona <mask> às excepções da rede, sem substituir as que já existem. Se indicares <nick>, fica '
        'associada a esse nome.'),
    'net exemptremove': ('<nick> [<mask>] | <mask>',
        'Remove <mask> das excepções da rede ou, se indicares só <nick>, todas as masks associadas a esse nome.'),
    'net exemptlist': ('[<nick>]',
        'Mostra as excepções da rede, agrupadas por nome, ou só as de <nick>.'),
}

LANGUAGES = {'en': {}, 'pt': PT}
HELP = {'pt': HELP_PT}


def translate(lang, text, **values):
    text = LANGUAGES.get(lang, {}).get(text, text)
    return text.format(**values) if values else text

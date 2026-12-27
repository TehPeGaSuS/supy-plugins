"""
One-time takeover of the Blacklist plugin's bans and settings.
"""

import logging
import os
import shutil

from supybot import conf, registry, schedule

logger = logging.getLogger('supybot.plugins.ChanTools')

_OLD = 'supybot.plugins.Blacklist.'


def cancelTimers(prefix):
    """Removes every scheduled event whose name starts with `prefix`."""
    for name in list(schedule.schedule.events):
        if isinstance(name, str) and name.startswith(prefix):
            try:
                schedule.removeEvent(name)
            except KeyError:
                pass  # fired meanwhile


def fromBlacklist(dbfile):
    """If ChanTools has no database yet and Blacklist left one, copies it
    (the original stays where it is) along with Blacklist's settings.
    Returns True if it did."""
    old = os.path.join(str(conf.supybot.directories.data),
                       'Blacklist', 'blacklist.json')
    if os.path.exists(dbfile) or not os.path.exists(old):
        return False
    # Blacklist doesn't cancel its timers when unloaded. The copied entries
    # get their own, so the old ones could only lift bans at the wrong time.
    cancelTimers('Blacklist:')
    os.makedirs(os.path.dirname(dbfile), exist_ok=True)
    shutil.copyfile(old, dbfile)
    n = _copySettings()
    logger.info("ChanTools: imported Blacklist's bans and %d setting(s).", n)
    return True


def _copySettings():
    """Copies every Blacklist setting, per-channel ones included."""
    # Straight from the config file, for when Blacklist wasn't loaded...
    values = {name: s for name, s in registry._cache.items()
              if name.lower().startswith(_OLD.lower())}
    # ...then whatever is live in this session, which is newer.
    try:
        group = conf.supybot.plugins.get('Blacklist')
        values.update((name, str(node))
                      for name, node in group.getValues(getChildren=True))
    except registry.NonExistentRegistryEntry:
        pass
    copied = 0
    # Shortest first: a general value before its per-channel overrides.
    for name in sorted(values, key=len):
        try:
            node = conf.supybot.plugins.get('ChanTools')
            for part in registry.split(name[len(_OLD):]):
                node = node.get(part)
            node.set(values[name])
            copied += 1
        except (registry.NonExistentRegistryEntry,
                registry.InvalidRegistryValue) as e:
            logger.warning("ChanTools: couldn't import %s: %s", name, e)
    return copied

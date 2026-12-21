"""plinth – display app for the record stand."""
import importlib
import importlib.abc
import importlib.util
import os
import sys

WIDTH, HEIGHT = 1920, 480   # active area of the HSD088IPW1 in landscape


# --- Migration from the working title "nowplaying" (December 2026) ---------------------------------------------
# Older plugins still import "nowplaying.…". This finder redirects such imports to "plinth.…",
# so that installed plugins keep working without changes.
class _LegacyAlias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    OLD, NEW = "nowplaying", "plinth"

    def find_spec(self, name, path=None, target=None):
        if name == self.OLD or name.startswith(self.OLD + "."):
            return importlib.util.spec_from_loader(name, self)
        return None

    def create_module(self, spec):
        module = importlib.import_module(self.NEW + spec.name[len(self.OLD):])
        spec.loader_state = module.__spec__          # Python overwrites __spec__ with the alias name right after
        return module

    def exec_module(self, module):
        module.__spec__ = module.__spec__.loader_state or module.__spec__


if not any(isinstance(f, _LegacyAlias) for f in sys.meta_path):
    sys.meta_path.insert(0, _LegacyAlias())   # before the normal search, otherwise Python loads the file twice


def _move_legacy_config():
    """~/.config/nowplaying → ~/.config/plinth (once, only if the new folder does not exist yet)."""
    old, new = os.path.expanduser("~/.config/nowplaying"), os.path.expanduser("~/.config/plinth")
    if os.path.isdir(old) and not os.path.exists(new):
        try:
            os.rename(old, new)
        except OSError:
            pass


_move_legacy_config()

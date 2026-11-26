from .version import __version__
from .core import ObjCOD3S, terminate_session
from . import pycatshoo
from .pycatshoo import (
    ModeFootprint,
    ModeLawDelay,
    ModeLawExp,
    ModeLawInst,
    ModeLawUniform,
    OrderFootprint,
    SeqEvent,
    Sequence,
    SequenceAnalyser,
    mode_footprint,
    parse_inequality,
    parse_mode_law,
    remove_key_from_dict,
)
from .utils import update_dict_deep
from .kb import (
    KB,
    InterfaceTemplate,
    AttributeTemplate,
    ComponentClass,
    ComponentInstance,
)
from .system import (
    System,
)

# ``cod3s.system`` is the declarative ``System`` module, never the engine one.
_LAZY_NAMES = pycatshoo.LAZY_NAMES - {"system"}


def __getattr__(name):
    # Only reached where PyCATSHOO is not installed: an engine-bound name
    # (``PycSystem``, ``ObjFM``, ...) then raises an ImportError naming it.
    if name in _LAZY_NAMES:
        value = getattr(pycatshoo, name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | _LAZY_NAMES)


if pycatshoo.ENGINE_AVAILABLE:
    # The engine is installed: bind the whole execution layer, as before.
    globals().update({name: getattr(pycatshoo, name) for name in _LAZY_NAMES})

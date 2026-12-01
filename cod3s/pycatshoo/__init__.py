"""PyCATSHOO execution layer of COD3S.

Importing this package never fails for want of PyCATSHOO.

- Where the engine is installed, the whole execution layer is loaded at
  import, as it always was: every engine-bound class is then registered in
  the ``ObjCOD3S`` subclass tree, which is what lets a ``cls`` name resolve
  whichever module defines it.
- Where it is not, the engine-bound names of ``_ENGINE_EXPORTS`` and the
  engine-bound submodules stay unresolved, and reaching one raises an
  ``ImportError`` naming PyCATSHOO.

The engine-independent names are re-exported from ``cod3s.specs`` and
``cod3s.results``, where they now live.
"""

import importlib
import typing

from .._engine import EngineNotAvailableError, engine_import, is_missing_engine

# The two historical module paths are bound first: importing them later
# would rebind ``mode_footprint`` from the function to the module.
from . import mode_footprint as _mode_footprint_module  # noqa: F401
from . import mode_law  # noqa: F401
from ..results.sequence import SeqEvent, Sequence, SequenceAnalyser
from ..specs.conditions import parse_inequality
from ..specs.mode_footprint import ModeFootprint, OrderFootprint, mode_footprint
from ..specs.mode_law import (
    ModeLawDelay,
    ModeLawExp,
    ModeLawInst,
    ModeLawNormal,
    ModeLawUniform,
    parse_mode_law,
)
from ..utils import remove_key_from_dict

# Engine-bound public names, each with the submodule that defines it.
_ENGINE_EXPORTS = {
    "get_pyc_type": "common",
    "compute_reference_mean": "common",
    "PycIndicator": "indicator",
    "PycFunIndicator": "indicator",
    "PycVarIndicator": "indicator",
    "OccurrenceDistributionModel": "automaton",
    "PycAutomaton": "automaton",
    "PycTransition": "automaton",
    "StateModel": "automaton",
    "PycSystem": "system",
    "PycMCSimulationParam": "system",
    "PycSequence": "pyc_sequence",
    "ObjEvent": "component",
    "ObjFM": "component",
    "ObjFMDelay": "component",
    "ObjFMExp": "component",
    "ObjFMInst": "component",
    "ObjMode2S": "component",
    "PycComponent": "component",
    "DegLawDelay": "deg_mode",
    "DegLawExp": "deg_mode",
    "DegState": "deg_mode",
    "ObjDegMode": "deg_mode",
}

# Submodules historically reachable as attributes of this package.
# ``mode_footprint`` is absent on purpose: that attribute is the function.
_ENGINE_SUBMODULES = frozenset(
    {"automaton", "common", "component", "deg_mode", "indicator", "system"}
)
_PURE_SUBMODULES = frozenset({"fm_wiring", "sequence"})

LAZY_NAMES = (
    frozenset(_ENGINE_EXPORTS) | _ENGINE_SUBMODULES | _PURE_SUBMODULES | {"mode_law"}
)


def __getattr__(name):
    if name in _ENGINE_EXPORTS:
        module = engine_import(f"{__name__}.{_ENGINE_EXPORTS[name]}", name)
        value = getattr(module, name)
    elif name in _ENGINE_SUBMODULES:
        value = engine_import(f"{__name__}.{name}", name)
    elif name in _PURE_SUBMODULES:
        value = importlib.import_module(f"{__name__}.{name}")
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = value
    return value


def __dir__():
    # Only what is bound: without the engine the deferred names are not
    # listed, so a tool walking ``dir()`` does not trip on them. Ask
    # ``ENGINE_AVAILABLE`` rather than ``hasattr`` to detect the engine.
    return sorted(globals())


def _load_execution_layer() -> bool:
    """Bind every deferred name now. False when PyCATSHOO is not importable."""
    try:
        for name in sorted(LAZY_NAMES - set(globals())):
            __getattr__(name)
    except ImportError as exc:
        if is_missing_engine(exc):
            return False
        raise
    return True


#: Whether the execution layer is loaded, i.e. PyCATSHOO was importable when
#: this package was.
ENGINE_AVAILABLE = _load_execution_layer()

if typing.TYPE_CHECKING:
    # What a static analyser reads: the names bound above at run time.
    from . import automaton, common, component, deg_mode, fm_wiring  # noqa: F401
    from . import indicator, sequence, system  # noqa: F401
    from .automaton import (  # noqa: F401
        OccurrenceDistributionModel,
        PycAutomaton,
        PycTransition,
        StateModel,
    )
    from .common import compute_reference_mean, get_pyc_type  # noqa: F401
    from .component import (  # noqa: F401
        ObjEvent,
        ObjFM,
        ObjFMDelay,
        ObjFMExp,
        ObjFMInst,
        ObjMode2S,
        PycComponent,
    )
    from .deg_mode import DegLawDelay, DegLawExp, DegState, ObjDegMode  # noqa: F401
    from .indicator import PycFunIndicator, PycIndicator, PycVarIndicator  # noqa: F401
    from .pyc_sequence import PycSequence  # noqa: F401
    from .system import PycMCSimulationParam, PycSystem  # noqa: F401

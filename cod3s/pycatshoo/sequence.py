"""Compatibility path for :mod:`cod3s.results.sequence`.

The sequence structures and their analyser carry no engine dependency and
now live in :mod:`cod3s.results.sequence`. This module keeps the historical
import path working. ``PycSequence`` is the one engine-bound name: it is
resolved on first access, so importing this module does not load PyCATSHOO.
"""

from ..results.sequence import *  # noqa: F401,F403
from ..results.sequence import (  # noqa: F401
    SEQUENCE_ARTIFACT_SCHEMA_VERSION,
    SeqEvent,
    Sequence,
    SequenceAnalyser,
    _derive_fm_name,
    persist_sequence_analysis_artifacts,
    serialise_analyser,
)
from .._engine import engine_import


def __getattr__(name):
    # ``PycTransition`` was importable from here as a side effect of the
    # historical module's own import; it is kept reachable the same way.
    if name in ("PycSequence", "PycTransition"):
        return getattr(engine_import("cod3s.pycatshoo.pyc_sequence", name), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

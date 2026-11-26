"""Compatibility path for :mod:`cod3s.specs.mode_footprint`.

The module carries no engine dependency and now lives in ``cod3s.specs``.
The historical path resolves to the very same module object, so both paths
share every name, private ones included. The explicit re-exports are what a
static analyser reads; the alias is what runs.
"""

import sys

from ..specs import mode_footprint as _moved
from ..specs.mode_footprint import *  # noqa: F401,F403
from ..specs.mode_footprint import _BEHAVIOURS, _MIRRORED_BEHAVIOURS, _TWO_STATE_TRANSITIONS, _direction_values, _rearm  # noqa: F401

sys.modules[__name__] = _moved

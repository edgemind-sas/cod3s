"""Compatibility path for :mod:`cod3s.specs.mode_law`.

The module carries no engine dependency and now lives in ``cod3s.specs``.
The historical path resolves to the very same module object, so both paths
share every name, private ones included. The explicit re-exports are what a
static analyser reads; the alias is what runs.
"""

import sys

from ..specs import mode_law as _moved
from ..specs.mode_law import *  # noqa: F401,F403
from ..specs.mode_law import _ModeLawBase  # noqa: F401

sys.modules[__name__] = _moved

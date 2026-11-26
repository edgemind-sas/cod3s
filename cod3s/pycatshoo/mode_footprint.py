"""Compatibility path for :mod:`cod3s.specs.mode_footprint`.

The module carries no engine dependency and now lives in ``cod3s.specs``.
The historical path resolves to the very same module object, so both paths
share every name, private ones included.
"""

import sys

from ..specs import mode_footprint as _moved

sys.modules[__name__] = _moved

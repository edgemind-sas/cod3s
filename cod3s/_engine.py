"""Deferred loading of the engine-bound part of COD3S.

The declarative part of COD3S (study schemas, mode laws, sequences, naming)
loads on a machine where PyCATSHOO is not installed. Everything that drives
the engine is resolved on first access through :func:`engine_import`, which
turns a missing engine into an error that says so.
"""

import importlib


class EngineNotAvailableError(ImportError):
    """An engine-bound name was reached where PyCATSHOO cannot be imported."""


def is_missing_engine(exc: ImportError) -> bool:
    """Whether ``exc`` reports that PyCATSHOO is NOT INSTALLED.

    Only the absence counts: a ``ModuleNotFoundError`` for the ``Pycatshoo``
    module itself. An engine that is installed and fails to load (its native
    library missing from ``LD_LIBRARY_PATH``, a symbol it no longer exports)
    is a broken install, and that error propagates as it always did rather
    than turning the package quietly into its engine-free form.
    """
    if isinstance(exc, EngineNotAvailableError):
        return True
    return isinstance(exc, ModuleNotFoundError) and exc.name == "Pycatshoo"


def engine_import(module: str, name: str):
    """Import ``module``, which needs PyCATSHOO, on behalf of ``name``.

    Raises:
        EngineNotAvailableError: an ``ImportError`` naming PyCATSHOO, when the
            engine cannot be imported. Any other import failure propagates
            unchanged.
    """
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        if is_missing_engine(exc):
            raise EngineNotAvailableError(
                f"'{name}' needs the PyCATSHOO engine, which could not be "
                f"imported ({exc}). The declarative part of cod3s "
                "(cod3s.specs, cod3s.results, cod3s.kb, cod3s.system) works "
                "without it."
            ) from exc
        raise

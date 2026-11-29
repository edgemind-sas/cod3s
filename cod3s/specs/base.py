"""The declarative base class of COD3S, among its schemas.

:class:`ObjCOD3S` is the pydantic base every COD3S object is written on: it
resolves a ``cls`` key to the subclass of that name, so that an object is
built from a mapping and written back to one. It drives no engine, and a
library that describes a model on COD3S derives its own declarations from it.

It is defined in :mod:`cod3s.core` and served here so that such a library
reads everything it needs of COD3S from its schemas (``cod3s.specs``) and its
results (``cod3s.results``), and nothing from the part that runs a model.
"""

from cod3s.core import ObjCOD3S

__all__ = ["ObjCOD3S"]

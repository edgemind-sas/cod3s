"""Legacy PyCATSHOO sequence model (engine-bound through ``PycTransition``)."""

import typing

import pydantic

from ..core import ObjCOD3S
from .automaton import PycTransition


# NOTE RD:
# This class should be deprecated.
# Use Sequence object instead
# Warning: PycSequence can be still use in COD3S-API Interactive simulator
class PycSequence(ObjCOD3S):
    # Parametres
    probability: float = pydantic.Field(None, description="Sequence probability")

    nb_occurrences: int = pydantic.Field(None, description="Sequence occurrence number")

    target_event: str = pydantic.Field(None, description="Target event")

    transitions: typing.List[PycTransition] = pydantic.Field(
        [], description="Liste de transition"
    )

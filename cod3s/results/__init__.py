"""Engine-independent result structures (sequences and their analysis)."""

from .sequence import (
    SEQUENCE_ARTIFACT_SCHEMA_VERSION,
    SeqEvent,
    Sequence,
    SequenceAnalyser,
    persist_sequence_analysis_artifacts,
    serialise_analyser,
)

__all__ = [
    "SEQUENCE_ARTIFACT_SCHEMA_VERSION",
    "SeqEvent",
    "Sequence",
    "SequenceAnalyser",
    "persist_sequence_analysis_artifacts",
    "serialise_analyser",
]

"""Engine-independent result structures (sequences and their analysis).

The contract itself (file names, column order, envelope version) is
:mod:`cod3s.results.contract`, which imports nothing.
"""

from .contract import (
    INDICATOR_CSV_COLUMNS,
    INDICATORS_CSV_NAME,
    SEQUENCE_ARTIFACT_SCHEMA_VERSION,
    SEQUENCE_ARTIFACT_SUPPORTED_MAJORS,
    SEQUENCES_MINIMAL_NAME,
    UnsupportedSequenceArtifactVersion,
    check_sequence_artifact_version,
)
from .sequence import (
    SeqEvent,
    Sequence,
    SequenceAnalyser,
    persist_sequence_analysis_artifacts,
    serialise_analyser,
)

__all__ = [
    "INDICATOR_CSV_COLUMNS",
    "INDICATORS_CSV_NAME",
    "SEQUENCE_ARTIFACT_SCHEMA_VERSION",
    "SEQUENCE_ARTIFACT_SUPPORTED_MAJORS",
    "SEQUENCES_MINIMAL_NAME",
    "UnsupportedSequenceArtifactVersion",
    "check_sequence_artifact_version",
    "SeqEvent",
    "Sequence",
    "SequenceAnalyser",
    "persist_sequence_analysis_artifacts",
    "serialise_analyser",
]

"""The results contract every engine writes and every reader reads.

Two artefacts carry the results of a study, whatever engine ran it:

- ``indicators.csv``: one row per indicator, statistic and instant, in the
  column order of :data:`INDICATOR_CSV_COLUMNS`. These are the columns of the
  indicators a study declares (on an attribute, on an automaton state). A
  writer may append columns of its own after these (PyCATSHOO appends an
  indicator's metadata); a reader finds a column by its header and relies on
  this order for the leading ones only.
- ``sequences_minimal.json``: the envelope :func:`serialise_analyser` writes,
  versioned by ``SEQUENCE_ARTIFACT_SCHEMA_VERSION``.

This module imports nothing: an engine launcher reads these names without
loading pandas or an engine.
"""

from __future__ import annotations

from typing import Any

#: File names of the two artefacts, beside a study's other outputs.
INDICATORS_CSV_NAME = "indicators.csv"
SEQUENCES_MINIMAL_NAME = "sequences_minimal.json"

#: The leading columns of ``indicators.csv``, in order.
INDICATOR_CSV_COLUMNS = (
    "name",
    "label",
    "description",
    "comp",
    "attr",
    "operator",
    "value_test",
    "type",
    "measure",
    "stat",
    "instant",
    "values",
    "unit",
)

#: JSON envelope version of ``sequences_minimal.json``. Bump when the
#: envelope shape changes (not when ``Sequence``'s own schema evolves: that
#: one is governed by Pydantic's per-field defaults).
SEQUENCE_ARTIFACT_SCHEMA_VERSION = "1.0.0"

#: The majors of the envelope this reader understands.
SEQUENCE_ARTIFACT_SUPPORTED_MAJORS = (1,)


class UnsupportedSequenceArtifactVersion(ValueError):
    """A sequence envelope states a version this reader does not understand."""

    def __init__(self, version: Any):
        self.version = version
        supported = ", ".join(str(major) for major in SEQUENCE_ARTIFACT_SUPPORTED_MAJORS)
        super().__init__(
            f"sequence artefact version {version!r} is not supported: this reader "
            f"understands major(s) {supported} (it writes {SEQUENCE_ARTIFACT_SCHEMA_VERSION})"
        )


def check_sequence_artifact_version(version: Any) -> str:
    """Return ``version`` if this reader understands its major.

    Minor and patch drift is tolerated; an unknown major, or a value that is
    not a semver, raises :class:`UnsupportedSequenceArtifactVersion`, whose
    message names the version.
    """
    parts = version.split(".") if isinstance(version, str) else []
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise UnsupportedSequenceArtifactVersion(version)
    if int(parts[0]) not in SEQUENCE_ARTIFACT_SUPPORTED_MAJORS:
        raise UnsupportedSequenceArtifactVersion(version)
    return version

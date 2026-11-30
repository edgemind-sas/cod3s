"""The results contract of the base: file names, column order, envelope version."""

from __future__ import annotations

import subprocess
import sys

import pytest

from cod3s import results
from cod3s.results import contract


def test_the_contract_is_served_by_the_results_package():
    for name in (
        "INDICATOR_CSV_COLUMNS",
        "INDICATORS_CSV_NAME",
        "SEQUENCES_MINIMAL_NAME",
        "SEQUENCE_ARTIFACT_SCHEMA_VERSION",
        "check_sequence_artifact_version",
    ):
        assert getattr(results, name) is getattr(contract, name)


def test_the_leading_columns_of_indicators_csv():
    assert contract.INDICATOR_CSV_COLUMNS == (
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


def test_the_envelope_is_written_at_the_contract_version():
    from cod3s.results import SequenceAnalyser, serialise_analyser
    import json

    payload = json.loads(serialise_analyser(SequenceAnalyser()))
    assert payload["schema_version"] == contract.SEQUENCE_ARTIFACT_SCHEMA_VERSION


@pytest.mark.parametrize("version", ["1.0.0", "1.4.2"])
def test_a_known_major_of_the_envelope_is_read(version):
    assert contract.check_sequence_artifact_version(version) == version


@pytest.mark.parametrize("version", ["2.0.0", "0.1.0", "1.0", "¹.0.0", None, 1])
def test_an_unknown_major_of_the_envelope_is_refused_naming_the_version(version):
    with pytest.raises(contract.UnsupportedSequenceArtifactVersion) as caught:
        contract.check_sequence_artifact_version(version)
    assert repr(version) in str(caught.value)


def test_reading_the_contract_loads_nothing_else():
    """An engine launcher reads these names without pandas or an engine."""
    probe = (
        "import sys, importlib.util;"
        "spec = importlib.util.spec_from_file_location('contract', sys.argv[1]);"
        "module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module);"
        "assert 'pandas' not in sys.modules and 'Pycatshoo' not in sys.modules"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe, contract.__file__], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr

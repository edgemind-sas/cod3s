"""The declarative part of COD3S loads on a machine without PyCATSHOO.

Each scenario runs in a subprocess whose import system refuses
``Pycatshoo``. Nothing is planted in ``sys.modules``: the engine is made
unfindable, which is what an install without the binary looks like.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

_BLOCK_ENGINE = textwrap.dedent("""
    import importlib.abc
    import sys


    class _NoEngine(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name == "Pycatshoo" or name.startswith("Pycatshoo."):
                raise ModuleNotFoundError(
                    "No module named 'Pycatshoo'", name="Pycatshoo"
                )
            return None


    sys.meta_path.insert(0, _NoEngine())
    """)


def _run_without_engine(body: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", _BLOCK_ENGINE + textwrap.dedent(body)],
        capture_output=True,
        text=True,
        timeout=120,
    )


def _assert_ok(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 0, result.stderr


def test_import_cod3s_without_engine() -> None:
    _assert_ok(_run_without_engine("""
            import cod3s
            import cod3s.pycatshoo
            import cod3s.specs
            import cod3s.results
            import cod3s.scripts.study_runner

            assert "Pycatshoo" not in sys.modules
            assert cod3s.__version__
            """))


def test_the_declarative_base_is_served_among_the_schemas() -> None:
    """A library describing a model on COD3S reads its base from ``cod3s.specs``."""
    _assert_ok(_run_without_engine("""
            import cod3s
            import cod3s.specs
            from cod3s.specs.base import ObjCOD3S

            assert ObjCOD3S is cod3s.ObjCOD3S is cod3s.specs.ObjCOD3S

            class Declared(ObjCOD3S):
                level: float = 0.0

            built = ObjCOD3S.from_dict({"cls": "Declared", "level": 2.5})
            assert type(built) is Declared and built.level == 2.5
            assert "Pycatshoo" not in sys.modules
            """))


def test_declarative_structures_build_without_engine() -> None:
    _assert_ok(_run_without_engine("""
            import cod3s
            from cod3s.results.sequence import SeqEvent, Sequence
            from cod3s.specs import StudyYaml
            from cod3s.specs.conditions import sanitize_cond_format
            from cod3s.specs.mode_footprint import mode_footprint
            from cod3s.specs.mode_law import ModeLawExp, parse_mode_law
            from cod3s.specs.naming import (
                cc_comb_suffix,
                factorize_target_names,
                order_param_name,
            )
            from cod3s.specs.simulation import InstantLinearRange, MCSimulationParam

            study = StudyYaml.model_validate(
                {
                    "name": "no-engine",
                    "failure_modes": [
                        {
                            "cls": "ObjFMExp",
                            "fm_name": "frun",
                            "targets": ["pump_1"],
                            "failure_param": [1e-3],
                            "repair_param": [0.1],
                        }
                    ],
                    "simulation": {"nb_runs": 10, "schedule": [{"instant": 100}]},
                }
            )
            assert study.failure_modes[0].fm_name == "frun"

            law = parse_mode_law({"cls": "exp", "rate": [1e-3, 1e-5]})
            assert isinstance(law, ModeLawExp)
            assert cod3s.parse_mode_law is parse_mode_law
            assert callable(mode_footprint)

            params = MCSimulationParam(
                nb_runs=3,
                schedule=[0, InstantLinearRange(start=0, end=10, nvalues=3), 15],
            )
            assert params.get_instants_list() == [0, 0.0, 5.0, 10.0, 15]

            assert cc_comb_suffix([0, 1], 3) == "__cc_1_2"
            assert order_param_name("lambda", 2, 3) == "lambda__2_o_3"
            assert factorize_target_names(["pump1", "pump2"]) == "pumpX"
            assert sanitize_cond_format({"attr": "x"}) == [[{"attr": "x"}]]

            kb = cod3s.KB(name="kb", version="1.0.0", component_classes={})
            assert kb.name == "kb"
            assert Sequence and SeqEvent
            assert "Pycatshoo" not in sys.modules
            """))


@pytest.mark.parametrize(
    "access",
    [
        "cod3s.PycSystem",
        "cod3s.ObjFM",
        "cod3s.pycatshoo.PycComponent",
        "cod3s.pycatshoo.component",
        "cod3s.pycatshoo.sequence.PycSequence",
    ],
)
def test_engine_bound_name_names_the_missing_engine(access: str) -> None:
    result = _run_without_engine(f"""
        import cod3s
        import cod3s.pycatshoo.sequence

        try:
            {access}
        except ImportError as exc:
            assert "PyCATSHOO" in str(exc), str(exc)
        else:
            raise SystemExit("expected an ImportError naming PyCATSHOO")
        """)
    _assert_ok(result)


def test_the_package_says_the_engine_is_absent() -> None:
    _assert_ok(_run_without_engine("""
            import inspect

            import cod3s
            import cod3s.pycatshoo.mode_law

            assert cod3s.pycatshoo.ENGINE_AVAILABLE is False
            # Walking the package does not trip on the deferred names.
            assert "PycSystem" not in dir(cod3s)
            inspect.getmembers(cod3s)
            inspect.getmembers(cod3s.pycatshoo)
            """))


def test_a_broken_engine_install_is_not_read_as_an_absent_engine() -> None:
    """Installed but unloadable is an error at import, as it always was."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            textwrap.dedent("""
                import importlib.abc
                import sys


                class _Broken(importlib.abc.MetaPathFinder):
                    def find_spec(self, name, path=None, target=None):
                        if name == "Pycatshoo":
                            raise ImportError(
                                "libPycatshoo.so: cannot open shared object file",
                                name="Pycatshoo",
                            )
                        return None


                sys.meta_path.insert(0, _Broken())
                try:
                    import cod3s
                except ImportError as exc:
                    assert "libPycatshoo.so" in str(exc), str(exc)
                else:
                    raise SystemExit("a broken engine was read as an absent one")
                """),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    _assert_ok(result)


def test_unknown_name_stays_an_attribute_error() -> None:
    _assert_ok(_run_without_engine("""
            import cod3s

            assert not hasattr(cod3s, "no_such_name")
            assert not hasattr(cod3s.pycatshoo, "no_such_name")
            """))


# ---------------------------------------------------------------------------
# With the engine: every historical import path yields the relocated object.
# ---------------------------------------------------------------------------

_MOVED = [
    ("cod3s.pycatshoo.mode_law", "cod3s.specs.mode_law", "parse_mode_law"),
    ("cod3s.pycatshoo.mode_law", "cod3s.specs.mode_law", "ModeLawExp"),
    ("cod3s.pycatshoo.mode_law", "cod3s.specs.mode_law", "MODE_LAW_ADAPTER"),
    ("cod3s.pycatshoo.mode_footprint", "cod3s.specs.mode_footprint", "mode_footprint"),
    ("cod3s.pycatshoo.mode_footprint", "cod3s.specs.mode_footprint", "ModeFootprint"),
    ("cod3s.pycatshoo.sequence", "cod3s.results.sequence", "Sequence"),
    ("cod3s.pycatshoo.sequence", "cod3s.results.sequence", "SeqEvent"),
    ("cod3s.pycatshoo.sequence", "cod3s.results.sequence", "SequenceAnalyser"),
    ("cod3s.pycatshoo.sequence", "cod3s.results.sequence", "_derive_fm_name"),
    ("cod3s.pycatshoo.mode_footprint", "cod3s.specs.mode_footprint", "_rearm"),
    (
        "cod3s.pycatshoo.sequence",
        "cod3s.results.sequence",
        "persist_sequence_analysis_artifacts",
    ),
    (
        "cod3s.pycatshoo.sequence",
        "cod3s.results.sequence",
        "SEQUENCE_ARTIFACT_SCHEMA_VERSION",
    ),
    ("cod3s.pycatshoo.system", "cod3s.specs.simulation", "MCSimulationParam"),
    ("cod3s.pycatshoo.system", "cod3s.specs.simulation", "InstantLinearRange"),
    ("cod3s.pycatshoo.fm_wiring", "cod3s.specs.naming", "cc_comb_suffix"),
    ("cod3s.pycatshoo.fm_wiring", "cod3s.specs.naming", "order_param_name"),
    ("cod3s.pycatshoo.fm_wiring", "cod3s.specs.naming", "DEFAULT_ORDER_PARAM_PREFIX"),
    ("cod3s.pycatshoo.common", "cod3s.specs.conditions", "sanitize_cond_format"),
    ("cod3s.pycatshoo.common", "cod3s.specs.conditions", "parse_inequality"),
    ("cod3s.pycatshoo.common", "cod3s.specs.conditions", "parse_quantile"),
]


#: The historical modules that still import the engine themselves: their
#: cases need it. The others run on a machine without it too.
_ENGINE_BOUND_OLD_PATHS = ("cod3s.pycatshoo.system", "cod3s.pycatshoo.common")


@pytest.mark.parametrize(("old_path", "new_path", "name"), _MOVED)
def test_historical_path_yields_the_relocated_object(
    old_path: str, new_path: str, name: str
) -> None:
    import importlib

    if old_path in _ENGINE_BOUND_OLD_PATHS:
        pytest.importorskip("Pycatshoo")
    old = getattr(importlib.import_module(old_path), name)
    new = getattr(importlib.import_module(new_path), name)
    assert old is new


def test_package_level_names_survive_the_deferred_loading() -> None:
    """The names ``import cod3s`` used to bind eagerly are all still served."""
    pytest.importorskip("Pycatshoo")
    import cod3s
    import cod3s.pycatshoo as pycatshoo_pkg

    assert pycatshoo_pkg.ENGINE_AVAILABLE is True
    for name in sorted(pycatshoo_pkg.LAZY_NAMES):
        assert getattr(pycatshoo_pkg, name) is not None
    for name in sorted(pycatshoo_pkg.LAZY_NAMES - {"system"}):
        assert getattr(cod3s, name) is getattr(pycatshoo_pkg, name)
    # ``cod3s.system`` is the declarative module, as before.
    assert cod3s.system.System is cod3s.System
    assert callable(cod3s.mode_footprint)
    assert callable(pycatshoo_pkg.mode_footprint)

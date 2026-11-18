"""Held effects of several modes on one variable, arbitrated by rank.

Two modes holding different values on the same variable of the same
target never settle: each clamp wakes the other one up, and
``stepForward`` never returns. A mode declaring ``effects_priority``
hands its held effects to a single arbiter per (target, variable), which
writes the value of the active writer of highest rank, recomputed at
every occurrence and every repair, and writes nothing when no writer is
active (a reinitialised variable then falls back on its own, a one-shot
hand-back written at the repair edge stays until a writer is active
again).

Every scenario that runs the engine goes through a subprocess with a
timeout, so a livelock fails the test instead of hanging the suite.

Delay laws give deterministic timelines. The rank-0 mode ("compromise")
and the rank-1 mode ("failure") are scheduled so that, sampled at
``SCHEDULE``:

* compromise first: compromise occ 1, rep 4; failure occ 2, rep 3;
* failure first: failure occ 1, rep 4; compromise occ 2 (rep after the horizon).
"""

import json
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import Pycatshoo as Pyc
import pydantic
import pytest

import cod3s
from cod3s.pycatshoo.system import PycMCSimulationParam, PycSystem
from cod3s.scripts.study_runner import add_failure_modes
from cod3s.specs.study_yaml import FailureModeSpec

BEHAVIOURS = ["internal", "external", "external_rep_indep"]

NOMINAL_GAIN = 1.0
COMPROMISED_GAIN = 0.1
FAILED_GAIN = 0.0

NOMINAL_FORCED = 40.0
COMPROMISED_FORCED = 10.0
FAILED_FORCED = 0.0

SCHEDULE = [0.0, 1.5, 2.5, 3.5, 4.5]

#: Seconds a scenario subprocess may take (interpreter start included).
SUBPROCESS_TIMEOUT = 60.0
#: Wall-clock budget of the H2-shaped Monte Carlo simulation itself.
H2_BUDGET_SECONDS = 10.0


class PriorityStore(cod3s.PycComponent):
    """Target: reinitialised ``gain`` and persistent ``forced_value``."""

    def __init__(self, name, **kwargs):
        super().__init__(name, **kwargs)
        self.gain = self.addVariable("gain", Pyc.TVarType.t_double, NOMINAL_GAIN)
        self.gain.setReinitialized(True)
        self.forced_value = self.addVariable(
            "forced_value", Pyc.TVarType.t_double, NOMINAL_FORCED
        )
        self.forced_value.setReinitialized(False)


@pytest.fixture(autouse=True)
def _release_pycatshoo_singleton_per_test():
    yield
    cod3s.terminate_session()


# ---------------------------------------------------------------------------
# Scenario builders (also run inside the subprocesses)
# ---------------------------------------------------------------------------


def _mode(name, targets, rank, effects, ttf, ttr, behaviour, **extra):
    spec = dict(
        cls="ObjMode2S",
        mode_name=name,
        targets=list(targets),
        behaviour=behaviour,
        occ_state="occ",
        not_occ_state="rep",
        occ_law={"cls": "delay", "time": ttf},
        not_occ_law={"cls": "delay", "time": ttr},
        occ_effects=dict(effects),
    )
    if rank is not None:
        spec["effects_priority"] = rank
    spec.update(extra)
    return spec


def _timeline(modes, var, name, schedule=SCHEDULE):
    system = PycSystem(name=name)
    system.add_component(name="S", cls="PriorityStore")
    for spec in modes:
        system.add_component(**spec)
    ind = system.add_indicator_var(component="S", var=var, stats=["mean"], name=var)[0]
    system.simulate(PycMCSimulationParam(nb_runs=1, schedule=schedule, seed=1))
    assert ind.values["instant"].to_list() == schedule
    return [round(v, 6) for v in ind.values["values"].to_list()]


def scenario_two_gains(behaviour, gains, ranks):
    """Compromise occ 1 / rep 4, failure occ 2 / rep 3, on ``gain``."""
    compromise_gain, failure_gain = gains
    compromise_rank, failure_rank = ranks
    return _timeline(
        [
            _mode(
                "compromise",
                ["S"],
                compromise_rank,
                {"gain": compromise_gain},
                1.0,
                3.0,
                behaviour,
            ),
            _mode(
                "failure",
                ["S"],
                failure_rank,
                {"gain": failure_gain},
                2.0,
                1.0,
                behaviour,
            ),
        ],
        "gain",
        name="SysTwoGains",
    )


def scenario_compromise_then_failure(behaviour):
    return scenario_two_gains(behaviour, (COMPROMISED_GAIN, FAILED_GAIN), (0, 1))


def scenario_failure_then_compromise(behaviour):
    """Failure occ 1 / rep 4, compromise occ 2 (still active at 4.5)."""
    return _timeline(
        [
            _mode("failure", ["S"], 1, {"gain": FAILED_GAIN}, 1.0, 3.0, behaviour),
            _mode(
                "compromise", ["S"], 0, {"gain": COMPROMISED_GAIN}, 2.0, 10.0, behaviour
            ),
        ],
        "gain",
        name="SysFailureFirst",
    )


def scenario_forced_value_hand_back(behaviour):
    """Compromise-then-failure timeline on a persistent variable handed back at each repair.

    Sampled just after the failure's repair (3.001): no continuous step
    exists, so the value read there is the one left by the repair instant.
    """
    hand_back = {"not_occ_effects_trans": {"forced_value": NOMINAL_FORCED}}
    return _timeline(
        [
            _mode(
                "compromise",
                ["S"],
                0,
                {"forced_value": COMPROMISED_FORCED},
                1.0,
                3.0,
                behaviour,
                **hand_back,
            ),
            _mode(
                "failure",
                ["S"],
                1,
                {"forced_value": FAILED_FORCED},
                2.0,
                1.0,
                behaviour,
                **hand_back,
            ),
        ],
        "forced_value",
        name="SysForcedValue",
        schedule=[0.0, 1.5, 2.5, 3.001, 3.5, 4.5],
    )


def scenario_h2_shape(behaviour):
    """Three sensors: a CC mode of orders 1 to 3 (rank 1, gain 0) against
    a CC mode of order 3 alone (rank 0, gain 0.1). Returns the wall-clock
    time of the simulation and the final mean gain of each sensor."""
    targets = ["S1", "S2", "S3"]
    system = PycSystem(name="SysH2Shape")
    for target in targets:
        system.add_component(name=target, cls="PriorityStore")
    system.add_component(
        cls="ObjMode2S",
        mode_name="read_zero",
        targets=targets,
        behaviour=behaviour,
        occ_state="occ",
        not_occ_state="rep",
        occ_law={"cls": "exp", "rate": [0.3, 0.2, 0.1]},
        not_occ_law={"cls": "exp", "rate": [1.0, 1.0, 1.0]},
        occ_effects={"gain": FAILED_GAIN},
        effects_priority=1,
    )
    system.add_component(
        cls="ObjMode2S",
        mode_name="falsify",
        targets=targets,
        behaviour=behaviour,
        occ_state="occ",
        not_occ_state="rep",
        # Order 3 alone occurs (exp rate 0 never fires). The order-1 return
        # law stays active: external_rep_indep repairs each target with it.
        occ_law={"cls": "exp", "rate": [0.0, 0.0, 0.5]},
        not_occ_law={"cls": "exp", "rate": [0.5, 0.5, 0.5]},
        occ_effects={"gain": COMPROMISED_GAIN},
        effects_priority=0,
    )
    indicators = [
        system.add_indicator_var(
            component=target, var="gain", stats=["mean"], name=f"{target}_gain"
        )[0]
        for target in targets
    ]
    start = time.perf_counter()
    system.simulate(
        PycMCSimulationParam(
            nb_runs=200, schedule=[float(t) for t in range(0, 51, 5)], seed=7
        )
    )
    elapsed = time.perf_counter() - start
    return {
        "elapsed": elapsed,
        "final_gain": [float(ind.values["values"].iloc[-1]) for ind in indicators],
    }


def _run_scenario(scenario, *args, timeout=SUBPROCESS_TIMEOUT):
    """Run ``scenario(*args)`` of this module in a fresh interpreter.

    Returns its JSON-decoded result, or the string ``"timeout"`` when the
    engine did not return within ``timeout`` seconds.
    """
    code = textwrap.dedent(f"""
        import importlib.util, json, sys
        spec = importlib.util.spec_from_file_location(
            "effects_priority_scenarios", {str(Path(__file__))!r}
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = getattr(module, {scenario.__name__!r})(*json.loads(sys.argv[1]))
        print("RESULT:" + json.dumps(result))
        """)
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code, json.dumps(list(args))],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return "timeout"
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT:")]
    assert proc.returncode == 0 and lines, (
        f"scenario {scenario.__name__}{args} failed:\n{proc.stdout[-3000:]}\n"
        f"{proc.stderr[-3000:]}"
    )
    return json.loads(lines[-1][len("RESULT:") :])


# ---------------------------------------------------------------------------
# Behaviour: the active writer of highest rank wins, no livelock
# ---------------------------------------------------------------------------


def test_without_priority_two_different_held_values_still_livelock():
    """The arbiter is opt-in: without ``effects_priority`` the historical
    pair (gains 0.8 and 0 held together from 2 to 3) still never returns.
    This is the reproduction the arbiter is measured against."""
    assert (
        _run_scenario(
            scenario_two_gains, "internal", [0.8, 0.0], [None, None], timeout=8.0
        )
        == "timeout"
    )


@pytest.mark.parametrize("behaviour", BEHAVIOURS)
def test_failure_over_compromise_then_compromise_after_repair(behaviour):
    """0.1 when the compromise occurs, 0 while the failure is active too,
    0.1 again once the failure is repaired, nominal once both are gone."""
    assert _run_scenario(scenario_compromise_then_failure, behaviour) == [
        NOMINAL_GAIN,
        COMPROMISED_GAIN,
        FAILED_GAIN,
        COMPROMISED_GAIN,
        NOMINAL_GAIN,
    ]


@pytest.mark.parametrize("behaviour", BEHAVIOURS)
def test_failure_first_then_compromise_stays_failed(behaviour):
    assert _run_scenario(scenario_failure_then_compromise, behaviour) == [
        NOMINAL_GAIN,
        FAILED_GAIN,
        FAILED_GAIN,
        FAILED_GAIN,
        COMPROMISED_GAIN,
    ]


@pytest.mark.parametrize("behaviour", BEHAVIOURS)
def test_forced_value_holds_the_lower_rank_right_after_the_repair(behaviour):
    """The failure's repair hands the nominal value back once; the arbiter,
    woken by that write, puts the compromise's value back at once."""
    assert _run_scenario(scenario_forced_value_hand_back, behaviour) == [
        NOMINAL_FORCED,
        COMPROMISED_FORCED,
        FAILED_FORCED,
        COMPROMISED_FORCED,
        COMPROMISED_FORCED,
        NOMINAL_FORCED,
    ]


@pytest.mark.parametrize("behaviour", BEHAVIOURS)
def test_h2_shape_common_cause_pair_finishes_quickly(behaviour):
    result = _run_scenario(scenario_h2_shape, behaviour)
    assert result != "timeout"
    assert result["elapsed"] < H2_BUDGET_SECONDS
    # Each sensor spends time failed (0), compromised (0.1) and nominal (1).
    for gain in result["final_gain"]:
        assert 0.0 < gain < NOMINAL_GAIN


# ---------------------------------------------------------------------------
# Construction: refusals and their accepted counterparts
# ---------------------------------------------------------------------------


def _system(name):
    system = PycSystem(name=name)
    system.add_component(name="S", cls="PriorityStore")
    return system


@pytest.mark.parametrize("behaviour", BEHAVIOURS)
def test_same_rank_different_values_is_refused_naming_both_modes(behaviour):
    system = _system("SysSameRankRefused")
    system.add_component(
        **_mode("falsify_a", ["S"], 0, {"gain": 0.1}, 1.0, 1.0, behaviour)
    )
    with pytest.raises(ValueError, match=r"falsify_a.*falsify_b|falsify_b.*falsify_a"):
        system.add_component(
            **_mode("falsify_b", ["S"], 0, {"gain": 0.5}, 1.0, 1.0, behaviour)
        )


def test_same_rank_same_value_is_accepted():
    system = _system("SysSameRankSameValue")
    system.add_component(
        **_mode("falsify_a", ["S"], 0, {"gain": 0.1}, 1.0, 1.0, "internal")
    )
    system.add_component(
        **_mode("falsify_b", ["S"], 0, {"gain": 0.1}, 1.0, 1.0, "internal")
    )


def test_held_repair_effect_writes_at_its_mode_rank():
    """A held repair effect is a writer of its mode's rank: it may not
    hold, at the same rank, another value than a sibling's held value."""
    system = _system("SysHeldRepairRank")
    system.add_component(**_mode("a", ["S"], 0, {"gain": 0.1}, 1.0, 1.0, "internal"))
    with pytest.raises(ValueError, match=r"\ba\b.*\bb\b|\bb\b.*\ba\b"):
        system.add_component(
            **_mode(
                "b", ["S"], 0, {}, 1.0, 1.0, "internal", not_occ_effects={"gain": 0.5}
            )
        )


@pytest.mark.parametrize("arbitrated_first", [True, False])
def test_arbitrated_and_direct_writers_on_one_variable_are_refused(arbitrated_first):
    system = _system("SysMixedRefused")
    arbitrated = _mode("failure", ["S"], 1, {"gain": 0.0}, 1.0, 1.0, "internal")
    direct = _mode("legacy", ["S"], None, {"gain": 0.5}, 1.0, 1.0, "internal")
    first, second = (arbitrated, direct) if arbitrated_first else (direct, arbitrated)
    system.add_component(**first)
    with pytest.raises(ValueError, match=r"failure.*legacy|legacy.*failure"):
        system.add_component(**second)


def test_a_one_shot_hand_back_is_not_a_direct_writer():
    """The nominal value written once at the repair edge does not count."""
    system = _system("SysHandBackAccepted")
    system.add_component(
        **_mode("failure", ["S"], 1, {"forced_value": 0.0}, 1.0, 1.0, "internal")
    )
    system.add_component(
        **_mode(
            "release",
            ["S"],
            None,
            {},
            1.0,
            1.0,
            "internal",
            not_occ_effects_trans={"forced_value": NOMINAL_FORCED},
        )
    )


def test_effects_priority_travels_through_the_generic_spec():
    raw = _mode("failure", ["S"], 1, {"gain": 0.0}, 1.0, 1.0, "internal")
    raw["fm_name"] = raw.pop("mode_name")
    spec = pydantic.TypeAdapter(FailureModeSpec).validate_python(raw)
    assert spec.model_dump()["effects_priority"] == 1
    system = _system("SysSpecPriority")
    assert add_failure_modes(system, [spec]) == 1
    assert system.comp["S__failure"].effects_priority == 1

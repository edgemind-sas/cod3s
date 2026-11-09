"""The uniform occurrence law: spec, construction, simulation, isimu.

The law draws the delay of a direction uniformly in ``[low, high]`` each
time the direction arms. It is the only law with two parameters per CC
order, so the parameter variables come in pairs (``occ_low`` /
``occ_high``). The statistical locks compare the simulated firing date
with the closed form: mean ``(low + high) / 2`` and CDF
``(t - low) / (high - low)`` on the support.
"""

import math

import Pycatshoo as Pyc
import pytest

import cod3s
from cod3s import ObjMode2S
from cod3s.pycatshoo.automaton import UniformOccDistribution
from cod3s.pycatshoo.mode_law import ModeLawUniform, parse_mode_law
from cod3s.pycatshoo.system import PycMCSimulationParam, PycSystem


class Equipment(cod3s.PycComponent):
    def __init__(self, name, **kwargs):
        super().__init__(name, **kwargs)
        self.working = self.addVariable("working", Pyc.TVarType.t_bool, True)
        self.working.setReinitialized(True)


@pytest.fixture
def pyc_session():
    cod3s.terminate_session()
    yield
    cod3s.terminate_session()


class TestSpec:
    def test_scalar_values_are_one_pair(self):
        assert ModeLawUniform(low=2, high=5).values() == [(2, 5)]

    def test_vector_values_are_per_order_pairs(self):
        law = ModeLawUniform(low=[1, None], high=[3, None])
        assert law.values() == [(1, 3), (None, None)]

    def test_param_fields(self):
        assert ModeLawUniform.param_fields == ("low", "high")

    def test_single_parameter_laws_keep_one_field(self):
        from cod3s.pycatshoo.mode_law import ModeLawDelay, ModeLawExp, ModeLawInst

        assert ModeLawExp.param_fields == ("rate",)
        assert ModeLawDelay.param_fields == ("time",)
        assert ModeLawInst.param_fields == ("prob",)

    def test_high_below_low_rejected(self):
        with pytest.raises(ValueError, match="high must be >= low"):
            ModeLawUniform(low=5, high=2)

    def test_negative_bound_rejected(self):
        with pytest.raises(ValueError, match=">= 0"):
            ModeLawUniform(low=-1, high=2)

    def test_shape_mismatch_rejected(self):
        with pytest.raises(ValueError, match="same shape"):
            ModeLawUniform(low=[1, 2], high=3)

    def test_half_inactive_order_rejected(self):
        with pytest.raises(ValueError, match="both be set"):
            ModeLawUniform(low=[1, None], high=[3, 4])

    def test_degenerate_interval_accepted(self):
        assert ModeLawUniform(low=4, high=4).values() == [(4, 4)]

    def test_always_active_unless_none(self):
        law = ModeLawUniform(low=0, high=0)
        assert law.is_active_value((0, 0)) is True
        assert law.is_active_value(0) is True
        assert law.is_active_value(None) is False

    def test_to_bkd_law(self):
        law = ModeLawUniform(low=1, high=3)
        assert law.to_bkd_law((1, 3)) == {"cls": "uniform", "low": 1, "high": 3}

    def test_to_bkd_law_wrong_arity_rejected(self):
        with pytest.raises(ValueError, match="expects 2"):
            ModeLawUniform(low=1, high=3).to_bkd_law(1)

    def test_parse_round_trip(self):
        law = parse_mode_law({"cls": "uniform", "low": 1.0, "high": 2.0})
        assert isinstance(law, ModeLawUniform)
        assert law.model_dump() == {"cls": "uniform", "low": 1.0, "high": 2.0}

    def test_occurrence_distribution_is_not_deterministic(self):
        # The base class defaults to deterministic: the uniform must not
        # inherit it, or the isimu mask would treat it as a fixed delay.
        assert UniformOccDistribution.is_occ_time_deterministic is False

    def test_occurrence_distribution_bounds_checked(self):
        with pytest.raises(ValueError, match="high must be >= low"):
            UniformOccDistribution(low=3, high=1)


class TestConstruction:
    def test_two_parameter_variables_per_direction(self, pyc_session):
        system = PycSystem(name="UnifVars")
        Equipment("E1")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1"],
            occ_law={"cls": "uniform", "low": 1.0, "high": 3.0},
            not_occ_law={"cls": "delay", "time": 1.0},
            occ_effects={"working": False},
        )
        assert sorted(v.basename() for v in mode.variables()) == [
            "not_occ_time",
            "occ_high",
            "occ_low",
        ]
        assert system is not None

    def test_ccf_order_two_builds_paired_variables(self, pyc_session):
        PycSystem(name="UnifCC")
        Equipment("E1")
        Equipment("E2")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1", "E2"],
            occ_law={"cls": "uniform", "low": [1.0, 2.0], "high": [3.0, 4.0]},
            not_occ_law={"cls": "exp", "rate": [0.1, 0.1]},
            occ_effects={"working": False},
        )
        names = {v.basename(): v.value() for v in mode.variables()}
        lows = {k: v for k, v in names.items() if k.startswith("occ_low")}
        highs = {k: v for k, v in names.items() if k.startswith("occ_high")}
        assert sorted(lows.values()) == [1.0, 2.0]
        assert sorted(highs.values()) == [3.0, 4.0]

    LAWS = {
        "exp": {"cls": "exp", "rate": 0.5},
        "delay": {"cls": "delay", "time": 2.0},
        "inst": {"cls": "inst", "prob": 0.5},
        "uniform": {"cls": "uniform", "low": 1.0, "high": 2.0},
    }

    @pytest.mark.parametrize(
        "occ,ret",
        [
            ("uniform", "exp"),
            ("uniform", "delay"),
            ("uniform", "inst"),
            ("uniform", "uniform"),
            ("exp", "uniform"),
            ("delay", "uniform"),
            ("inst", "uniform"),
        ],
    )
    def test_matrix_cells_with_uniform_construct(self, pyc_session, occ, ret):
        PycSystem(name=f"UnifMatrix_{occ}_{ret}")
        Equipment("E1")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1"],
            occ_law=dict(self.LAWS[occ]),
            not_occ_law=dict(self.LAWS[ret]),
            occ_effects={"working": False},
        )
        expected_states = 2 + (occ == "inst") + (ret == "inst")
        assert len(mode.automata_d["m"].states) == expected_states


def _fire(system, name, date=None):
    trs = system.isimu_fireable_transitions()
    idx = next(i for i, t in enumerate(trs) if t is not None and t.name == name)
    if date is None:
        system.isimu_set_transition(idx)
    else:
        system.isimu_set_transition(idx, date=date)
    return [t.name for t in system.isimu_step_forward()]


class TestInteractive:
    def test_uniform_transition_reads_back_and_is_stochastic(self, pyc_session):
        system = PycSystem(name="UnifIsimu")
        Equipment("E1")
        ObjMode2S(
            mode_name="m",
            targets=["E1"],
            occ_law={"cls": "uniform", "low": 1.0, "high": 3.0},
            not_occ_law={"cls": "delay", "time": 1.0},
            occ_effects={"working": False},
        )
        system.isimu_start()
        trs = [t for t in system.isimu_fireable_transitions() if t is not None]
        assert [t.name for t in trs] == ["occ"]
        law = trs[0].occ_law
        assert isinstance(law, UniformOccDistribution)
        assert (law.low, law.high) == (1.0, 3.0)
        assert law.is_occ_time_deterministic is False
        assert _fire(system, "occ", date=2.5) == ["occ"]
        assert system.currentTime() == pytest.approx(2.5)
        assert system.comp["E1"].working.value() is False
        system.isimu_stop()


def _first_occ_cdf(low, high, schedule, nb_runs, seed, **mode_kwargs):
    """P(first occurrence <= t) at each date of ``schedule``.

    The return direction never fires (rate 0), so ``working`` stays False
    after the first occurrence and its mean is the CDF of that date.
    """
    system = PycSystem(name="UnifMC")
    Equipment("E1")
    mode = ObjMode2S(
        mode_name="m",
        targets=["E1"],
        occ_law={"cls": "uniform", "low": low, "high": high},
        not_occ_law={"cls": "exp", "rate": 0.0},
        occ_effects={"working": False},
        **mode_kwargs,
    )
    system.add_indicator_var(component="E1", var="working", stats=["mean"], name="up")
    system.simulate(PycMCSimulationParam(nb_runs=nb_runs, schedule=schedule, seed=seed))
    up = system.indicators["up_working"].values["values"].to_list()
    return mode, [1.0 - u for u in up]


@pytest.mark.slow
class TestStatisticalLocks:
    LOW, HIGH = 2.0, 12.0
    NB_RUNS = 20000

    @staticmethod
    def _tolerance(p, n):
        # 4 sigma of a Bernoulli mean, floored for the support edges.
        return max(4.0 * math.sqrt(p * (1 - p) / n), 2e-3)

    def test_cdf_and_mean_match_closed_form(self, pyc_session):
        low, high = self.LOW, self.HIGH
        schedule = [low + k * (high - low) / 10 for k in range(11)]
        schedule = [0.0, 1.0] + schedule
        _, cdf = _first_occ_cdf(low, high, schedule, self.NB_RUNS, seed=20261109)
        for t, f in zip(schedule, cdf):
            expected = min(1.0, max(0.0, (t - low) / (high - low)))
            assert f == pytest.approx(
                expected, abs=self._tolerance(expected, self.NB_RUNS)
            ), t
        # Mean of a non-negative date from its CDF on the grid (trapezoids),
        # exact for a piecewise-linear CDF sampled at its breakpoints.
        grid = schedule[2:]
        mean = low + sum(
            (1 - (cdf[2 + i] + cdf[3 + i]) / 2) * (grid[i + 1] - grid[i])
            for i in range(len(grid) - 1)
        )
        sigma_mean = (high - low) / math.sqrt(12 * self.NB_RUNS)
        assert mean == pytest.approx((low + high) / 2, abs=4 * sigma_mean)

    def test_bounds_follow_their_variables(self, pyc_session):
        """A study overrides a law through its parameter variables: the
        draw must read the variables, not the values baked at build."""
        system = PycSystem(name="UnifVarDriven")
        Equipment("E1")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1"],
            occ_law={"cls": "uniform", "low": 2.0, "high": 12.0},
            not_occ_law={"cls": "exp", "rate": 0.0},
            occ_effects={"working": False},
        )
        variables = {v.basename(): v for v in mode.variables()}
        variables["occ_low"].setValue(20.0)
        variables["occ_high"].setValue(30.0)
        system.add_indicator_var(
            component="E1", var="working", stats=["mean"], name="up"
        )
        system.simulate(
            PycMCSimulationParam(nb_runs=4000, schedule=[0.0, 19.0, 25.0, 31.0], seed=7)
        )
        up = system.indicators["up_working"].values["values"].to_list()
        cdf = [1.0 - u for u in up]
        assert cdf[1] == 0.0
        assert cdf[2] == pytest.approx(0.5, abs=0.04)
        assert cdf[3] == 1.0

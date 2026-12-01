"""The normal occurrence law of a mode, truncated to an interval.

``{"cls": "normal", "mu", "sigma", "low", "high"}`` draws the delay of a
direction from the normal ``(mu, sigma)`` conditioned on ``[low, high]``:
the truncation renormalises the density on the interval. ``low`` is 0 and
``high`` no bound when left out. Four parameters per CC order, so the
parameter variables come in fours (``occ_mu``, ``occ_sigma``, ``occ_low``,
``occ_high``). The statistical locks compare the simulated firing date with
the closed form of the truncated normal.
"""

import json
import math
import statistics

import Pycatshoo as Pyc
import pytest

import cod3s
from cod3s import ModeLawNormal, ObjMode2S
from cod3s.pycatshoo.automaton import NormalOccDistribution
from cod3s.pycatshoo.mode_law import parse_mode_law
from cod3s.pycatshoo.system import PycMCSimulationParam, PycSystem
from cod3s.specs.mode_footprint import mode_footprint

PHI = statistics.NormalDist()


def truncated_cdf(t, mu, sigma, low=0.0, high=math.inf):
    if t <= low:
        return 0.0
    if t >= high:
        return 1.0

    def cdf(x):
        return 1.0 if math.isinf(x) else PHI.cdf((x - mu) / sigma)

    return (cdf(t) - cdf(low)) / (cdf(high) - cdf(low))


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
    def test_scalar_values_carry_the_default_bounds(self):
        assert ModeLawNormal(mu=10, sigma=2).values() == [(10, 2, 0.0, None)]

    def test_declared_bounds_are_kept(self):
        law = ModeLawNormal(mu=10, sigma=2, low=6, high=14)
        assert law.values() == [(10, 2, 6, 14)]

    def test_four_parameter_fields(self):
        assert ModeLawNormal.param_fields == ("mu", "sigma", "low", "high")
        assert ModeLawNormal.param_field == "mu"

    def test_vector_with_an_inactive_order(self):
        law = ModeLawNormal(mu=[10, None], sigma=[2, None], high=[14, None])
        assert law.values() == [(10, 2, 0.0, 14), (None, None, None, None)]
        assert law.is_active_value(law.values()[0]) is True
        assert law.is_active_value(law.values()[1]) is False

    def test_a_bound_left_none_on_an_active_order_is_the_default(self):
        law = ModeLawNormal(mu=[10, 20], sigma=[2, 3], low=[None, 5], high=[14, None])
        assert law.values() == [(10, 2, 0.0, 14), (20, 3, 5, None)]

    def test_an_absent_upper_bound_stays_out_of_the_values(self):
        """What a mode declares is read back into a document, which has no
        ``Infinity``: the absent bound is ``None`` there, ``+inf`` only in
        the engine's parameter variable."""
        law = ModeLawNormal(mu=10, sigma=2)
        json.dumps(law.values(), allow_nan=False)
        assert law.absent_param_value(3) == math.inf
        assert [law.absent_param_value(i) for i in range(3)] == [None, None, None]

    def test_wire_dict_parses(self):
        law = parse_mode_law({"cls": "normal", "mu": 10, "sigma": 2})
        assert isinstance(law, ModeLawNormal)

    def test_backend_law_carries_the_four_parameters(self):
        law = ModeLawNormal(mu=10, sigma=2)
        assert law.to_bkd_law((1, 2, 3, 4)) == {
            "cls": "normal",
            "mu": 1,
            "sigma": 2,
            "low": 3,
            "high": 4,
        }
        with pytest.raises(ValueError, match="expects 4"):
            law.to_bkd_law(1)

    @pytest.mark.parametrize(
        "fields, message",
        [
            ({"mu": 10, "sigma": 0}, "sigma must be > 0"),
            ({"mu": 10, "sigma": -1}, "sigma must be > 0"),
            ({"mu": math.inf, "sigma": 1}, "mu must be finite"),
            ({"mu": 10, "sigma": 2, "low": -1}, "low must be >= 0"),
            ({"mu": 10, "sigma": 2, "low": 5, "high": 5}, "high must be > low"),
            ({"mu": 10, "sigma": 2, "low": 5, "high": 3}, "high must be > low"),
            ({"mu": -1000, "sigma": 1}, "puts no probability"),
            ({"mu": [10, 20], "sigma": 2}, "sigma must have the shape of mu"),
            ({"mu": [10, 20], "sigma": [2, 3], "low": 1}, "low must have the shape"),
            (
                {"mu": [10, 20], "sigma": [2, 3], "high": [14]},
                "high must have the shape",
            ),
            ({"mu": [10, None], "sigma": [2, 3]}, "both be set or both be None"),
            (
                {"mu": [10, None], "sigma": [2, None], "high": [14, 15]},
                "an inactive order",
            ),
        ],
    )
    def test_ill_posed_law_is_refused(self, fields, message):
        with pytest.raises(ValueError, match=message):
            ModeLawNormal(**fields)

    def test_unknown_field_is_refused(self):
        with pytest.raises(ValueError):
            parse_mode_law({"cls": "normal", "mu": 1, "sigma": 1, "rate": 2})

    def test_footprint_counts_a_normal_mode_as_any_delay(self):
        normal = mode_footprint(
            occ_law={"cls": "normal", "mu": 10.0, "sigma": 2.0},
            not_occ_law={"cls": "delay", "time": 1.0},
            n_targets=1,
        )
        delay = mode_footprint(
            occ_law={"cls": "delay", "time": 10.0},
            not_occ_law={"cls": "delay", "time": 1.0},
            n_targets=1,
        )
        assert normal == delay


class TestConstruction:
    def test_four_parameter_variables_per_direction(self, pyc_session):
        PycSystem(name="NormVars")
        Equipment("E1")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1"],
            occ_law={"cls": "normal", "mu": 10.0, "sigma": 2.0, "low": 4.0},
            not_occ_law={"cls": "delay", "time": 1.0},
            occ_effects={"working": False},
        )
        values = {v.basename(): v.value() for v in mode.variables()}
        assert values == {
            "not_occ_time": 1.0,
            "occ_mu": 10.0,
            "occ_sigma": 2.0,
            "occ_low": 4.0,
            "occ_high": math.inf,
        }

    def test_ccf_order_two_builds_one_set_of_variables_per_order(self, pyc_session):
        PycSystem(name="NormCC")
        Equipment("E1")
        Equipment("E2")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1", "E2"],
            occ_law={"cls": "normal", "mu": [10.0, 20.0], "sigma": [2.0, 3.0]},
            not_occ_law={"cls": "exp", "rate": [0.1, 0.1]},
            occ_effects={"working": False},
        )
        names = {v.basename(): v.value() for v in mode.variables()}
        mus = {k: v for k, v in names.items() if k.startswith("occ_mu")}
        sigmas = {k: v for k, v in names.items() if k.startswith("occ_sigma")}
        assert sorted(mus.values()) == [10.0, 20.0]
        assert sorted(sigmas.values()) == [2.0, 3.0]

    def test_explicit_parameters_read_an_absent_upper_bound(self, pyc_session):
        """The vector a document carries beside the law: ``None`` in the
        place of the upper bound is no bound, not an inactive order."""
        PycSystem(name="NormExplicit")
        Equipment("E1")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1"],
            occ_law={"cls": "normal", "mu": [10.0], "sigma": [2.0]},
            occ_param=[(10.0, 2.0, 0.0, None)],
            not_occ_law={"cls": "delay", "time": 1.0},
            occ_effects={"working": False},
        )
        assert mode.variable("occ_high").value() == math.inf
        assert "m" in mode.automata_d

    def test_inactive_order_builds_no_automaton(self, pyc_session):
        PycSystem(name="NormInactive")
        Equipment("E1")
        Equipment("E2")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1", "E2"],
            occ_law={"cls": "normal", "mu": [10.0, None], "sigma": [2.0, None]},
            not_occ_law={"cls": "delay", "time": [1.0, None]},
            occ_effects={"working": False},
        )
        # The two order-1 combinations, and none for the pair.
        assert sorted(mode.automata_d) == ["m__cc_1", "m__cc_2"]

    LAWS = {
        "exp": {"cls": "exp", "rate": 0.5},
        "delay": {"cls": "delay", "time": 2.0},
        "inst": {"cls": "inst", "prob": 0.5},
        "uniform": {"cls": "uniform", "low": 1.0, "high": 2.0},
        "normal": {"cls": "normal", "mu": 3.0, "sigma": 1.0},
    }

    @pytest.mark.parametrize(
        "occ,ret",
        [
            ("normal", "exp"),
            ("normal", "delay"),
            ("normal", "inst"),
            ("normal", "uniform"),
            ("normal", "normal"),
            ("exp", "normal"),
            ("delay", "normal"),
            ("inst", "normal"),
            ("uniform", "normal"),
        ],
    )
    def test_matrix_cells_with_normal_construct(self, pyc_session, occ, ret):
        PycSystem(name=f"NormMatrix_{occ}_{ret}")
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
    system.isimu_set_transition(idx, date=date)
    return [t.name for t in system.isimu_step_forward()]


class TestInteractive:
    def test_normal_transition_reads_back_and_is_stochastic(self, pyc_session):
        system = PycSystem(name="NormIsimu")
        Equipment("E1")
        ObjMode2S(
            mode_name="m",
            targets=["E1"],
            occ_law={"cls": "normal", "mu": 10.0, "sigma": 2.0, "high": 16.0},
            not_occ_law={"cls": "delay", "time": 1.0},
            occ_effects={"working": False},
        )
        system.isimu_start()
        trs = [t for t in system.isimu_fireable_transitions() if t is not None]
        assert [t.name for t in trs] == ["occ"]
        law = trs[0].occ_law
        assert isinstance(law, NormalOccDistribution)
        assert (law.mu, law.sigma, law.low, law.high) == (10.0, 2.0, 0.0, 16.0)
        assert law.is_occ_time_deterministic is False
        assert _fire(system, "occ", date=9.5) == ["occ"]
        assert system.currentTime() == pytest.approx(9.5)
        assert system.comp["E1"].working.value() is False
        system.isimu_stop()


def _first_occ_cdf(law, schedule, nb_runs, seed):
    """P(first occurrence <= t) at each date of ``schedule``.

    The return direction never fires (rate 0), so ``working`` stays False
    after the first occurrence and its mean is the CDF of that date.
    """
    system = PycSystem(name="NormMC")
    Equipment("E1")
    mode = ObjMode2S(
        mode_name="m",
        targets=["E1"],
        occ_law=law,
        not_occ_law={"cls": "exp", "rate": 0.0},
        occ_effects={"working": False},
    )
    system.add_indicator_var(component="E1", var="working", stats=["mean"], name="up")
    system.simulate(PycMCSimulationParam(nb_runs=nb_runs, schedule=schedule, seed=seed))
    up = system.indicators["up_working"].values["values"].to_list()
    return mode, [1.0 - u for u in up]


class TestStatisticalLocks:
    NB_RUNS = 20000

    @staticmethod
    def _tolerance(p, n):
        # 4 sigma of a Bernoulli mean, floored for the support edges.
        return max(4.0 * math.sqrt(p * (1 - p) / n), 2e-3)

    @pytest.mark.parametrize(
        "law, schedule",
        [
            (
                {"cls": "normal", "mu": 10.0, "sigma": 3.0, "low": 8.0, "high": 13.0},
                [7.0, 8.5, 9.5, 10.5, 11.5, 12.5, 14.0],
            ),
            (
                {"cls": "normal", "mu": 2.0, "sigma": 3.0},
                [1e-6, 1.0, 2.0, 4.0, 7.0, 12.0],
            ),
        ],
        ids=["two-sided", "default-bounds"],
    )
    def test_cdf_matches_the_truncated_closed_form(self, pyc_session, law, schedule):
        _, cdf = _first_occ_cdf(law, schedule, self.NB_RUNS, seed=20261202)
        parameters = {key: value for key, value in law.items() if key != "cls"}
        for t, f in zip(schedule, cdf):
            expected = truncated_cdf(t, **parameters)
            assert f == pytest.approx(
                expected, abs=self._tolerance(expected, self.NB_RUNS)
            ), t

    def test_parameters_follow_their_variables(self, pyc_session):
        """A study overrides a law through its parameter variables: the
        draw must read the variables, not the values baked at build."""
        system = PycSystem(name="NormVarDriven")
        Equipment("E1")
        mode = ObjMode2S(
            mode_name="m",
            targets=["E1"],
            occ_law={"cls": "normal", "mu": 5.0, "sigma": 1.0},
            not_occ_law={"cls": "exp", "rate": 0.0},
            occ_effects={"working": False},
        )
        variables = {v.basename(): v for v in mode.variables()}
        variables["occ_mu"].setValue(50.0)
        variables["occ_sigma"].setValue(2.0)
        system.add_indicator_var(
            component="E1", var="working", stats=["mean"], name="up"
        )
        system.simulate(
            PycMCSimulationParam(nb_runs=4000, schedule=[20.0, 50.0, 80.0], seed=7)
        )
        up = system.indicators["up_working"].values["values"].to_list()
        cdf = [1.0 - u for u in up]
        assert cdf[0] == 0.0
        assert cdf[1] == pytest.approx(0.5, abs=0.04)
        assert cdf[2] == 1.0

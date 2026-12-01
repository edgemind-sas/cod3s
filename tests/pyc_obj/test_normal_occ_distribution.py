"""The normal occurrence law, truncated to an interval.

``{"cls": "normal", "mu", "sigma", "low", "high"}`` draws the delay of a
transition from a normal law conditioned on ``[low, high]``: the truncation
renormalises the density on the interval. ``low`` defaults to 0 and ``high``
to no upper bound. The statistical locks compare the simulated firing date
with the closed form of the truncated normal.
"""

import math
import statistics

import pytest

import cod3s
from cod3s.pycatshoo.automaton import (
    NormalOccDistribution,
    PycTransition,
    _truncated_normal_mass,
    _truncated_normal_quantile,
)
from cod3s.pycatshoo.system import PycMCSimulationParam, PycSystem

PHI = statistics.NormalDist()


def truncated_cdf(t, mu, sigma, low, high=math.inf):
    """Closed form: P(T <= t) for a normal (mu, sigma) conditioned on [low, high]."""
    if t <= low:
        return 0.0
    if t >= high:
        return 1.0

    def cdf(x):
        return 1.0 if math.isinf(x) else PHI.cdf((x - mu) / sigma)

    return (cdf(t) - cdf(low)) / (cdf(high) - cdf(low))


def truncated_mean(mu, sigma, low, high=math.inf):
    a, b = (low - mu) / sigma, (high - mu) / sigma
    pdf_b = 0.0 if math.isinf(b) else PHI.pdf(b)
    cdf_b = 1.0 if math.isinf(b) else PHI.cdf(b)
    return mu + sigma * (PHI.pdf(a) - pdf_b) / (cdf_b - PHI.cdf(a))


@pytest.fixture
def pyc_session():
    cod3s.terminate_session()
    yield
    cod3s.terminate_session()


class TestDeclaration:
    def test_short_form_resolves_to_the_normal_distribution(self):
        law = PycTransition.sanitize_occ_law({"cls": "normal", "mu": 10, "sigma": 2})
        assert isinstance(law, NormalOccDistribution)
        assert (law.mu, law.sigma, law.low, law.high) == (10, 2, 0, None)

    def test_drawn_date_is_not_deterministic(self):
        assert NormalOccDistribution.is_occ_time_deterministic is False

    def test_bounds_are_kept(self):
        law = NormalOccDistribution(mu=10, sigma=2, low=6, high=14)
        assert (law.low, law.high) == (6, 14)
        assert str(law) == "normal(10, 2; [6, 14])"

    def test_absent_upper_bound_reads_as_unbounded(self):
        assert str(NormalOccDistribution(mu=10, sigma=2)) == "normal(10, 2; [0, inf])"

    @pytest.mark.parametrize(
        "fields, message",
        [
            ({"mu": 10, "sigma": 0}, "sigma must be finite and > 0"),
            ({"mu": 10, "sigma": -1}, "sigma must be finite and > 0"),
            ({"mu": 10, "sigma": math.inf}, "sigma must be finite and > 0"),
            ({"mu": math.inf, "sigma": 1}, "mu must be finite"),
            ({"mu": math.nan, "sigma": 1}, "mu must be a number"),
            ({"mu": 10, "sigma": 2, "low": -1}, "low must be finite and >= 0"),
            ({"mu": 10, "sigma": 2, "low": 5, "high": 5}, "high must be > low"),
            ({"mu": 10, "sigma": 2, "low": 5, "high": 3}, "high must be > low"),
            ({"mu": -1000, "sigma": 1}, "puts no probability"),
        ],
    )
    def test_ill_posed_law_is_refused(self, fields, message):
        with pytest.raises(ValueError, match=message):
            NormalOccDistribution(**fields)

    def test_missing_mean_is_refused(self):
        with pytest.raises(ValueError):
            NormalOccDistribution(sigma=2)


class TestQuantile:
    def test_quantile_inverts_the_closed_form(self):
        mu, sigma, low, high = 10.0, 3.0, 6.0, 12.0
        for u in (0.0, 0.01, 0.25, 0.5, 0.9, 1.0):
            t = _truncated_normal_quantile(mu, sigma, low, high, u)
            assert low <= t <= high
            assert truncated_cdf(t, mu, sigma, low, high) == pytest.approx(u, abs=1e-12)

    def test_interval_in_the_upper_tail_keeps_its_precision(self):
        # 1 - cdf rounds to 0 from about 8.3 sigma: the reflected form does not.
        mu, sigma, low = 0.0, 1.0, 9.0
        assert _truncated_normal_mass(mu, sigma, low, math.inf) > 0.0
        median = _truncated_normal_quantile(mu, sigma, low, math.inf, 0.5)
        assert low < median < low + 0.2

    def test_interval_without_probability_is_refused_at_the_draw(self):
        with pytest.raises(ValueError, match="no probability"):
            _truncated_normal_quantile(0.0, 1.0, 50.0, 60.0, 0.5)


def _automaton(system, law):
    comp = system.add_component(name="C", cls="PycComponent")
    comp.add_automaton(
        name="wait",
        states=["waiting", "done"],
        init_state="waiting",
        transitions=[
            {"name": "go", "source": "waiting", "target": "done", "occ_law": law}
        ],
    )
    return comp


def _firing_cdf(law, schedule, nb_runs, seed):
    """P(firing date <= t) at each date of ``schedule``: ``done`` is absorbing."""
    system = PycSystem(name="NormalMC")
    _automaton(system, law)
    system.add_indicator_state(component="C", state="done", stats=["mean"], name="p")
    system.simulate(PycMCSimulationParam(nb_runs=nb_runs, schedule=schedule, seed=seed))
    return system.indicators["p_done"].values["values"].to_list()


class TestInteractive:
    def test_normal_transition_reads_back(self, pyc_session):
        system = PycSystem(name="NormalIsimu")
        _automaton(
            system,
            {"cls": "normal", "mu": 10.0, "sigma": 2.0, "low": 4.0, "high": 16.0},
        )
        system.isimu_start()
        trs = [t for t in system.isimu_fireable_transitions() if t is not None]
        assert [t.name for t in trs] == ["go"]
        law = trs[0].occ_law
        assert isinstance(law, NormalOccDistribution)
        assert (law.mu, law.sigma, law.low, law.high) == (10.0, 2.0, 4.0, 16.0)
        system.isimu_stop()

    def test_absent_upper_bound_reads_back_absent(self, pyc_session):
        system = PycSystem(name="NormalIsimuOpen")
        _automaton(system, {"cls": "normal", "mu": 10.0, "sigma": 2.0})
        system.isimu_start()
        trs = [t for t in system.isimu_fireable_transitions() if t is not None]
        law = trs[0].occ_law
        assert (law.low, law.high) == (0.0, None)
        system.isimu_stop()


class TestSimulation:
    NB_RUNS = 20000

    @staticmethod
    def _tolerance(p, n):
        # 4 sigma of a Bernoulli mean, floored for the support edges.
        return max(4.0 * math.sqrt(p * (1 - p) / n), 2e-3)

    def test_same_seed_same_result(self, pyc_session):
        law = {"cls": "normal", "mu": 10.0, "sigma": 3.0}
        schedule = [5.0, 10.0, 15.0]
        first = _firing_cdf(law, schedule, 500, seed=11)
        cod3s.terminate_session()
        assert _firing_cdf(law, schedule, 500, seed=11) == first

    @pytest.mark.parametrize(
        "mu, sigma, low, high",
        [
            # Bounded on both sides, off-centre: the renormalisation shows.
            (10.0, 3.0, 8.0, 13.0),
            # Default lower bound cutting a visible part of the left tail.
            (2.0, 3.0, 0.0, None),
        ],
    )
    def test_cdf_matches_the_truncated_closed_form(
        self, pyc_session, mu, sigma, low, high
    ):
        law = {"cls": "normal", "mu": mu, "sigma": sigma, "low": low}
        if high is not None:
            law["high"] = high
        top = mu + 4 * sigma if high is None else high
        schedule = [low + k * (top - low) / 10 for k in range(11)] + [top + sigma]
        cdf = _firing_cdf(law, schedule, self.NB_RUNS, seed=20261201)
        bound = math.inf if high is None else high
        for t, f in zip(schedule, cdf):
            expected = truncated_cdf(t, mu, sigma, low, bound)
            assert f == pytest.approx(
                expected, abs=self._tolerance(expected, self.NB_RUNS)
            ), t

    def test_truncation_renormalises_and_does_not_clip(self, pyc_session):
        """A clipped law would fire a mass of P(X < low) exactly at ``low``."""
        mu, sigma, low = 2.0, 3.0, 0.0
        cdf = _firing_cdf(
            {"cls": "normal", "mu": mu, "sigma": sigma, "low": low},
            [1e-6, truncated_mean(mu, sigma, low)],
            self.NB_RUNS,
            seed=5,
        )
        clipped_mass = PHI.cdf((low - mu) / sigma)
        assert clipped_mass > 0.2
        assert cdf[0] < 1e-3

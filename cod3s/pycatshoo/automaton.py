import math
import statistics
import pydantic
import typing
import Pycatshoo as pyc
from ..core import ObjCOD3S
from ..utils import remove_key_from_dict

# ANSI color codes
BLUE = "\033[94m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
WHITE_BOLD = "\033[1;37m"
RESET = "\033[0m"


class StateModel(ObjCOD3S):
    name: str = pydantic.Field(..., description="State name")
    _bkd: typing.Any = pydantic.PrivateAttr(None)


class PycState(StateModel):
    id: str = pydantic.Field(..., description="State id")
    comp_name: str = pydantic.Field(None, description="Parent component name")
    aut_name: str = pydantic.Field(None, description="Parent automaton name")
    is_active: bool = pydantic.Field(None, description="State is active ?")

    @classmethod
    def from_bkd(cls, bkd):
        state = cls(
            id=bkd.name(),
            name=bkd.basename(),
            comp_name=bkd.parent().name(),
            aut_name=bkd.automaton().basename(),
            is_active=bkd.isActive(),
        )
        state._bkd = bkd
        # aut.transitions = [PycTransition.from_bkd(trans)
        #                    for trans in trans_list_bkd]

        return state


class OccurrenceDistributionModel(ObjCOD3S):
    is_occ_time_deterministic: typing.ClassVar[bool] = True
    _bkd: typing.Any = pydantic.PrivateAttr(None)


class StateProbModel(ObjCOD3S):
    state: str = pydantic.Field(..., description="Target state name")
    prob: typing.Optional[float] = pydantic.Field(
        None,
        description=(
            "Branch probability. None (or missing) means the branch shares "
            "the residual 1 - sum(explicit_probs) with the other prob-less "
            "branches."
        ),
    )
    effects: typing.Dict[str, typing.Any] = pydantic.Field(
        default_factory=dict,
        description="Per-branch effects applied on target state entry.",
    )
    effects_format: typing.Literal["dict", "records"] = pydantic.Field(
        "dict",
        description=(
            "Effects format: 'dict' for {var: value} or 'records' for "
            "[{'var': var_obj, 'value': value}, ...]."
        ),
    )


class TransitionModel(ObjCOD3S):
    name: str = pydantic.Field(..., description="transition name")
    source: str = pydantic.Field(..., description="Source state name")
    target: pydantic.SerializeAsAny[str | typing.List[StateProbModel]] = pydantic.Field(
        ..., description="Target state name"
    )
    occ_law: pydantic.SerializeAsAny[OccurrenceDistributionModel] = pydantic.Field(
        None, description="Occurrence distribution"
    )
    end_time: typing.Optional[float] = pydantic.Field(
        None, description="Transition end time"
    )
    condition: typing.Any = pydantic.Field(None, description="Transition condition")
    _bkd: typing.Any = pydantic.PrivateAttr(None)

    @staticmethod
    def sanitize_occ_law(occ_law_specs):
        """Normalise a short-form occurrence law, LEAVING the caller's mapping alone.

        ``{"cls": "delay", ...}`` is the wire form; the model wants
        ``DelayOccDistribution``. The expansion is written into a copy, because
        the mapping belongs to the caller and this method is on the path of
        every transition built: rewriting it in place meant one declaration
        could raise one transition and no more, the second attempt failing on a
        ``cls`` the caller can still read in the source it wrote.

        Shallow is enough and is the right depth. Only the top-level ``cls``
        entry is rewritten here, and an occurrence law's other values must be
        shared rather than duplicated -- ``rate`` may hold the ``IVariable``
        the parameter lives in, which cannot be copied at all.
        """
        if occ_law_specs is None:
            return occ_law_specs

        if isinstance(occ_law_specs, OccurrenceDistributionModel):
            return occ_law_specs

        clsname = occ_law_specs.get("cls")
        if not clsname:
            raise AttributeError(
                "Missing attribute 'cls' in OccurrenceDistributionModel"
            )

        specs = dict(occ_law_specs)
        specs["cls"] = clsname.capitalize() + "OccDistribution"

        return OccurrenceDistributionModel.from_dict(specs)

    @pydantic.model_validator(mode="before")
    @classmethod
    def check_model(cls, values, **kwargs):
        target = values["target"]
        if isinstance(target, str):
            # This is a timed transition => Must check occ distribution
            if values.get("occ_law") is not None:
                values["occ_law"] = cls.sanitize_occ_law(values["occ_law"])
        else:
            # Inst transition (probabilistic branching).
            # Normalize the inputs to plain dicts so the rest of the
            # validator can use ``st.get(...)`` uniformly. Callers may
            # pass either raw dicts (typical from YAML / user code) or
            # already-built ``StateProbModel`` instances (typical when
            # round-tripping a model_dump via ObjCOD3S.from_dict).
            normalized = []
            for st in target:
                if isinstance(st, StateProbModel):
                    normalized.append(st.model_dump())
                else:
                    normalized.append(st)
            target = normalized
            values["target"] = target

            if len(target) == 0:
                raise ValueError(
                    "Inst transition must have at least one branch (got an empty target list)"
                )

            # Distinct target states: each branch must point to a unique state.
            state_names = [st.get("state") for st in target]
            if len(set(state_names)) != len(state_names):
                duplicates = [s for s in set(state_names) if state_names.count(s) > 1]
                raise ValueError(
                    f"Inst transition branches must have distinct target states; duplicates: {duplicates}"
                )

            # Treat `prob: None` as a missing prob (complement-share).
            for st in target:
                if st.get("prob") is None:
                    st.pop("prob", None)

            probs_tot_tmp = sum([st.get("prob", 0) for st in target])
            # Allow sum to exceed 1 only by float-rounding noise.
            if probs_tot_tmp > 1 + 1e-9:
                raise ValueError(
                    f"Inst transition explicit probs sum to {probs_tot_tmp} > 1"
                )

            states_no_prob = [st for st in target if "prob" not in st]
            nb_states_no_prob = len(states_no_prob)
            if nb_states_no_prob > 0:
                probs_comp = (1 - probs_tot_tmp) / nb_states_no_prob
                for st in target:
                    st.setdefault("prob", probs_comp)
            # else: all probs explicit — they must already sum to 1 (or close).
            #       We don't normalize anymore: that hid user mistakes.

        return values

    def __repr__(self):
        """Returns a colorful string representation of the transition."""

        # Basic transition info
        result = f"{BLUE}{self.__class__.__name__}{RESET} '{self.name}': "

        # Source state
        result += f"{GREEN}{self.source}{RESET} → "

        # Target state(s)
        if isinstance(self.target, str):
            result += f"{GREEN}{self.target}{RESET}"
            if self.occ_law:
                result += f" {YELLOW}[{self.occ_law}]{RESET}"

        else:
            probs = [f"{st.state}({st.prob:.2f})" for st in self.target]
            result += f"{GREEN}[{' | '.join(probs)}]{RESET}"

        # Optional end time
        if self.end_time is not None:
            result += f" {YELLOW}@ {self.end_time}{RESET}"

        return result

    def __str__(self):
        """Returns a multi-line string representation of the transition."""
        lines = [
            f"{BLUE}{self.__class__.__name__}{RESET} '{self.name}'",
            f"├─ From: {GREEN}{self.source}{RESET}",
        ]

        # Target state(s)
        if isinstance(self.target, str):
            lines.append(f"├─ To:   {GREEN}{self.target}{RESET}")
            if self.occ_law:
                lines.append(f"├─ Law:  {YELLOW}{self.occ_law}{RESET}")
        else:
            lines.append("├─ To:")
            for st in self.target:
                lines.append(
                    f"│  ├─ {GREEN}{st.state}{RESET} ({YELLOW}{st.prob:.2f}{RESET})"
                )

        # Optional end time
        if self.end_time is not None:
            lines.append(f"└─ End:  {YELLOW}{self.end_time}{RESET}")
        else:
            lines[-1] = lines[-1].replace("├", "└")

        return "\n".join(lines)


class AutomatonModel(ObjCOD3S):
    name: str = pydantic.Field(..., description="Automaton name")
    states: typing.List[StateModel] = pydantic.Field([], description="State list")
    init_state: str = pydantic.Field(None, description="Init state")
    transitions: typing.List[pydantic.SerializeAsAny[TransitionModel]] = pydantic.Field(
        [], description="Transition list"
    )
    _bkd: typing.Any = pydantic.PrivateAttr(None)

    @pydantic.field_validator("states", mode="before")
    @classmethod
    def check_states(cls, value, values, **kwargs):
        states_new = []
        for state in value:
            state_new = {"name": state} if isinstance(state, str) else state
            states_new.append(state_new)
        return states_new

    @pydantic.model_validator(mode="after")
    def check_consistency(self):
        states_name_list = [st.name for st in self.states]
        init_state = self.init_state

        if (init_state is not None) and (init_state not in states_name_list):
            raise ValueError(
                f"Init state '{init_state}' not in automaton states list {states_name_list}"
            )

        for trans in self.transitions:
            st_source = trans.source
            if st_source not in states_name_list:
                raise ValueError(
                    f"Transition '{trans.name}' source state '{st_source}' not in automaton states list {states_name_list}"
                )
            st_target = trans.target

            if isinstance(st_target, str):
                # transition is a timed transition
                if st_target not in states_name_list:
                    raise ValueError(
                        f"Transition '{trans.name}' target state '{st_target}' not in automaton states list {states_name_list}"
                    )
            else:
                # transition is an inst transition
                for st in st_target:
                    if st.state not in states_name_list:
                        raise ValueError(
                            f"Transition '{trans.name}' (INST) target state '{st.state}' not in automaton states list {states_name_list}"
                        )

        return self

    def get_state_by_name(self, state_name):
        for state in self.states:
            if state.name == state_name:
                return state

        raise ValueError(f"State {state_name} is not part of automaton {self.name}")

    def get_active_state(self):
        active_state_name = self._bkd.currentState().basename()
        state = self.get_state_by_name(active_state_name)

        return state

    def get_transition_by_name(self, name):
        for elt in self.transitions:
            if elt.name == name:
                return elt

        raise ValueError(f"Transition {name} is not part of automaton {self.name}")


class PycOccurrenceDistribution(OccurrenceDistributionModel):
    @classmethod
    def from_bkd(cls, pyc_occ_law):
        if pyc_occ_law.name() == "delay":
            dist = DelayOccDistribution(time=pyc_occ_law.parameter(0))
        elif pyc_occ_law.name() == "exp":
            dist = ExpOccDistribution(rate=pyc_occ_law.parameter(0))
        elif pyc_occ_law.name() == UNIFORM_LAW_NAME:
            dist = UniformOccDistribution(
                low=pyc_occ_law.parameter(0), high=pyc_occ_law.parameter(1)
            )
        elif pyc_occ_law.name() == NORMAL_LAW_NAME:
            high = pyc_occ_law.parameter(3)
            dist = NormalOccDistribution(
                mu=pyc_occ_law.parameter(0),
                sigma=pyc_occ_law.parameter(1),
                low=pyc_occ_law.parameter(2),
                high=None if math.isinf(high) else high,
            )
        elif pyc_occ_law.name() == "inst":
            if pyc_occ_law.nbParam() >= 1:
                probs = [pyc_occ_law.parameter(i) for i in range(pyc_occ_law.nbParam())]
            else:
                probs = [1]

            dist = InstOccDistribution(probs=probs)

        elif pyc_occ_law.name() == "":
            # WARNING: THIS IS NOT TESTED, SEEMS TO BE NEEDED WHEN USING PDMP WITH INTERACTIVE SIMULATIONS...
            dist = DelayOccDistribution(time=pyc_occ_law.parameter(0))

        else:

            raise ValueError(
                f"Pycatshoo distribution {pyc_occ_law.name()} is not supported by COD3S"
            )
        dist._bkd = pyc_occ_law
        return dist


class DelayOccDistribution(PycOccurrenceDistribution):
    # is_occ_time_deterministic = True (inherited from the base)

    time: typing.Any = pydantic.Field(
        0, description="Delay duration (could be a variable)"
    )

    def to_bkd(self, comp_bkd):
        return pyc.IDistLaw.newLaw(comp_bkd, pyc.TLawType.defer, self.time)

    def __str__(self):
        return f"delay({self.time})"


class ExpOccDistribution(PycOccurrenceDistribution):
    is_occ_time_deterministic: typing.ClassVar[bool] = False

    rate: typing.Any = pydantic.Field(
        0, description="Occurrence rate (could be a variable)"
    )

    def to_bkd(self, comp_bkd):
        return pyc.IDistLaw.newLaw(comp_bkd, pyc.TLawType.expo, self.rate)

    def __str__(self):
        return f"exp({self.rate})"


#: Name reported by the uniform law object, read back by ``from_bkd``.
UNIFORM_LAW_NAME = "uniform"


class _UniformDistLaw(pyc.IDistLaw):
    """User-defined PyCATSHOO law: delay drawn uniformly in [low, high].

    PyCATSHOO ships no uniform law type; its public documentation (Getting
    started, ``setDistLaw``) lets the user derive ``IDistLaw`` instead. The
    surface used here was measured on the distributed 1.4.1.0 build:

    * every parameter slot must be bound with ``setParameter`` before the
      simulation starts, otherwise ``simulate()`` fails on an unbound
      reference;
    * a slot accepts a float or a ``t_double`` variable, so a study can
      drive the bounds like any other law parameter;
    * ``delay()`` is called once each time the transition is armed, and is
      expected to return the delay from that instant.

    The draw uses the system RNG, so a seeded run stays reproducible.
    """

    def __init__(self, comp_bkd, low, high):
        pyc.IDistLaw.__init__(self, comp_bkd)
        self._comp = comp_bkd
        self.setParameter(low, 0)
        self.setParameter(high, 1)

    def name(self):
        return UNIFORM_LAW_NAME

    def delay(self, *args):
        return self._comp.system().RNG().uniform(self.parameter(0), self.parameter(1))

    def distribution(self, t):
        low, high = self.parameter(0), self.parameter(1)
        if t < low:
            return 0.0
        if t >= high:
            return 1.0
        return (t - low) / (high - low)

    def density(self, t):
        low, high = self.parameter(0), self.parameter(1)
        if high <= low or not (low <= t <= high):
            return 0.0
        return 1.0 / (high - low)


class UniformOccDistribution(PycOccurrenceDistribution):
    """Delay drawn uniformly in ``[low, high]`` each time the transition arms."""

    is_occ_time_deterministic: typing.ClassVar[bool] = False

    low: typing.Any = pydantic.Field(
        0, description="Lower bound of the delay (could be a variable)"
    )
    high: typing.Any = pydantic.Field(
        0, description="Upper bound of the delay (could be a variable)"
    )

    @pydantic.model_validator(mode="after")
    def _check_bounds(self):
        # Variables are only checked once bound to numbers by the engine.
        if isinstance(self.low, (int, float)) and isinstance(self.high, (int, float)):
            if self.low < 0:
                raise ValueError(f"uniform law low must be >= 0, got {self.low}")
            if self.high < self.low:
                raise ValueError(
                    f"uniform law high must be >= low, got low={self.low}, "
                    f"high={self.high}"
                )
        return self

    def to_bkd(self, comp_bkd):
        law = _UniformDistLaw(comp_bkd, self.low, self.high)
        # The engine holds a bare pointer to the law: the Python object must
        # outlive the transition, so the component keeps it.
        keep = getattr(comp_bkd, "_cod3s_user_laws", None)
        if keep is None:
            keep = []
            comp_bkd._cod3s_user_laws = keep
        keep.append(law)
        return law

    def __str__(self):
        return f"uniform({self.low}, {self.high})"


#: Name reported by the normal law object, read back by ``from_bkd``.
NORMAL_LAW_NAME = "normal"

_STD_NORMAL = statistics.NormalDist()


def _std_normal_cdf(x):
    """Standard normal distribution function, exact in the lower tail
    (``erfc`` keeps the digits ``1 + erf`` rounds away below about -8)."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def _truncated_normal_mass(mu, sigma, low, high):
    """Probability a normal ``(mu, sigma)`` puts on ``[low, high]``.

    Computed on the side of the mean where the interval sits, so an interval
    far in the upper tail is not lost to the rounding of ``1 - cdf``.
    """
    a = (low - mu) / sigma
    b = (high - mu) / sigma
    if a > 0:
        return _std_normal_cdf(-a) - _std_normal_cdf(-b)
    return _std_normal_cdf(b) - _std_normal_cdf(a)


def _truncated_normal_quantile(mu, sigma, low, high, u):
    """Quantile ``u`` in ``[0, 1]`` of a normal ``(mu, sigma)`` conditioned on
    ``[low, high]``: the truncation renormalises the density on the interval,
    it does not pile the outside mass on the bounds."""
    a = (low - mu) / sigma
    b = (high - mu) / sigma
    if a > 0:
        # Reflected about the mean: the interval is in the upper tail.
        p_low, p_high = _std_normal_cdf(-b), _std_normal_cdf(-a)
        p = p_high - u * (p_high - p_low)
        sign = -1.0
    else:
        p_low, p_high = _std_normal_cdf(a), _std_normal_cdf(b)
        p = p_low + u * (p_high - p_low)
        sign = 1.0
    if p_high <= p_low:
        raise ValueError(
            f"normal law (mu={mu}, sigma={sigma}) puts no probability on "
            f"[{low}, {high}]: nothing to draw"
        )
    if p <= 0.0:
        z = -math.inf
    elif p >= 1.0:
        z = math.inf
    else:
        z = _STD_NORMAL.inv_cdf(p)
    return min(max(mu + sign * sigma * z, low), high)


class _NormalDistLaw(pyc.IDistLaw):
    """User-defined PyCATSHOO law: delay drawn from a normal ``(mu, sigma)``
    truncated to ``[low, high]``.

    PyCATSHOO ships no normal law type; its public documentation (Getting
    started, ``setDistLaw``) lets the user derive ``IDistLaw`` instead, as
    the uniform law above does. The truncation renormalises the density on
    the interval. An absent upper bound is carried as ``+inf``.

    The draw inverts the distribution function on one uniform draw of the
    system RNG, so a seeded run stays reproducible.
    """

    def __init__(self, comp_bkd, mu, sigma, low, high):
        pyc.IDistLaw.__init__(self, comp_bkd)
        self._comp = comp_bkd
        self.setParameter(mu, 0)
        self.setParameter(sigma, 1)
        self.setParameter(low, 2)
        self.setParameter(high, 3)

    def _parameters(self):
        return tuple(self.parameter(i) for i in range(4))

    def name(self):
        return NORMAL_LAW_NAME

    def delay(self, *args):
        u = self._comp.system().RNG().uniform(0.0, 1.0)
        return _truncated_normal_quantile(*self._parameters(), u)

    def distribution(self, t):
        mu, sigma, low, high = self._parameters()
        if t < low:
            return 0.0
        if t >= high:
            return 1.0
        mass = _truncated_normal_mass(mu, sigma, low, high)
        if mass <= 0.0:
            return 0.0
        return min(1.0, _truncated_normal_mass(mu, sigma, low, t) / mass)

    def density(self, t):
        mu, sigma, low, high = self._parameters()
        if not (low <= t <= high):
            return 0.0
        mass = _truncated_normal_mass(mu, sigma, low, high)
        if mass <= 0.0:
            return 0.0
        return _STD_NORMAL.pdf((t - mu) / sigma) / (sigma * mass)


class NormalOccDistribution(PycOccurrenceDistribution):
    """Delay drawn from a normal law truncated to ``[low, high]`` each time
    the transition arms.

    The truncation renormalises: the delay follows the normal ``(mu,
    sigma)`` conditioned on falling in the interval. ``low`` defaults to 0 (a
    delay is never negative) and ``high`` to no upper bound.
    """

    is_occ_time_deterministic: typing.ClassVar[bool] = False

    mu: typing.Any = pydantic.Field(
        ..., description="Mean of the untruncated normal (could be a variable)"
    )
    sigma: typing.Any = pydantic.Field(
        ...,
        description=(
            "Standard deviation of the untruncated normal (could be a variable)"
        ),
    )
    low: typing.Any = pydantic.Field(
        0, description="Lower bound of the delay (could be a variable)"
    )
    high: typing.Any = pydantic.Field(
        None,
        description="Upper bound of the delay (could be a variable); None = unbounded",
    )

    @pydantic.model_validator(mode="after")
    def _check_parameters(self):
        # Variables are only checked once bound to numbers by the engine.
        def number(value):
            return isinstance(value, (int, float)) and not isinstance(value, bool)

        for field in ("mu", "sigma", "low", "high"):
            value = getattr(self, field)
            if number(value) and math.isnan(value):
                raise ValueError(f"normal law {field} must be a number, got nan")
        if number(self.mu) and math.isinf(self.mu):
            raise ValueError(f"normal law mu must be finite, got {self.mu}")
        if number(self.sigma) and not (0 < self.sigma < math.inf):
            raise ValueError(
                f"normal law sigma must be finite and > 0, got {self.sigma}"
            )
        if number(self.low) and not (0 <= self.low < math.inf):
            raise ValueError(f"normal law low must be finite and >= 0, got {self.low}")
        if number(self.low) and number(self.high) and self.high <= self.low:
            raise ValueError(
                f"normal law high must be > low, got low={self.low}, "
                f"high={self.high}"
            )
        if all(number(v) for v in (self.mu, self.sigma, self.low)) and (
            self.high is None or number(self.high)
        ):
            high = math.inf if self.high is None else self.high
            if _truncated_normal_mass(self.mu, self.sigma, self.low, high) <= 0.0:
                raise ValueError(
                    f"normal law (mu={self.mu}, sigma={self.sigma}) puts no "
                    f"probability on [{self.low}, {high}]"
                )
        return self

    def to_bkd(self, comp_bkd):
        high = math.inf if self.high is None else self.high
        law = _NormalDistLaw(comp_bkd, self.mu, self.sigma, self.low, high)
        # The engine holds a bare pointer to the law: the Python object must
        # outlive the transition, so the component keeps it.
        keep = getattr(comp_bkd, "_cod3s_user_laws", None)
        if keep is None:
            keep = []
            comp_bkd._cod3s_user_laws = keep
        keep.append(law)
        return law

    def __str__(self):
        high = "inf" if self.high is None else self.high
        return f"normal({self.mu}, {self.sigma}; [{self.low}, {high}])"


class InstOccDistribution(PycOccurrenceDistribution):
    # is_occ_time_deterministic = True (inherited from the base)

    probs: typing.List[typing.Any] = pydantic.Field(
        [], description="Occurrence probabilité (could be a variable)"
    )

    def to_bkd(self, comp_bkd):
        law = pyc.IDistLaw.newLaw(comp_bkd, pyc.TLawType.inst, 1)
        if len(self.probs) >= 2:
            for i, pi in enumerate(self.probs[:-1]):
                law.setParameter(pi, i)
        return law

    @classmethod
    def from_bkd_with_target_count(cls, law_bkd, n_targets):
        """Reconstruct an ``InstOccDistribution`` from a PyCATSHOO law,
        normalising the probability vector so that ``len(probs) == n_targets``.

        PyCATSHOO stores ``N-1`` probabilities for an ``N``-branch inst law
        (the last branch carries the complement, ``1 - sum(probs)``). Reading
        ``law.parameter(i)`` therefore yields ``N-1`` values; this method
        appends the complement so the COD3S model carries the full
        ``N``-vector matching the number of target states.

        Returns a fresh instance with ``_bkd`` bound to ``law_bkd``.
        """
        if law_bkd.name() != "inst":
            raise ValueError(
                f"InstOccDistribution.from_bkd_with_target_count expects an "
                f"inst law, got {law_bkd.name()!r}"
            )
        if n_targets < 1:
            raise ValueError(f"n_targets must be >= 1, got {n_targets}")
        explicit = [law_bkd.parameter(i) for i in range(law_bkd.nbParam())]
        if len(explicit) == n_targets - 1:
            probs = [*explicit, max(0.0, 1.0 - sum(explicit))]
        elif len(explicit) == n_targets:
            # PyCATSHOO is expected to expose only N-1 parameters; this
            # branch covers a hypothetical future build that exposes the
            # full N-vector. Validate the invariant so we do not silently
            # accept a non-normalised vector.
            total = sum(explicit)
            if abs(total - 1.0) > 1e-9:
                raise ValueError(
                    f"Inst law exposes {n_targets} parameters but they sum "
                    f"to {total} (expected 1.0). Probably a malformed law."
                )
            probs = explicit
        else:
            raise ValueError(
                f"Inst law has {len(explicit)} parameters but transition "
                f"targets {n_targets} states. Expected N-1 or N "
                f"parameters."
            )
        dist = cls(probs=probs)
        dist._bkd = law_bkd
        return dist

    def __str__(self):
        return f"inst({self.probs})"


class PycTransition(TransitionModel):
    comp_name: str = pydantic.Field(None, description="transition component name")
    comp_classname: str = pydantic.Field(
        None, description="transition component class name"
    )

    is_interruptible: bool = pydantic.Field(
        True,
        description="Indicates if the time to fire the transition is stopped when conditions are not met",
    )

    @classmethod
    def from_bkd(cls, trans_bkd):
        trans_name = trans_bkd.basename()
        comp_name = trans_bkd.parent().name()
        comp_classname = trans_bkd.parent().className()
        is_interruptible = trans_bkd.interruptible()
        occ_law = PycOccurrenceDistribution.from_bkd(trans_bkd.distLaw())
        end_time = trans_bkd.endTime()

        state_source_bkd = trans_bkd.startState()
        source = state_source_bkd.basename()

        if isinstance(occ_law, InstOccDistribution):
            target_states = []
            i = 0
            while tgt := trans_bkd.target(i):
                target_states.append(tgt.basename())
                i += 1
            # Re-build the inst law with the full N-vector of probabilities
            # (PyCATSHOO stores N-1; the complement lives in the helper).
            # We rebuild rather than mutate so the invariant
            # ``len(probs) == n_targets`` lives in one place — see
            # ``InstOccDistribution.from_bkd_with_target_count``.
            occ_law = InstOccDistribution.from_bkd_with_target_count(
                trans_bkd.distLaw(), len(target_states)
            )
            target = [
                {"state": name, "prob": occ_law.probs[idx]}
                for idx, name in enumerate(target_states)
            ]
        else:
            state_target_bkd = trans_bkd.target(0)
            target = state_target_bkd.basename()

        trans_obj = cls(
            name=trans_name,
            comp_name=comp_name,
            comp_classname=comp_classname,
            source=source,
            target=target,
            occ_law=occ_law,
            end_time=end_time,
            is_interruptible=is_interruptible,
        )

        trans_obj._bkd = trans_bkd

        return trans_obj

    def update_bkd(self, automaton):
        state_source = automaton.get_state_by_name(self.source)
        self._bkd = state_source._bkd.addTransition(self.name)
        self._bkd.setInterruptible(self.is_interruptible)
        if self.condition is not None:
            self._bkd.setCondition(self.condition)

        if isinstance(self.target, str):
            # The transition is a timed transition
            state_target = automaton.get_state_by_name(self.target)
            self._bkd.addTarget(state_target._bkd)
            if self.occ_law is not None:
                self._bkd.setDistLaw(self.occ_law.to_bkd(self._bkd.parent()))
        else:
            # INST transition: probabilities are stored as N-1 parameters
            # (Pycatshoo computes the last as the complement). They are only
            # observable via `law.parameter(idx)` *after* the system has been
            # initialised (e.g. via `isimu_start`).
            probs = []
            for st in self.target:
                state_target = automaton.get_state_by_name(st.state)
                self._bkd.addTarget(state_target._bkd)
                probs.append(st.prob)

            occ_law = InstOccDistribution(probs=probs)
            self._bkd.setDistLaw(occ_law.to_bkd(self._bkd.parent()))

    def __eq__(self, other):
        return (self.comp_name == other.comp_name) and (self.name == other.name)

    def __repr__(self):
        """Returns a colorful string representation of the transition."""
        # Basic transition info with component name
        result = f"{BLUE}{self.__class__.__name__}{RESET} {WHITE_BOLD}{self.comp_name}.{self.name}{RESET}: "

        # Add condition if it exists
        if self.condition is not None:
            result += f"{YELLOW}[{self.condition}]{RESET} "

        # Source state
        result += f"{GREEN}{self.source}{RESET} → "

        # Target state(s)
        if isinstance(self.target, str):
            result += f"{GREEN}{self.target}{RESET}"
            if self.occ_law:
                result += f" {YELLOW}[{self.occ_law}]{RESET}"
            if self.is_interruptible:
                result += f" {YELLOW}[I]{RESET}"
        else:
            probs = [f"{st.state}({st.prob:.2f})" for st in self.target]
            result += f"{GREEN}[{' | '.join(probs)}]{RESET}"

        # Optional end time
        if self.end_time is not None:
            result += f" {YELLOW}@ {self.end_time}{RESET}"

        return result

    def __str__(self):
        """Returns a multi-line string representation of the transition."""
        lines = [
            f"{BLUE}{self.__class__.__name__}{RESET} {WHITE_BOLD}{self.comp_name}.{self.name}{RESET}",
        ]

        # Add condition if it exists
        if self.condition is not None:
            lines.append(f"├─ Condition: {YELLOW}{self.condition}{RESET}")

        lines.append(f"├─ From: {GREEN}{self.source}{RESET}")

        # Target state(s)
        if isinstance(self.target, str):
            lines.append(f"├─ To:   {GREEN}{self.target}{RESET}")
            if self.occ_law:
                lines.append(f"├─ Law:  {YELLOW}{self.occ_law}{RESET}")
            lines.append(f"├─ Interruptible: {YELLOW}{self.is_interruptible}{RESET}")
        else:
            lines.append("├─ To:")
            for st in self.target:
                lines.append(
                    f"│  ├─ {GREEN}{st.state}{RESET} ({YELLOW}{st.prob:.2f}{RESET})"
                )

        # Optional end time
        if self.end_time is not None:
            lines.append(f"└─ End:  {YELLOW}{self.end_time}{RESET}")
        else:
            lines[-1] = lines[-1].replace("├", "└")

        return "\n".join(lines)


class PycAutomaton(AutomatonModel):
    id: str = pydantic.Field(None, description="State id")
    comp_name: str = pydantic.Field(None, description="Parent component name")

    @pydantic.field_validator("transitions", mode="before")
    @classmethod
    def check_transitions(cls, value, values, **kwargs):
        value = [PycTransition(**v) for v in value]
        return value

    def set_init_state(self, state):

        if isinstance(state, str):
            st = self.get_state_by_name(state)._bkd
        else:
            st = state._bkd

        self._bkd.setInitState(st)

    def update_bkd(self, comp):
        self._bkd = comp.addAutomaton(self.name)
        for state_id, state in enumerate(self.states):
            state._bkd = self._bkd.addState(state.name, state_id)

        if self.init_state is None:
            self._bkd.setInitState(self.states[0]._bkd)
        else:
            self._bkd.setInitState(self.get_state_by_name(self.init_state)._bkd)

        [trans.update_bkd(automaton=self) for trans in self.transitions]

    @classmethod
    def from_bkd(cls, bkd):
        aut = cls(
            id=bkd.name(),
            name=bkd.basename(),
            comp_name=bkd.parent().name(),
            states=[PycState.from_bkd(state) for state in bkd.states()],
            init_state=bkd.initState().basename(),
        )
        aut._bkd = bkd
        # aut.states = [PycState.from_bkd(state)
        #               for state in bkd.states()]

        # ipdb.set_trace()
        # aut.transitions = [PycTransition.from_bkd(trans)
        #                    for trans in trans_list_bkd]

        return aut

    def describe(self):
        """Returns a dictionary from a automaton."""

        dict = self.model_dump()
        # Remove occurrences of a "kbd"" key from a dictionary.
        cleaned_data_dict = remove_key_from_dict(dict, "bkd", recursive=True)
        return cleaned_data_dict

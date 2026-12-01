"""Occurrence-law specifications for the generic two-state mode engine.

``ObjMode2S`` (the generic ``occ`` / ``not_occ`` engine behind the
``ObjFM*`` / ``ObjEvent`` façades) declares the law of each direction
through one of the typed specs below, discriminated on ``cls``:

* :class:`ModeLawExp` — exponential (``rate``);
* :class:`ModeLawDelay` — deterministic delay (``time``);
* :class:`ModeLawInst` — instantaneous Bernoulli draw per rising edge of
  the composite guard (``prob``), with the anti-Zeno parked micro-state
  machinery built by the engine;
* :class:`ModeLawUniform` — delay drawn uniformly in ``[low, high]``, two
  parameters per CC order;
* :class:`ModeLawNormal` — delay drawn from a normal law truncated to
  ``[low, high]`` by renormalisation, four parameters per CC order.

Each parameter accepts a scalar or a per-CC-order vector. The specs stay
deliberately dumb about common-cause combinatorics: vector-length
validation against ``order_max`` lives in the engine (the spec does not
know the number of targets). Native engine rule (strict, no silent
padding): a scalar is only meaningful for a single-target mode; a
multi-target mode must provide the full per-order vector, using explicit
zeros for inactive orders.

This module is pure pydantic (no cod3s imports) so any layer — including
``deg_mode`` in a future convergence — can import it without cycles. The
``DegLaw*`` specs of :mod:`cod3s.pycatshoo.deg_mode` are kept
field-compatible (same ``cls`` tags, same parameter names); the schema
subset is pinned by ``tests/pyc_obj/test_mode_law.py``.
"""

import math
import typing

import pydantic


def ensure_non_negative(value, what):
    """Shared scalar-or-vector non-negativity validator.

    Raises ``ValueError`` with a law-specific message when any entry is
    negative. ``None`` entries are the EXPLICIT inactive-order marker
    (1.14.4): the combination automata of that CC order are not built —
    the only way to express an undeclared order under a ``delay`` law,
    whose value 0 is a valid IMMEDIATE transition, never an implicit
    "inactive" like the exp rate 0. Returns the value unchanged.
    """
    values = value if isinstance(value, list) else [value]
    for v in values:
        if v is None:
            continue
        if v < 0:
            raise ValueError(
                f"{what} must be >= 0, got {v} (sign mistake in the " f"configuration?)"
            )
    return value


def std_normal_cdf(x):
    """Standard normal distribution function, exact in the lower tail
    (``erfc`` keeps the digits ``1 + erf`` rounds away below about -8)."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def truncated_normal_mass(mu, sigma, low, high):
    """Probability a normal ``(mu, sigma)`` puts on ``[low, high]``.

    Computed on the side of the mean where the interval sits, so an interval
    far in the upper tail is not lost to the rounding of ``1 - cdf``.
    """
    a = (low - mu) / sigma
    b = (high - mu) / sigma
    if a > 0:
        return std_normal_cdf(-a) - std_normal_cdf(-b)
    return std_normal_cdf(b) - std_normal_cdf(a)


class _ModeLawBase(pydantic.BaseModel):
    """Common surface of the law specs.

    ``param_field`` drives the engine-native parameter variable naming
    (``occ_<param_field>`` / ``not_occ_<param_field>``, plus the usual
    ``__{order}_o_{order_max}`` CC suffix).
    """

    model_config = pydantic.ConfigDict(extra="forbid")

    #: Name of the (first) law parameter field ("rate" / "time" / "prob").
    param_field: typing.ClassVar[str]

    #: Every law parameter field, in engine order. One entry for every law
    #: but the uniform, which carries ``("low", "high")``, and the normal,
    #: which carries ``("mu", "sigma", "low", "high")``.
    param_fields: typing.ClassVar[typing.Tuple[str, ...]]

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if "param_fields" not in cls.__dict__ and "param_field" in cls.__dict__:
            cls.param_fields = (cls.param_field,)

    def values(self):
        """Return the parameter as a list (scalar -> 1-list).

        A multi-parameter law returns one tuple per CC order, in
        ``param_fields`` order.
        """
        raw = getattr(self, self.param_field)
        return list(raw) if isinstance(raw, list) else [raw]

    def is_active_value(self, value):
        """Whether a per-order parameter value makes the law active.

        Active = worth building the combination automaton when
        ``drop_inactive_automata`` is on. ``None`` = the EXPLICIT
        inactive-order marker (1.14.4), inactive for every law.
        Otherwise default: always active (``delay`` — time 0 is a valid
        delay; ``inst`` — prob 0 is a valid never-drawing mode).
        ``exp`` overrides: rate 0 = inactive.
        """
        return value is not None

    def absent_param_value(self, index):
        """The engine value of parameter ``index`` when an ACTIVE order
        leaves it ``None``, or ``None`` when the law has no such parameter.

        A law with an optional parameter (the normal's bounds) overrides
        this. For every other law a ``None`` anywhere in an order keeps its
        one meaning, the inactive-order marker.
        """
        return None

    def to_bkd_law(self, param):
        """Return the backend law dict, parametrized by ``param``
        (a float or a PyCATSHOO parameter variable, or a tuple of them in
        ``param_fields`` order for a multi-parameter law)."""
        params = param if isinstance(param, tuple) else (param,)
        if len(params) != len(self.param_fields):
            raise ValueError(
                f"{self.cls} law expects {len(self.param_fields)} parameter(s) "
                f"{self.param_fields}, got {len(params)}."
            )
        return {"cls": self.cls, **dict(zip(self.param_fields, params))}


class ModeLawExp(_ModeLawBase):
    """Exponential occurrence law (rate per unit of time)."""

    param_field: typing.ClassVar[str] = "rate"

    cls: typing.Literal["exp"] = "exp"
    rate: float | list[float | None] = pydantic.Field(
        ...,
        description=(
            "Rate. A list is the per-CC-order vector (strict length == "
            "number of targets; explicit 0 for inactive orders)."
        ),
    )

    @pydantic.field_validator("rate")
    @classmethod
    def _rate_non_negative(cls, v):
        return ensure_non_negative(v, "exp law rate")

    def is_active_value(self, value):
        return value is not None and value > 0


class ModeLawDelay(_ModeLawBase):
    """Deterministic delay occurrence law (time 0 is a valid delay)."""

    param_field: typing.ClassVar[str] = "time"

    cls: typing.Literal["delay"] = "delay"
    time: float | list[float | None] = pydantic.Field(
        ...,
        description=(
            "Deterministic delay. A list is the per-CC-order vector "
            "(strict length == number of targets)."
        ),
    )

    @pydantic.field_validator("time")
    @classmethod
    def _time_non_negative(cls, v):
        return ensure_non_negative(v, "delay law time")


class ModeLawInst(_ModeLawBase):
    """Instantaneous Bernoulli draw, one per rising edge of the guard.

    The engine builds the anti-Zeno machinery (armed / parked
    micro-state split, ``inst p=1`` re-arm) — see the ObjMode2S
    docstring. ``prob`` 0 is a valid never-drawing mode; ``prob`` 1 on
    BOTH directions with trivially-true conditions is rejected by the
    engine (certain livelock).
    """

    param_field: typing.ClassVar[str] = "prob"

    cls: typing.Literal["inst"] = "inst"
    prob: float | list[float | None] = pydantic.Field(
        ...,
        description=(
            "Draw probability in [0, 1]. A list is the per-CC-order "
            "vector (strict length == number of targets)."
        ),
    )

    @pydantic.field_validator("prob")
    @classmethod
    def _prob_in_unit_interval(cls, v):
        probs = v if isinstance(v, list) else [v]
        for p in probs:
            if p is None:
                continue
            if not (0 <= p <= 1):
                raise ValueError(f"inst law prob must be within [0, 1], got {p}")
        return v

    def to_bkd_law(self, param):
        raise NotImplementedError(
            "ModeLawInst has no direct backend law dict: the engine "
            "builds the inst draw transition (branching + parked "
            "micro-state) itself."
        )


class ModeLawUniform(_ModeLawBase):
    """Delay drawn uniformly in ``[low, high]`` each time the direction arms.

    Two parameters per CC order, so :meth:`values` yields ``(low, high)``
    tuples and the engine builds two parameter variables per order
    (``<direction>_low`` / ``<direction>_high``). ``low == high`` is a
    degenerate but valid fixed delay. Always active, like ``delay``;
    ``None`` on both bounds marks an inactive order.
    """

    param_field: typing.ClassVar[str] = "low"
    param_fields: typing.ClassVar[typing.Tuple[str, ...]] = ("low", "high")

    cls: typing.Literal["uniform"] = "uniform"
    low: float | list[float | None] = pydantic.Field(
        ...,
        description=(
            "Lower bound of the delay. A list is the per-CC-order vector "
            "(strict length == number of targets)."
        ),
    )
    high: float | list[float | None] = pydantic.Field(
        ...,
        description="Upper bound of the delay, same shape as ``low``.",
    )

    @pydantic.field_validator("low", "high")
    @classmethod
    def _bounds_non_negative(cls, v, info):
        return ensure_non_negative(v, f"uniform law {info.field_name}")

    @pydantic.model_validator(mode="after")
    def _bounds_ordered(self):
        lows = self.low if isinstance(self.low, list) else [self.low]
        highs = self.high if isinstance(self.high, list) else [self.high]
        same_shape = isinstance(self.low, list) == isinstance(self.high, list)
        if not same_shape or len(lows) != len(highs):
            raise ValueError(
                "uniform law low and high must have the same shape "
                f"(got low={self.low!r}, high={self.high!r})."
            )
        for k, (lo, hi) in enumerate(zip(lows, highs), start=1):
            if (lo is None) != (hi is None):
                raise ValueError(
                    f"uniform law order {k}: low and high must both be set "
                    f"or both be None (got low={lo!r}, high={hi!r})."
                )
            if lo is not None and hi < lo:
                raise ValueError(
                    f"uniform law order {k}: high must be >= low "
                    f"(got low={lo}, high={hi})."
                )
        return self

    def values(self):
        lows = self.low if isinstance(self.low, list) else [self.low]
        highs = self.high if isinstance(self.high, list) else [self.high]
        return list(zip(lows, highs))

    def is_active_value(self, value):
        if isinstance(value, tuple):
            value = value[0]
        return value is not None


class ModeLawNormal(_ModeLawBase):
    """Delay drawn from a normal law truncated to ``[low, high]`` each time
    the direction arms.

    The truncation renormalises: the delay follows the normal ``(mu,
    sigma)`` conditioned on the interval, and no probability sits on a
    bound. Four parameters per CC order, so :meth:`values` yields ``(mu,
    sigma, low, high)`` tuples and the engine builds four parameter
    variables per order (``<direction>_mu``, ``<direction>_sigma``,
    ``<direction>_low``, ``<direction>_high``).

    ``low`` and ``high`` are optional. Left out, or ``None`` on an active
    order of their vector, ``low`` is 0 (a delay is never negative) and
    ``high`` is no upper bound. :meth:`values` keeps that absent bound
    ``None``, so a declaration read back from a mode stays a document (no
    ``Infinity``); the engine's parameter variable holds ``+inf``
    (:meth:`absent_param_value`).
    Always active, like ``delay``; ``None`` on ``mu`` and ``sigma`` marks an
    inactive order.
    """

    param_field: typing.ClassVar[str] = "mu"
    param_fields: typing.ClassVar[typing.Tuple[str, ...]] = (
        "mu",
        "sigma",
        "low",
        "high",
    )

    cls: typing.Literal["normal"] = "normal"
    mu: float | list[float | None] = pydantic.Field(
        ...,
        description=(
            "Mean of the untruncated normal. A list is the per-CC-order "
            "vector (strict length == number of targets)."
        ),
    )
    sigma: float | list[float | None] = pydantic.Field(
        ...,
        description=(
            "Standard deviation of the untruncated normal (> 0), same "
            "shape as ``mu``."
        ),
    )
    low: float | list[float | None] | None = pydantic.Field(
        None,
        description=(
            "Lower bound of the delay (>= 0), same shape as ``mu``. "
            "Absent or None: 0."
        ),
    )
    high: float | list[float | None] | None = pydantic.Field(
        None,
        description=(
            "Upper bound of the delay (> low), same shape as ``mu``. "
            "Absent or None: no upper bound."
        ),
    )

    def _columns(self):
        """The four parameters as per-order lists of equal length."""
        vector = isinstance(self.mu, list)
        mus = self.mu if vector else [self.mu]
        columns = [mus]
        for name in ("sigma", "low", "high"):
            raw = getattr(self, name)
            if raw is None and name != "sigma":
                columns.append([None] * len(mus))
                continue
            if isinstance(raw, list) != vector or (vector and len(raw) != len(mus)):
                raise ValueError(
                    f"normal law {name} must have the shape of mu "
                    f"(got mu={self.mu!r}, {name}={raw!r})."
                )
            columns.append(raw if vector else [raw])
        return columns

    @pydantic.model_validator(mode="after")
    def _well_posed(self):
        for k, (mu, sigma, low, high) in enumerate(zip(*self._columns()), start=1):
            if (mu is None) != (sigma is None):
                raise ValueError(
                    f"normal law order {k}: mu and sigma must both be set or "
                    f"both be None (got mu={mu!r}, sigma={sigma!r})."
                )
            if mu is None:
                if low is not None or high is not None:
                    raise ValueError(
                        f"normal law order {k}: an inactive order (mu and "
                        f"sigma None) carries no bound (got low={low!r}, "
                        f"high={high!r})."
                    )
                continue
            for name, value in (("mu", mu), ("sigma", sigma), ("low", low)):
                if value is not None and not math.isfinite(value):
                    raise ValueError(
                        f"normal law order {k}: {name} must be finite, got {value}."
                    )
            if sigma <= 0:
                raise ValueError(
                    f"normal law order {k}: sigma must be > 0, got {sigma}."
                )
            low = 0.0 if low is None else low
            if low < 0:
                raise ValueError(
                    f"normal law order {k}: low must be >= 0, got {low} "
                    f"(a delay is never negative)."
                )
            if high is not None and (math.isnan(high) or high <= low):
                raise ValueError(
                    f"normal law order {k}: high must be > low "
                    f"(got low={low}, high={high})."
                )
            bound = math.inf if high is None else high
            if truncated_normal_mass(mu, sigma, low, bound) <= 0.0:
                raise ValueError(
                    f"normal law order {k}: the law (mu={mu}, sigma={sigma}) "
                    f"puts no probability on [{low}, {bound}]."
                )
        return self

    def values(self):
        out = []
        for mu, sigma, low, high in zip(*self._columns()):
            if mu is None:
                out.append((None, None, None, None))
            else:
                out.append((mu, sigma, 0.0 if low is None else low, high))
        return out

    def absent_param_value(self, index):
        # Only the upper bound may be absent from an active order.
        return math.inf if self.param_fields[index] == "high" else None

    def is_active_value(self, value):
        if isinstance(value, tuple):
            value = value[0]
        return value is not None


ModeLaw = typing.Annotated[
    typing.Union[ModeLawExp, ModeLawDelay, ModeLawInst, ModeLawUniform, ModeLawNormal],
    pydantic.Field(discriminator="cls"),
]

#: Module-level adapter — an annotated union is not instantiable, wire
#: dicts are parsed through this single entry point.
MODE_LAW_ADAPTER = pydantic.TypeAdapter(ModeLaw)


def parse_mode_law(value, what="law"):
    """Normalise a law input (spec instance or wire dict) to a spec.

    Raises a clear ``ValueError`` on unknown ``cls`` tags or malformed
    dicts instead of letting pydantic's raw error surface unlabelled.
    """
    if isinstance(
        value,
        (ModeLawExp, ModeLawDelay, ModeLawInst, ModeLawUniform, ModeLawNormal),
    ):
        return value
    if isinstance(value, dict):
        try:
            return MODE_LAW_ADAPTER.validate_python(value)
        except pydantic.ValidationError as exc:
            raise ValueError(f"Invalid {what} specification: {exc}") from exc
    raise ValueError(
        f"Invalid {what} specification {value!r}: expected a ModeLaw "
        f"spec or a dict with a 'cls' tag in ('exp', 'delay', 'inst', "
        f"'uniform', 'normal')."
    )

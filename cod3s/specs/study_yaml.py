"""Pydantic schemas for the ``study.yaml`` format consumed by ``run-cod3s-study``.

The schemas in this module are the **single source of truth** for the
study YAML wire format. They mirror the constructors of the runtime
classes they target so a ``model_dump()`` of a spec can be passed to
the corresponding constructor with ``cls(**spec_dict)`` (minus the
``cls`` discriminator field).

Layout (top-level YAML):

.. code-block:: yaml

    name: "My study"
    description: "..."
    version: "1.0.0"          # optional, see STUDY_YAML_VERSION
    system_model: "model.yaml"  # path to the model used by the SystemBuilder
    failure_modes: [...]      # list[FailureModeSpec] — discriminated on cls
    events: [...]             # list[EventSpec]
    indicators: [...]         # list[IndicatorSpec]
    targets: [...]            # list[TargetSpec]
    attribute_overrides:      # optional, platform-style overrides
      component_attr: [...]
      failure_mode_param: [...]
    simulation:               # SimulationConfig
      nb_runs: 1000
      schedule: [...]
      seed: 42
    results: {...}            # ResultsConfig (optional)
    x-anything: ...           # extension key — ignored (see below)

``StudyYaml`` is ``extra="forbid"``: a misspelled section (``simulaton:``)
is an error rather than a silently ignored key. The one exception is a
**top-level extension key**, any key prefixed ``x-``
(:data:`STUDY_YAML_EXTENSION_PREFIX`), which is dropped before
validation. It exists so a study can hold YAML anchors it factors plot
styling or failure-mode defaults through — anchors need a node to be
*defined* on, and every section of this schema is typed:

.. code-block:: yaml

    x-custom_config:
      plot_layout_base: &plot_layout_base
        markers: false
      color_palette:
        orange: &cs_orange ["#ff7f0e"]

    results:
      plot_indicators:
        - id: "Electro"
          color_discrete_sequence: *cs_orange
          <<: *plot_layout_base

Nothing reads an ``x-`` key: PyYAML resolves anchors and aliases while
parsing, so by the time a spec is validated the definitions have already
done their work. See ``StudyYaml._drop_extension_keys``.

Backward-compat: a study.yaml that uses the **legacy** ``occ_law``
discriminator (``"exp"`` / ``"delay"``) instead of ``cls`` is accepted
— the validator translates it. New writers should emit ``cls``.

The class hierarchy under ``FailureModeSpec`` is a Pydantic
discriminated union on the ``cls`` field. To support a future
``ObjFM`` subclass without modifying this module, downstream code
emits ``ObjFMGenericSpec`` instances (which preserve unknown kwargs
via ``extra="allow"``). ``cls`` is a name of the format; what an engine
builds for it is that engine's business.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union, get_args

import pydantic

#: Semantic version of the wire format. Bump:
#:
#: - **patch** when adding an optional field with a default
#: - **minor** when adding a required field (or a new shape that older
#:   readers can choose to ignore)
#: - **major** when removing a field, renaming a field, or changing
#:   the meaning of an existing field
#:
#: A reader refuses a major it does not know (cf.
#: :func:`check_study_format_version`); minor/patch drift is tolerated.
#:
#: - 1.0.1: added optional ``failure_effects_trans`` /
#:   ``repair_effects_trans`` (trans-based one-shot effects) on
#:   ``FailureModeBaseSpec`` — patch (optional fields defaulting to {}).
#: - 1.0.2: added optional ``step`` (PDMP phase the mode's effect
#:   methods are placed in) on ``FailureModeBaseSpec`` — patch
#:   (optional field defaulting to None).
#: - 1.0.3: admitted top-level ``x-`` extension keys on ``StudyYaml``
#:   (dropped before validation) — patch (an optional, ignorable key
#:   family; no existing field changes shape or meaning).
#: - 1.0.4: uniqueness is keyed on runtime identity — ``(target,
#:   fm_name)`` for failure modes instead of ``fm_name`` alone, and a
#:   new check on ``events.name``, both over enabled entries only —
#:   patch (no field added, removed or changed in meaning; the rule was
#:   keyed on a premise the runtime does not hold).
#: - 1.0.5: added optional ``pdmp_schema`` (PDMP integration schema) on
#:   ``SimulationConfig`` — patch (optional field defaulting to None).
#:   Also covers ``pdmp_dt``, added earlier without a bump.
#: - 2.0.0: removed ``hooks`` (lists of Python scripts to run around the
#:   simulation) — major (a field is removed). The format describes a
#:   study and names no code to execute; nothing ever ran these scripts.
#:   A 1.x document without ``hooks`` is a valid 2.0.0 document, which is
#:   why major 1 stays readable.
STUDY_YAML_VERSION = "2.0.0"

#: The majors of the wire format this reader understands. Major 1 is
#: major 2 with one more optional field (``hooks``), refused by name where
#: a document still carries it.
STUDY_YAML_SUPPORTED_MAJORS = (1, 2)


class UnsupportedStudyFormatVersion(ValueError):
    """A study document states a version this reader does not understand."""

    def __init__(self, version: Any):
        self.version = version
        supported = ", ".join(str(major) for major in STUDY_YAML_SUPPORTED_MAJORS)
        super().__init__(
            f"study format version {version!r} is not supported: this reader "
            f"understands major(s) {supported} (it writes {STUDY_YAML_VERSION})"
        )


def check_study_format_version(version: Any) -> str:
    """Return ``version`` if this reader understands its major.

    The version is a semver ``major.minor.patch``. Minor and patch drift is
    tolerated in both directions: a newer minor only adds what an older
    reader may ignore or refuses by name. An unknown major, or a value that
    is not a semver, raises :class:`UnsupportedStudyFormatVersion`, whose
    message names the version.
    """
    parts = version.split(".") if isinstance(version, str) else []
    if len(parts) != 3 or not all(part.isascii() and part.isdigit() for part in parts):
        raise UnsupportedStudyFormatVersion(version)
    if int(parts[0]) not in STUDY_YAML_SUPPORTED_MAJORS:
        raise UnsupportedStudyFormatVersion(version)
    return version

#: Prefix marking a **top-level** study key as an extension field.
#:
#: The convention is the one OpenAPI and docker-compose use for the same
#: purpose. ``StudyYaml`` drops such keys before validation; every other
#: unknown key is still refused by ``extra="forbid"``. Matched
#: case-sensitively and only at the root — a nested spec has no reason to
#: carry one, since YAML anchors are document-scoped and can always be
#: defined at the root.
STUDY_YAML_EXTENSION_PREFIX = "x-"


def _is_extension_key(key: Any) -> bool:
    """Whether ``key`` is a top-level extension key (``x-…``).

    Non-string keys are possible in YAML (``2: …`` parses as an int) and
    are never extension keys.
    """
    return isinstance(key, str) and key.startswith(STUDY_YAML_EXTENSION_PREFIX)


# ---------------------------------------------------------------------------
# Failure mode specs — discriminated union on ``cls``.
# ---------------------------------------------------------------------------


class FailureModeBaseSpec(pydantic.BaseModel):
    """Common fields shared by all ``ObjFM*`` subclasses.

    Mirrors the base constructor of ``cod3s.ObjFM`` (cf.
    ``cod3s/pycatshoo/component.py:1161``). The ``cls`` field is the
    Pydantic discriminator; concrete subclasses fix it via ``Literal``.
    """

    model_config = pydantic.ConfigDict(extra="forbid")

    fm_name: str = pydantic.Field(
        ..., description="Failure mode name (must be unique across the study)."
    )
    targets: list[str] = pydantic.Field(
        ..., description="Target component names affected by this failure mode."
    )
    target_name: str | None = pydantic.Field(
        None,
        description=(
            "Custom name for the target combination. If None, auto-generated "
            "by ``ObjFM._factorize_target_names`` from the target list."
        ),
    )

    failure_state: str = pydantic.Field(
        "occ", description="Failure state name in the automaton."
    )
    failure_cond: bool | str | list = pydantic.Field(
        True,
        description=(
            "Failure firing condition. ``True`` = always fireable. "
            "``str`` = name of a boolean variable of the carrier. "
            "``list`` = structured cond (cf. ObjFM docstring)."
        ),
    )
    failure_effects: dict[str, Any] = pydantic.Field(
        default_factory=dict,
        description="Effects applied on the failure transition (var_name → value).",
    )
    failure_effects_trans: dict[str, Any] = pydantic.Field(
        default_factory=dict,
        description=(
            "Trans-based effects applied **once** at the instant the failure "
            "transition fires (var_name → value), as opposed to the "
            "state-clamped ``failure_effects``. Supported with every "
            "behaviour and law (on the target mirror in the external "
            "behaviours; on a draw edge, only when the draw lands in occ); "
            "rejected for a variable also in ``failure_effects``, and, in "
            "behaviour='internal' with combinations overlapping on a "
            "target, for a variable in ``repair_effects`` or "
            "``repair_effects_trans``. Empty by default."
        ),
    )

    repair_state: str = pydantic.Field(
        "rep", description="Repair state name in the automaton."
    )
    repair_cond: bool | str | list = pydantic.Field(
        True, description="Repair firing condition. Same shape as failure_cond."
    )
    repair_effects: dict[str, Any] = pydantic.Field(
        default_factory=dict,
        description="Effects applied on the repair transition.",
    )
    repair_effects_trans: dict[str, Any] = pydantic.Field(
        default_factory=dict,
        description=(
            "Trans-based effects applied **once** at the instant the repair "
            "transition fires (var_name → value). May hand back a variable "
            "clamped by ``failure_effects``, also with several targets. "
            "Supported with every behaviour and law (on the target mirror "
            "in the external behaviours); rejected for a variable also in "
            "``repair_effects``, and, in behaviour='internal' with "
            "combinations overlapping on a target, for a variable in "
            "``failure_effects_trans``. Empty by default."
        ),
    )

    behaviour: Literal["internal", "external", "external_rep_indep"] = pydantic.Field(
        "internal",
        description="ObjFM behaviour mode (cf. cod3s.ObjFM docstring).",
    )
    drop_inactive_automata: bool = pydantic.Field(
        True,
        description="Whether to skip creating automata with inactive (zero-rate) occ laws.",
    )

    step: str | None = pydantic.Field(
        None,
        description=(
            "Name of the PDMP step (PyCATSHOO phase, declared with "
            "``system.addStep(...)``) the mode's effect methods are placed "
            "in. Resolved by name against the system at construction time "
            "(cf. ``cod3s.ObjMode2S.__init__``), which raises if no such "
            "step exists. ``None`` (default) leaves the effect methods "
            "outside any explicit phase — the historical behaviour of a "
            "system that declares no step."
        ),
    )

    enabled: bool = pydantic.Field(
        True,
        description=(
            "When False, the failure mode is parsed but not added to the system "
            "(non-instantiated). Useful for sensitivity studies."
        ),
    )


def _coerce_param_array(v: Any) -> list[Any]:
    """Promote a scalar param to a single-element list.

    Legacy study.yaml files (cf. ``tests/usecases/.../study.yaml``)
    write ``failure_param: 1`` as a scalar. The runtime promotes it
    via ``[failure_param] if not isinstance(failure_param, list)``,
    we mirror that here so the spec round-trips correctly.
    """
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


class ObjFMExpSpec(FailureModeBaseSpec):
    """Exponential law failure mode. Mirror of ``cod3s.ObjFMExp``.

    ``failure_param`` is a list of ``λ`` (rates) indexed by cc-order
    (1-based: index 0 = order 1 failures). ``repair_param`` is a list
    of ``μ`` (rates).

    Example: 3 components, cc_order up to 3 → ``failure_param =
    [λ_indep, λ_2_in_3, λ_3_in_3]``.
    """

    cls: Literal["ObjFMExp"] = pydantic.Field(
        "ObjFMExp",
        description="Discriminator. Locks this spec to ObjFMExp.",
    )

    failure_param: list[float] = pydantic.Field(
        default_factory=list,
        description="Failure rates (λ) per cc-order, length ≤ len(targets).",
    )
    repair_param: list[float] = pydantic.Field(
        default_factory=list,
        description="Repair rates (μ) per cc-order, length ≤ len(targets).",
    )

    @pydantic.field_validator("failure_param", "repair_param", mode="before")
    @classmethod
    def _accept_scalar(cls, v: Any) -> list[Any]:
        return _coerce_param_array(v)


class ObjFMDelaySpec(FailureModeBaseSpec):
    """Deterministic delay failure mode. Mirror of ``cod3s.ObjFMDelay``.

    ``failure_param`` = time-to-failure (ttf) per cc-order;
    ``repair_param`` = time-to-repair (ttr) per cc-order.
    """

    cls: Literal["ObjFMDelay"] = pydantic.Field("ObjFMDelay")

    failure_param: list[float] = pydantic.Field(default_factory=list)
    repair_param: list[float] = pydantic.Field(default_factory=list)

    @pydantic.field_validator("failure_param", "repair_param", mode="before")
    @classmethod
    def _accept_scalar(cls, v: Any) -> list[Any]:
        return _coerce_param_array(v)


class ObjFMInstSpec(FailureModeBaseSpec):
    """On-demand failure mode. Mirror of ``cod3s.ObjFMInst``.

    One Bernoulli draw per demand front (the demand is the inherited
    ``failure_cond`` — no extra field). ``failure_param`` is a list of
    ``gamma`` (failure probabilities per solicitation) indexed by
    cc-order, symmetric to the ``lambda_k`` of ``ObjFMExpSpec``.
    ``repair_param`` is a list of ``mu`` — the repair stays governed by
    an **exponential** law.
    """

    cls: Literal["ObjFMInst"] = pydantic.Field(
        "ObjFMInst",
        description="Discriminator. Locks this spec to ObjFMInst.",
    )

    failure_param: list[float] = pydantic.Field(
        default_factory=list,
        description=(
            "On-demand failure probabilities (gamma) per cc-order, "
            "length ≤ len(targets)."
        ),
    )
    repair_param: list[float] = pydantic.Field(
        default_factory=list,
        description="Repair rates (mu, exponential) per cc-order.",
    )

    @pydantic.field_validator("failure_param", "repair_param", mode="before")
    @classmethod
    def _accept_scalar(cls, v: Any) -> list[Any]:
        return _coerce_param_array(v)

    @pydantic.field_validator("failure_param")
    @classmethod
    def _probs_in_unit_interval(cls, v: list[float]) -> list[float]:
        for gamma in v:
            if not 0 <= gamma <= 1:
                raise ValueError(f"gamma must be a probability in [0, 1], got {gamma}")
        return v


class ObjFMGenericSpec(FailureModeBaseSpec):
    """Forward-compatible generic ObjFM spec.

    Use when targeting a custom ``ObjFM`` subclass not yet known to
    ``cod3s/specs``. The runtime resolves ``cls`` against the
    ``register_fm_class``-populated registry; the user provides
    ``failure_param_name`` / ``repair_param_name`` explicitly to
    match the subclass's parameter shape.

    Subclass-specific kwargs pass through via ``extra="allow"``. For
    ``cls: ObjMode2S`` this carries the engine fields, among which
    ``effects_priority`` (int): the rank of the mode's held effects
    against the other modes writing the same target variable (see
    :class:`cod3s.ObjMode2S`). It is not a declared field, so it only
    reaches the constructor when set; a cod3s older than 1.25.0 refuses
    it through its strict constructor instead of ignoring it.
    """

    model_config = pydantic.ConfigDict(extra="allow")

    cls: str = pydantic.Field(
        ...,
        description="Name of the mode class, as the format spells it (``ObjMode2S``).",
    )

    failure_param_name: list[str] = pydantic.Field(
        default_factory=list,
        description="Names of failure parameters (e.g. ['lambda'] or ['weibull_k', 'weibull_lambda']).",
    )
    failure_param: list[Any] = pydantic.Field(default_factory=list)

    repair_param_name: list[str] = pydantic.Field(
        default_factory=list,
        description="Names of repair parameters.",
    )
    repair_param: list[Any] = pydantic.Field(default_factory=list)

    @pydantic.field_validator("failure_param", "repair_param", mode="before")
    @classmethod
    def _accept_scalar(cls, v: Any) -> list[Any]:
        return _coerce_param_array(v)

    @pydantic.field_validator("cls")
    @classmethod
    def _reject_known_classes(cls, v: str) -> str:
        if v in {"ObjFMExp", "ObjFMDelay", "ObjFMInst"}:
            raise ValueError(
                f"Use the typed spec ({v}Spec) instead of ObjFMGenericSpec for {v!r}."
            )
        return v


def _failure_mode_discriminator(v: Any) -> str:
    """Callable discriminator for the FailureModeSpec union.

    Pydantic 2 requires every union member to declare its discriminator
    field as a ``Literal``. Since ``ObjFMGenericSpec.cls`` is an open
    ``str`` (any registered subclass name), we route it via a callable
    that returns one of the three tags ``"ObjFMExp"``, ``"ObjFMDelay"``,
    ``"__generic__"``.
    """
    cls = v.get("cls") if isinstance(v, dict) else getattr(v, "cls", None)
    if cls == "ObjFMExp":
        return "ObjFMExp"
    if cls == "ObjFMDelay":
        return "ObjFMDelay"
    if cls == "ObjFMInst":
        return "ObjFMInst"
    return "__generic__"


#: Discriminated union for failure modes. Dispatches via the ``cls``
#: field for ObjFMExp / ObjFMDelay, falls through to ObjFMGenericSpec
#: for any other (registered) subclass name.
FailureModeSpec = Annotated[
    Union[
        Annotated[ObjFMExpSpec, pydantic.Tag("ObjFMExp")],
        Annotated[ObjFMDelaySpec, pydantic.Tag("ObjFMDelay")],
        Annotated[ObjFMInstSpec, pydantic.Tag("ObjFMInst")],
        Annotated[ObjFMGenericSpec, pydantic.Tag("__generic__")],
    ],
    pydantic.Discriminator(_failure_mode_discriminator),
]


# ---------------------------------------------------------------------------
# Event specs — mirror of ``cod3s.ObjEvent``.
# ---------------------------------------------------------------------------


class EventSpec(pydantic.BaseModel):
    """Mirror of ``cod3s.ObjEvent`` constructor.

    Cf. ``cod3s/pycatshoo/component.py:829``.
    """

    model_config = pydantic.ConfigDict(extra="forbid")

    cls: Literal["ObjEvent"] = pydantic.Field("ObjEvent")
    name: str
    cond: list | str | bool = pydantic.Field(
        ...,
        description=(
            "Event firing condition. Either a structured nested-list "
            "spec (cf. ObjEvent docstring) or the name of a boolean variable."
        ),
    )
    inner_logic: Literal["all", "any"] = "all"
    outer_logic: Literal["all", "any"] = "any"
    cond_operator: Literal["==", "!=", "<", "<=", ">", ">="] = "=="
    cond_value: Any = True
    tempo_occ: float = 0.0
    tempo_not_occ: float = 0.0
    event_aut_name: str = "ev"
    occ_state_name: str = "occ"
    not_occ_state_name: str = "not_occ"
    enabled: bool = True


# ---------------------------------------------------------------------------
# Indicator specs — mirror of ``system.add_indicator`` regex shape.
# ---------------------------------------------------------------------------


class IndicatorSpec(pydantic.BaseModel):
    """Mirror of ``cod3s.PycSystem.add_indicator`` keyword arguments.

    Cf. ``cod3s/pycatshoo/system.py:418``. Supports regex matching on
    component name + attribute name, plus pass-through of any
    PycAttrIndicator constructor kwargs via ``extra="allow"``.
    """

    model_config = pydantic.ConfigDict(extra="allow")

    component: str = pydantic.Field(
        ".*",
        description="Regex pattern for component names (anchored to ^…$ at runtime).",
    )
    attr_name: str = pydantic.Field(
        ".*",
        description="Regex pattern for attribute names.",
    )
    attr_type: str = pydantic.Field(
        ..., description="Attribute type ('VAR', 'REF', etc.)."
    )
    stats: list[str] = pydantic.Field(default_factory=lambda: ["mean"])
    enabled: bool = True


# ---------------------------------------------------------------------------
# Target specs — mirror of ``system.add_targets``.
# ---------------------------------------------------------------------------


class TargetSpec(pydantic.BaseModel):
    """Mirror of an entry consumed by ``cod3s.PycSystem.add_targets``.

    Two shapes: either ``name`` matches an existing ObjEvent (occ
    transition becomes the target), or the full
    ``addTarget(name, var, type, op?, value?)`` tuple is provided.
    """

    model_config = pydantic.ConfigDict(extra="forbid")

    name: str
    var: str | None = pydantic.Field(
        None,
        description="Variable expression (e.g. 'comp.attr.signal_out'). Leave None for ObjEvent-based targets.",
    )
    var_type: Literal["ST", "VAR"] | None = pydantic.Field(
        None, description="'ST' = state, 'VAR' = variable."
    )
    operator: Literal["==", "!=", "<", "<=", ">", ">="] | None = None
    value: Any = None
    enabled: bool = True


# ---------------------------------------------------------------------------
# Attribute overrides — extension for cod3s-platform integration.
# ---------------------------------------------------------------------------


class AttributeOverride(pydantic.BaseModel):
    """A single attribute override applied at simulation start.

    Used by ``cod3s-platform`` to project user-edited overrides
    (lambda/mu tweaks, init flags) onto the built system before
    ``simulate()``.
    """

    model_config = pydantic.ConfigDict(extra="forbid")

    component: str
    attribute: str
    value: Any
    attribute_role: str | None = pydantic.Field(
        None,
        description="Optional role hint ('init', 'logic', etc.) — not used by the runtime.",
    )
    source: str | None = pydantic.Field(
        None, description="Free-form provenance label (audit/debug)."
    )


class FailureModeParamOverride(pydantic.BaseModel):
    """Override of a single failure mode parameter (e.g. lambda or mu)."""

    model_config = pydantic.ConfigDict(extra="forbid")

    fm_name: str = pydantic.Field(
        ..., description="Target failure mode name (must be unique)."
    )
    field: Literal["failure_param", "repair_param"] = pydantic.Field(
        ...,
        description="Which array to override. The full array is replaced.",
    )
    value: list[Any] = pydantic.Field(
        ..., description="New parameter array (length must match cc-order count)."
    )
    source: str | None = None


class AttributeOverrides(pydantic.BaseModel):
    """Container for the two override flavours.

    Optional in study.yaml. Empty container = no override.
    """

    model_config = pydantic.ConfigDict(extra="forbid")

    component_attr: list[AttributeOverride] = pydantic.Field(default_factory=list)
    failure_mode_param: list[FailureModeParamOverride] = pydantic.Field(
        default_factory=list
    )


# ---------------------------------------------------------------------------
# Simulation parameters.
# ---------------------------------------------------------------------------


class ScheduleEntry(pydantic.BaseModel):
    """A single observation schedule entry.

    Two shapes:

    - ``{start: float, end: float, nvalues: int}`` for a linear range
    - ``{instant: float}`` for a single timestamp

    The runner expands ranges into instant lists.
    """

    model_config = pydantic.ConfigDict(extra="forbid")

    start: float | None = None
    end: float | None = None
    nvalues: int | None = None
    instant: float | None = None

    @pydantic.model_validator(mode="after")
    def _check_shape(self) -> "ScheduleEntry":
        if self.instant is not None:
            if any(x is not None for x in (self.start, self.end, self.nvalues)):
                raise ValueError(
                    "ScheduleEntry: 'instant' is exclusive with start/end/nvalues."
                )
            return self
        if self.start is None or self.end is None or self.nvalues is None:
            raise ValueError(
                "ScheduleEntry: provide either 'instant' or all of (start, end, nvalues)."
            )
        if self.nvalues < 1:
            raise ValueError("ScheduleEntry.nvalues must be ≥ 1.")
        if self.end < self.start:
            raise ValueError("ScheduleEntry.end must be ≥ start.")
        return self


#: PDMP integration schemas, spelled as PyCATSHOO's ``TSchemaType`` names.
#: Listed here rather than read from the engine so the spec validates
#: without importing PyCATSHOO; a test pins it to the binary's enum.
PdmpSchema = Literal[
    "euler",
    "runge_kutta4",
    "runge_kutta_cash_karp54",
    "runge_kutta_dopri5",
    "runge_kutta_fehlberg78",
    "modified_midpoint",
    "controlled_rk_cash_karp54",
    "controlled_rk_dopri5",
    "controlled_rk_fehlberg78",
    "controlled_bulirsch_stoer",
    "dense_rk_dopri5",
    "dense_bulirsch_stoer",
    "backward_differentiation_formulas",
    "adams_moulton",
    "implicit_differential_algebraic",
    "newton_krilov",
    "IDA_NK",
]
PDMP_SCHEMAS: tuple[str, ...] = get_args(PdmpSchema)


class SimulationConfig(pydantic.BaseModel):
    """Mirror of the ``simulation`` section consumed by ``run-cod3s-study``.

    Pass-through ``extra="allow"`` so simulator-specific knobs
    (verbosity, MPI hints, etc.) survive the round-trip.
    """

    model_config = pydantic.ConfigDict(extra="allow")

    nb_runs: int | None = pydantic.Field(
        None, description="Monte-Carlo run count. None = simulator default."
    )
    schedule: list[ScheduleEntry] = pydantic.Field(
        default_factory=list,
        description="Observation schedule (list of ranges or instants).",
    )
    seed: int | None = pydantic.Field(None, description="RNG seed for reproducibility.")
    monitor_patterns: list[str] = pydantic.Field(
        default_factory=lambda: ["#.*"],
        description=(
            "PyCATSHOO ``monitorTransition`` patterns applied before "
            "simulation. Each pattern is passed in turn — PyCATSHOO is "
            "additive. The ``#`` prefix asks for a regex match. Default "
            '``["#.*"]`` monitors every transition (failures, repairs, '
            'and user-defined). Restrict via eg. ``["#.*\\\\.occ.*"]`` '
            "for failures only (pre-1.6.0 behaviour). An empty list "
            "disables monitoring entirely."
        ),
    )
    filter_objfm_in_sequences: bool = pydantic.Field(
        default=True,
        description=(
            "When True (default), the ``study_runner`` pipeline calls "
            "``SequenceAnalyser.filter_objfm_cycles(inplace=True)`` after "
            "``group_sequences``. The filter is mode-aware (auto-discovery "
            "via ``from_pyc_system``): in ``internal`` mode it drops paired "
            "occ/rep cycles ; in ``external`` / ``external_rep_indep`` modes "
            "it additionally drops every event whose ``obj == fm_name`` "
            "and the paired ``{target}.{fm_name}__{occ,rep}`` events on "
            "each target. Set to ``False`` to keep the integral trace "
            "(audit / debugging)."
        ),
    )
    strict_failure_modes: bool = pydantic.Field(
        default=False,
        description=(
            "When True, ``run_study`` aborts if any enabled failure mode "
            "failed to build (the runner otherwise swallows construction "
            "errors: log + continue, and the study runs with SILENTLY "
            "missing modes — optimistic reliability figures). Recommended "
            "True for production studies; kept False by default for "
            "backward compatibility."
        ),
    )
    filter_objevent_in_sequences: bool = pydantic.Field(
        default=True,
        description=(
            "When True (default), the ``study_runner`` pipeline calls "
            "``SequenceAnalyser.filter_objevent_cycles(inplace=True)`` "
            "after ``filter_objfm_cycles``. It cancels paired "
            "``{event}.occ`` / ``{event}.not_occ`` transitions of each "
            "ObjEvent (auto-discovered via ``from_pyc_system``) — a "
            "transient that nets back to nominal. A held ``occ`` (the "
            "reached target) is unbalanced and survives. Set to "
            "``False`` to keep the integral occ/not_occ trace."
        ),
    )
    pdmp_dt: float | None = pydantic.Field(
        None,
        gt=0.0,
        description=(
            "Base integration step of the PDMP solver, in the model's time "
            "unit. ``None`` leaves PyCATSHOO's own default (0.01), which is "
            "what every study ran on before this field existed.\n\n"
            "It governs how much work a continuous model does, "
            "PROPORTIONALLY: the solver re-evaluates the whole continuous "
            "network ``1 / pdmp_dt`` times per unit of simulated time, once "
            "per stage of the integration schema. Measured on an "
            "electrolysis plant of thirteen continuous components, halving "
            "the work by moving from 0.01 to 0.02 left every switching date "
            "unchanged.\n\n"
            "What a larger step costs is NOT integration accuracy -- "
            "integrated quantities stayed within 1e-5 of a fine reference up "
            "to 0.25 -- but the resolution at which a threshold crossing is "
            "located. A step wider than the shortest episode a study needs to "
            "see makes that episode DISAPPEAR, with nothing raised anywhere. "
            "Keep it at or below half the duration of the shortest phenomenon "
            "of interest.\n\n"
            "Ignored, deliberately without warning, by a purely discrete "
            "model: such a system has no PDMP manager at all, so there is "
            "nothing for this to govern."
        ),
    )
    pdmp_schema: PdmpSchema | None = pydantic.Field(
        None,
        description=(
            "Integration schema of the PDMP solver, by its PyCATSHOO "
            "``TSchemaType`` name. ``None`` leaves PyCATSHOO's own default "
            "(``runge_kutta4``), which is what every study ran on before "
            "this field existed.\n\n"
            "``dense_rk_dopri5`` avoids a known defect of PyCATSHOO 1.2.6 "
            "(cod3s issue #5): with the fixed-step schemas, "
            "``CPDMPManager::doSteps`` can dereference a stale pointer into "
            "its memorised trajectory when a discrete jump is followed, "
            "within the same call, by a schedule instant. The process then "
            "dies with SIGSEGV, depending only on the schedule. Measured on "
            "a hydrogen plant of 26 components: the crashing schedule and "
            "five others completed with ``dense_rk_dopri5``, four to six "
            "times faster, with indicators within 2e-4 of the default "
            "schema. Whether ``pdmp_dt`` still sets the resolution of a "
            "threshold crossing under an adaptive schema was not measured.\n\n"
            "``implicit_differential_algebraic``, ``newton_krilov`` and "
            "``IDA_NK`` need algebraic equations: on a purely differential "
            "model the simulation fails at start with a PyCATSHOO error.\n\n"
            "Ignored, like ``pdmp_dt``, by a purely discrete model."
        ),
    )


# ---------------------------------------------------------------------------
# Results / output configuration.
# ---------------------------------------------------------------------------


class ResultsIndicatorSpec(pydantic.BaseModel):
    """Indicator CSV export spec (cf. run_cod3s_study.py:189-247)."""

    model_config = pydantic.ConfigDict(extra="forbid")

    id: str = pydantic.Field(
        ..., description="Output file stem (used as 'output_dir/{id}.csv')."
    )
    output: list[Literal["csv"]] = pydantic.Field(default_factory=lambda: ["csv"])
    comp_pattern: str = pydantic.Field(".*", description="Component name regex.")
    attr_pattern: str = pydantic.Field(".*", description="Attribute name regex.")


class PlotIndicatorSpec(pydantic.BaseModel):
    """Plot output spec — passed almost as-is to ``system.indic_px_line``."""

    model_config = pydantic.ConfigDict(extra="allow")

    id: str = pydantic.Field(..., description="Output file stem.")
    output: list[Literal["html", "png"]] = pydantic.Field(
        default_factory=lambda: ["html"]
    )
    write_options: dict[str, Any] = pydantic.Field(default_factory=dict)


class ResultsConfig(pydantic.BaseModel):
    """Results output specification."""

    model_config = pydantic.ConfigDict(extra="forbid")

    indicators: list[ResultsIndicatorSpec] = pydantic.Field(default_factory=list)
    plot_indicators: list[PlotIndicatorSpec] = pydantic.Field(default_factory=list)


# ---------------------------------------------------------------------------
# Top-level study YAML.
# ---------------------------------------------------------------------------


class StudyYaml(pydantic.BaseModel):
    """Root of the study.yaml file.

    All sub-sections are optional except ``simulation`` (which itself
    has only optional fields). A study.yaml with no failure_modes /
    indicators / events / targets is a valid (degenerate) study that
    just runs the bare system.

    Unknown keys are refused (``extra="forbid"``) so a misspelled
    section surfaces as an error instead of being silently ignored. Top
    level ``x-`` keys are the single exception: they are dropped before
    validation (cf. ``_drop_extension_keys``).
    """

    model_config = pydantic.ConfigDict(extra="forbid")

    name: str = pydantic.Field(..., description="Human-readable study name.")
    description: str = pydantic.Field("", description="Free-form description.")
    version: str = pydantic.Field(STUDY_YAML_VERSION, description="Wire-format semver.")

    system_model: str | None = pydantic.Field(
        None,
        description=(
            "Path (relative to study.yaml) of the model artifact consumed by "
            "the SystemBuilder. Format depends on the builder: a YAML model "
            "for ``YamlModelBuilder``, a platform JSON export for "
            "``PlatformExportBuilder``."
        ),
    )

    failure_modes: list[FailureModeSpec] = pydantic.Field(default_factory=list)
    events: list[EventSpec] = pydantic.Field(default_factory=list)
    indicators: list[IndicatorSpec] = pydantic.Field(default_factory=list)
    targets: list[TargetSpec] = pydantic.Field(default_factory=list)
    attribute_overrides: AttributeOverrides | None = None
    simulation: SimulationConfig = pydantic.Field(default_factory=SimulationConfig)
    results: ResultsConfig | None = None

    @pydantic.field_validator("version")
    @classmethod
    def _check_version(cls, value: str) -> str:
        """Refuse a document of a major this reader does not understand."""
        return check_study_format_version(value)

    @pydantic.model_validator(mode="before")
    @classmethod
    def _legacy_occ_law_to_cls(cls, data: Any) -> Any:
        """Translate legacy ``occ_law: "exp"|"delay"`` to ``cls`` discriminator.

        Older study.yaml files (cf. tests/usecases/.../study.yaml)
        used ``occ_law`` to select between exponential and delay laws —
        a plain STRING. Map it to the new ``cls`` discriminator at parse
        time so existing files keep loading.

        Since 1.14.x the native ``ObjMode2S`` wire legitimately carries
        ``occ_law`` as a STRUCTURED ModeLaw spec (a mapping, e.g.
        ``{cls: exp, rate: [...]}``). Only legacy string values are
        migrated/popped here; a mapping is left untouched (1.14.2 fix —
        the previous unconditional ``pop`` silently swallowed the native
        law spec, a silent-wrong-model channel).
        """
        if not isinstance(data, dict):
            return data
        modes = data.get("failure_modes")
        if not isinstance(modes, list):
            return data
        for fm in modes:
            if not isinstance(fm, dict):
                continue
            occ_law = fm.get("occ_law")
            if not isinstance(occ_law, str) and occ_law is not None:
                # Structured ModeLaw spec (native ObjMode2S wire): not
                # the legacy discriminator — leave it in place.
                continue
            fm.pop("occ_law", None)
            if "cls" in fm:
                # cls takes precedence; a legacy string occ_law is
                # dropped silently to let writers transition without
                # churn.
                continue
            if occ_law == "exp":
                fm["cls"] = "ObjFMExp"
            elif occ_law == "delay":
                fm["cls"] = "ObjFMDelay"
            elif occ_law is not None:
                raise ValueError(
                    f"failure_modes[{fm.get('fm_name', '?')!r}]: unknown "
                    f"legacy occ_law={occ_law!r}. Use cls=ObjFMExp/ObjFMDelay "
                    f"or one of the spec classes registered via register_fm_class."
                )
        return data

    # NOTE: Pydantic runs ``mode="before"`` model validators in REVERSE
    # definition order, so being declared last makes this one run FIRST —
    # every other validator then sees a mapping already free of extension
    # keys. Keep it last if you add another ``mode="before"`` validator.
    @pydantic.model_validator(mode="before")
    @classmethod
    def _drop_extension_keys(cls, data: Any) -> Any:
        """Drop top-level ``x-`` keys before ``extra="forbid"`` sees them.

        A study that factors repeated plot styling (or failure-mode
        defaults) through YAML anchors needs a node to *define* those
        anchors on, and every section of this schema is typed — so
        without an escape hatch the idiom is unexpressible. ``x-`` is the
        established extension-field convention (OpenAPI,
        docker-compose); cf. :data:`STUDY_YAML_EXTENSION_PREFIX`.

        The keys are **stripped, not retained**: PyYAML resolves anchors
        and aliases while parsing, so an ``x-`` mapping has already done
        its work by the time this runs. Keeping it would turn YAML
        plumbing into an API surface, and could not restore the anchors
        on a ``model_dump()`` round-trip anyway (the aliases are expanded
        in place, never re-factored).

        Only the root is treated this way, and only these keys are: a
        misspelled section (``simulaton:``) is still an error. The
        incoming mapping is not mutated — a copy is returned when there
        is something to drop.
        """
        if not isinstance(data, dict):
            return data
        if not any(_is_extension_key(key) for key in data):
            return data
        return {key: value for key, value in data.items() if not _is_extension_key(key)}

    @pydantic.model_validator(mode="after")
    def _check_unique_fm_names(self) -> "StudyYaml":
        """Reject two enabled failure modes of one name on one target.

        A failure mode is NOT identified by ``fm_name`` alone. The runtime
        names its component ``{target_name}__{mode_name}`` (cf.
        ``ObjMode2S.__init__``), so the same ``fm_name`` on two different
        targets builds two distinct components and collides with nothing.
        A study may therefore reuse one name across targets, which is how a
        family of like failures is normally written.

        What must stay unique is the pair: one target must not carry two
        modes of the same name, or ``the <name> mode of <component>`` stops
        designating anything -- and indicators refer to modes by name.
        Checked per target rather than per target *set*, so an overlap
        between a multi-target mode and a single-target one of the same
        name is caught too.

        ``enabled: false`` entries are skipped: they are never instantiated,
        and keeping disabled parameter variants side by side is a normal way
        to hold alternative scenarios in one study.
        """
        seen: set[tuple[str, str]] = set()
        for fm in self.failure_modes:
            if not fm.enabled:
                continue
            for target in fm.targets:
                if (target, fm.fm_name) in seen:
                    raise ValueError(
                        f"Duplicate failure_modes.fm_name {fm.fm_name!r} on "
                        f"target {target!r}. One component must not carry two "
                        f"enabled failure modes of the same name; the same "
                        f"name on OTHER targets is fine."
                    )
                seen.add((target, fm.fm_name))
        return self

    @pydantic.model_validator(mode="after")
    def _check_unique_event_names(self) -> "StudyYaml":
        """Reject two enabled events of one name.

        The mirror of the rule above, and the case where a collision is
        real: ``system.add_events`` passes ``name`` straight to
        ``add_component``, so an event's name IS its component name, with no
        target prefix to separate two of them. Two enabled events of one
        name overwrite each other in ``system.comp`` silently, and the
        second is the one anything looks up.
        """
        seen: set[str] = set()
        for event in self.events:
            if not event.enabled:
                continue
            if event.name in seen:
                raise ValueError(
                    f"Duplicate events.name {event.name!r}. An event's name "
                    f"is its component name, so two enabled events cannot "
                    f"share one."
                )
            seen.add(event.name)
        return self

    @pydantic.model_validator(mode="after")
    def _check_fm_targets_match_param_arity(self) -> "StudyYaml":
        """Surface configuration errors at parse time, not runtime.

        ``cod3s.ObjFM.__init__`` raises ``ValueError`` if
        ``len(failure_param) > len(targets)`` (cf.
        component.py:1235-1241). We catch that earlier with a clearer
        message tied to the field names.
        """
        for fm in self.failure_modes:
            if not isinstance(fm, (ObjFMExpSpec, ObjFMDelaySpec, ObjFMGenericSpec)):
                continue
            n_targets = len(fm.targets)
            for field in ("failure_param", "repair_param"):
                arr = getattr(fm, field)
                if len(arr) > n_targets:
                    raise ValueError(
                        f"failure_modes[{fm.fm_name!r}].{field} has {len(arr)} entries "
                        f"but only {n_targets} target(s). Each entry of {field} "
                        f"corresponds to one cc-order; the array must be no longer "
                        f"than the number of targets."
                    )
        return self

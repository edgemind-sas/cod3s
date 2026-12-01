"""An indicator that names its component exactly finds it by name.

An indicator over a set of components reaches the system as one indicator per
member, each written ``^name$``. Resolving such a pattern used to test it on
every component of the system, so N indicators on N components cost N x N
pattern tests before the first history. A pattern that can only match one name
is now asked by that name, and anything else keeps the pattern search.
"""

import Pycatshoo as Pyc
import pytest

import cod3s
from cod3s.pycatshoo.system import PycSystem, _exact_name


class Rail(cod3s.PycComponent):
    def __init__(self, name, **kwargs):
        super().__init__(name, **kwargs)
        self.failed = self.addVariable("failed", Pyc.TVarType.t_bool, False)


@pytest.fixture
def system():
    cod3s.terminate_session()
    system = PycSystem(name="IndicatorComponentLookup")
    for name in ("R1", "R10", "R2", "RE-XY", "REaXY"):
        Rail(name)
    yield system
    cod3s.terminate_session()


@pytest.mark.parametrize(
    "pattern, name",
    [
        ("^R1$", "R1"),
        ("^CCF_Comp_0042$", "CCF_Comp_0042"),
        ("^Pompe à vide$", "Pompe à vide"),
        (r"^RE\.XY$", "RE.XY"),
        (r"^a\-b$", "a-b"),
    ],
)
def test_an_anchored_literal_names_one_component(pattern, name):
    assert _exact_name(pattern) == name


@pytest.mark.parametrize(
    "pattern",
    [
        "R1",
        "^R1",
        "R1$",
        "^$",
        "^R.$",
        "^RE.XY$",
        "^R1|R2$",
        "^R[12]$",
        "^R1?$",
        "^(R1)$",
        r"^R\d$",
        r"^R\s$",
        "^R1\\",
        "^#R1$",
        "^R1\n$",
    ],
)
def test_anything_else_stays_a_pattern(pattern):
    assert _exact_name(pattern) is None


def _targets(system, **specs):
    return sorted(
        indicator.component
        for indicator in system.add_indicator_var(var="failed", **specs)
    )


def test_an_exact_name_reaches_its_component_and_no_other(system):
    assert _targets(system, component="^R1$") == ["R1"]


def test_an_escaped_character_is_the_character_itself(system):
    assert _targets(system, component=r"^RE\-XY$") == ["RE-XY"]


def test_an_unescaped_dot_is_still_read_as_a_pattern(system):
    assert _targets(system, component="^RE.XY$") == ["RE-XY", "REaXY"]


def test_a_name_no_component_carries_adds_nothing(system):
    assert _targets(system, component="^R3$") == []


def test_a_pattern_still_reaches_every_match(system):
    assert _targets(system, component="^R[0-9]+$") == ["R1", "R10", "R2"]


def test_the_three_indicator_kinds_agree_on_an_exact_name(system):
    by_attribute = system.add_indicator(
        component="^R2$", attr_name="^failed$", attr_type="VAR"
    )
    by_variable = system.add_indicator_var(component="^R2$", var="^failed$")
    assert [indicator.component for indicator in by_attribute] == ["R2"]
    assert [indicator.component for indicator in by_variable] == ["R2"]
    assert system.add_indicator_state(component="^R2$", state=".*") == []

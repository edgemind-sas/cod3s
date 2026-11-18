# ipdb is a debugger (pip install ipdb)

import pydantic
import typing
import warnings
from ..core import ObjCOD3S
from ..utils import get_operator_function
from .automaton import PycAutomaton
from .common import prepare_attr_tree, sanitize_cond_format
from .fm_wiring import (
    FmWiringMixin,
    HeldEffectArbiter,
    cc_comb_suffix,
    held_effect_writers,
    order_param_name,
    same_face_level_pulse_overlap,
)
from .mode_footprint import mode_footprint
from .mode_law import ModeLawInst, parse_mode_law
import Pycatshoo as pyc
import copy
import re
import colored
import textwrap
import itertools
import math


class PycVariable(ObjCOD3S):
    id: str = pydantic.Field(..., description="Variable id")
    name: str = pydantic.Field(None, description="Variable name")
    comp_name: str = pydantic.Field(None, description="Component name")
    value_init: typing.Any = pydantic.Field(None, description="Variable init value")
    value_current: typing.Any = pydantic.Field(None, description="Current value")
    _bkd: typing.Any = pydantic.PrivateAttr(None)

    @classmethod
    def from_bkd(basecls, bkd):
        obj = basecls(
            id=bkd.name(),
            name=bkd.basename(),
            comp_name=bkd.parent().name(),
            value_init=bkd.initValue(),
            value_current=bkd.value(),
        )
        obj._bkd = bkd
        return obj


class PycComponent(pyc.CComponent):
    def __init__(self, name, label=None, description=None, metadata=None, **kwargs):
        super().__init__(name)

        self.label = name if label is None else label
        self.description = self.label if description is None else description
        self.automata_d = {}

        self.metadata = copy.deepcopy(metadata) if metadata is not None else {}

        # Register the component in comp dictionnary
        self.system().comp[name] = self

    @property
    def class_name_bkd(self):
        return self.__class__.__name__

    @classmethod
    def get_subclasses(cls, recursive=True):
        """Enumerates all subclasses of a given class.

        # Arguments
        cls: class. The class to enumerate subclasses for.
        recursive: bool (default: True). If True, recursively finds all sub-classes.

        # Return value
        A list of subclasses of `cls`.
        """
        sub = cls.__subclasses__()
        if recursive:
            for cls in sub:
                sub.extend(cls.get_subclasses(recursive))
        return sub

    @classmethod
    def from_dict(basecls, **specs):
        cls_sub_dict = {cls.__name__: cls for cls in basecls.get_subclasses()}
        cls_sub_dict[basecls.__name__] = basecls

        clsname = specs.pop("cls")
        cls = cls_sub_dict.get(clsname)
        if cls is None:
            raise ValueError(f"{clsname} is not a subclass of {basecls.__name__}")

        return cls(**specs)

    def repr__value_fmt(self, value, fallback_fmt=""):
        if isinstance(value, bool):
            return f"{colored.fg('green')}" if value else f"{colored.fg('hot_pink_1a')}"
        else:
            return fallback_fmt

    def str__value_fmt(self, value, fallback_fmt=""):
        return self.repr__value_fmt(value=value, fallback_fmt=fallback_fmt)

    def repr__class_name_fmt(self):
        """Return colored formatting for the class name representation."""
        return f"{colored.fg('yellow')}{colored.attr('bold')}"

    def repr__class_name(self):
        """Return the colored class name representation of the component."""
        return f"{self.repr__class_name_fmt()}{self.__class__.__name__}{colored.attr('reset')}"

    def repr__instance_name_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('white')}"

    def repr__instance_name(self):
        """Return the colored instance name representation of the component."""
        return f"{self.repr__instance_name_fmt()}{self.name()}{colored.attr('reset')}"

    def repr__variables_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('steel_blue')}"

    def repr__variables_count_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('white')}"

    def repr__variables(self):
        """Return the colored instance name representation of the component."""
        return f"{self.repr__variables_fmt()}#var: {colored.attr('reset')}{self.repr__variables_count_fmt()}{len(self.variables())}{colored.attr('reset')}"

    def repr__cnct_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('chartreuse_3a')}"

    def repr__cnct_count_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('white')}"

    def repr__cnct(self):
        """Return the colored instance name representation of the component."""
        return f"{self.repr__cnct_fmt()}#cnct: {colored.attr('reset')}{self.repr__cnct_count_fmt()}{len(self.messageBoxes())}{colored.attr('reset')}"

    def __repr__(self):
        """Return a string representation showing class name and instance name."""
        return f"{self.repr__class_name()} {self.repr__instance_name()}: {self.repr__variables()} {self.repr__cnct()}"

    def str__class_name_fmt(self):
        """Return colored formatting for the class name representation."""
        return self.repr__class_name_fmt()

    def str__class_name(self):
        """Return the colored class name representation of the component."""
        return self.repr__class_name()

    def str__instance_name_fmt(self):
        """Return colored formatting for the instance name representation."""
        return self.repr__instance_name_fmt()

    def str__instance_name(self):
        """Return the colored instance name representation of the component."""
        return self.repr__instance_name()

    def str__variables_header(self):
        """Return colored formatting for the instance name representation."""
        return "Variables"

    def str__variables_header_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.attr('bold')}{colored.fg('steel_blue_3')}"

    def str__variables_name_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('steel_blue')}"

    def str__variables_value_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('white')}"

    def str__variables(self):
        """Return the colored instance name representation of the component."""
        lines = []
        # Add connection information if there are any connections
        lines.append(
            f"{self.str__variables_header_fmt()}{self.str__variables_header()}{colored.attr('reset')}"
        )
        for var in self.variables():
            var_value = var.value()
            var_str = (
                f"{self.str__variables_name_fmt()}{var.basename()}{colored.attr('reset')}: "
                f"{self.str__value_fmt(var_value, self.str__variables_value_fmt())}{var_value}{colored.attr('reset')}"
            )
            lines.append(textwrap.indent(var_str, "  "))

        return "\n".join(lines)

    def str__cnct_header_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.attr('bold')}{colored.fg('cyan')}"

    def str__cnct_header(self):
        """Return colored formatting for the instance name representation."""
        return "Connections:"

    def str__cnct_name_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('white')}"

    def str__cnct_no_cnct_fmt(self):
        """Return colored formatting for the instance name representation."""
        return ""

    def str__cnct_no_cnct(self):
        """Return colored formatting for the instance name representation."""
        return "no connection"

    def str__cnct_target_name_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('wheat_1')}"

    def str__cnct_target_attr_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('white')}"

    def str__cnct(self):
        """Return the colored instance name representation of the component."""
        cnct_info = self.get_cnct_info()

        lines = []
        # Add connection information if there are any connections
        if cnct_info:
            lines.append(
                f"{self.str__cnct_header_fmt()}{self.str__cnct_header()}{colored.attr('reset')}"
            )
            for mb_name, info in cnct_info.items():
                count = info.get("count", 0)
                targets = info.get("targets", [])

                cnct_name = textwrap.indent(
                    f"{self.str__cnct_name_fmt()}{mb_name}{colored.attr('reset')}", "  "
                )

                if count > 0:
                    lines.append(cnct_name)
                    for target in targets:
                        cnct_specs_str = (
                            f"⟷  {self.str__cnct_target_name_fmt()}"
                            f"{target['obj']}{colored.attr('reset')}."
                            f"{self.str__cnct_target_attr_fmt()}{target['cnct']}{colored.attr('reset')}"
                        )
                        lines.append(textwrap.indent(cnct_specs_str, "    "))
                else:
                    cnct_specs_str = (
                        f"{cnct_name}: {self.str__cnct_no_cnct_fmt()}"
                        f"{self.str__cnct_no_cnct()}{colored.attr('reset')}"
                    )
                    lines.append(textwrap.indent(cnct_specs_str, "  "))

        return "\n".join(lines)

    def str__automata_header_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.attr('bold')}{colored.fg('cyan')}"

    def str__automata_header(self):
        """Return colored formatting for the instance name representation."""
        return "Automata"

    def str__automaton_name_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('white')}"

    def str__automaton_state_fmt(self):
        """Return colored formatting for the instance name representation."""
        return f"{colored.fg('rosy_brown')}"

    def str__automaton(self, aut):
        aut_str = (
            f"{self.str__automaton_name_fmt()}{aut.basename()}{colored.attr('reset')}: "
            f"{self.str__automaton_state_fmt()}{aut.currentState().basename()}{colored.attr('reset')}"
        )
        #    __import__("ipdb").set_trace()

        return aut_str

    def str__automata(self):
        """Return the colored instance name representation of the component."""
        lines = []
        # Add connection information if there are any connections
        lines.append(
            f"{self.str__automata_header_fmt()}{self.str__automata_header()}{colored.attr('reset')}"
        )
        for aut in self.automata():
            aut_str = self.str__automaton(aut)
            lines.append(textwrap.indent(aut_str, "  "))

        return "\n".join(lines)

    def __str__(self):
        """Return a string representation showing class name and instance name."""
        return (
            f"{self.str__class_name()} {self.str__instance_name()}\n"
            f"{textwrap.indent(self.str__variables(), '  ')}\n\n"
            f"{textwrap.indent(self.str__cnct(), '  ')}\n\n"
            f"{textwrap.indent(self.str__automata(), '  ')}"
        )

    def describe(self):
        """Returns a dictionary from a component."""
        dict_autom = {}
        for automKey in self.automata_d:
            dic_temp = self.automata_d.get(automKey)
            pycautom = PycAutomaton.from_dict(dic_temp)
            dict_autom_temp = pycautom.describe()
            dict_autom[automKey] = dict_autom_temp

        return {
            "name": self.name(),
            "label": self.label,
            "cls": self.className(),
            "description": self.description,
            "variables": [var.basename() for var in self.variables()],
            "automatons": dict_autom,
        }

    def add_automaton(self, **aut_specs):

        aut = PycAutomaton(**aut_specs)
        aut.update_bkd(self)

        self.automata_d[aut.name] = aut

        return aut

    def register_branch_effects(self, automaton, transition_name, branches):
        """Wire state-entry sensitive methods for each inst-branch's effects.

        Parameters
        ----------
        automaton : PycAutomaton
            Automaton hosting the inst transition.
        transition_name : str
            Name of the inst transition (used to namespace the sensitive
            method names; only required to be unique per (automaton, branch)).
        branches : list[StateProbModel]
            The transition's `target` list. Each branch with a non-empty
            ``effects`` dict gets a sensitive method registered on its target
            state, applying the effects whenever the state becomes active.

        Notes
        -----
        Effects are bound to the *target state* (state-entry pattern, like
        ``add_aut2st``). Brainstorm 2026-05-05 key decisions #3 and #4: target
        states must be distinct within a transition, so this association is
        unambiguous.
        """
        for branch in branches:
            if not branch.effects:
                continue

            target_state_bkd = automaton.get_state_by_name(branch.state)._bkd
            method_name = (
                f"branch_eff__{automaton.name}__{transition_name}__{branch.state}"
            )

            if branch.effects_format == "dict":
                effects_dict = branch.effects

                def _make_callback(state_bkd, eff):
                    def _callback():
                        if state_bkd.isActive():
                            for var, value in eff.items():
                                v = self.variable(var)
                                if v.value() != value:
                                    v.setValue(value)

                    return _callback

                callback = _make_callback(target_state_bkd, effects_dict)

                automaton._bkd.addSensitiveMethod(method_name, callback)
                for var in effects_dict.keys():
                    self.variable(var).addSensitiveMethod(method_name, callback)
                self.addStartMethod(method_name, callback)

            elif branch.effects_format == "records":
                effects_records = branch.effects

                def _make_callback_records(state_bkd, eff):
                    def _callback():
                        if state_bkd.isActive():
                            for elt in eff:
                                if elt["var"].value() != elt["value"]:
                                    elt["var"].setValue(elt["value"])

                    return _callback

                callback = _make_callback_records(target_state_bkd, effects_records)

                automaton._bkd.addSensitiveMethod(method_name, callback)
                for elt in effects_records:
                    elt["var"].addSensitiveMethod(method_name, callback)
                self.addStartMethod(method_name, callback)

            else:
                raise ValueError(
                    f"Unsupported effects_format {branch.effects_format!r} for branch {branch.state}"
                )

    def add_aut2st(
        self,
        name,
        st1="absent",
        st2="present",
        init_st2=False,
        trans_name_12_fmt="{st1}_to_{st2}",
        cond_occ_12=True,
        occ_law_12=None,
        occ_interruptible_12=True,
        effects_st1=None,
        effects_st1_format="dict",
        trans_name_21_fmt="{st2}_to_{st1}",
        cond_occ_21=True,
        occ_law_21=None,
        occ_interruptible_21=True,
        effects_st2=None,
        effects_st2_format="dict",
        step=None,
        pdmp_managers=None,
    ):
        """
                Adds a two-state automaton to the component.

                This method creates an automaton with two states and bidirectional transitions
                between them. It allows for configurable conditions, occurrence laws, and
                effects for each state and transition.

                Parameters
                ----------
                name : str
                    The name of the automaton.
                st1 : str, optional
                    The name of the first state (default is "absent").
                st2 : str, optional
                    The name of the second state (default is "present").
                init_st2 : bool, optional
                    If True, the initial state is st2; otherwise st1 (default is False).
                trans_name_12_fmt : str, optional
                    Format string for the transition name from st1 to st2
                    (default is "{st1}_to_{st2}").
                cond_occ_12 : bool, str, or callable, optional
                    The condition for the transition from st1 to st2 (default is True).
                    Can be a boolean, variable name string, or callable.
                occ_law_12 : dict, optional
                    The occurrence law for the transition from st1 to st2
                    (default is {"cls": "delay", "time": 0}).
                occ_interruptible_12 : bool, optional
                    If True, the transition from st1 to st2 is interruptible (default is True).
                effects_st1 : dict or list, optional
                    Effects to apply when in state st1 (default is {}).
                    Format depends on effects_st1_format parameter.
                effects_st1_format : str, optional
                    Format of effects_st1: "dict" for {var: value} or "records" for
                    [{"var": var_obj, "value": value}] (default is "dict").
                trans_name_21_fmt : str, optional
                    Format string for the transition name from st2 to st1
                    (default is "{st2}_to_{st1}").
                cond_occ_21 : bool, str, or callable, optional
                    The condition for the transition from st2 to st1 (default is True).
                    Can be a boolean, variable name string, or callable.
                occ_law_21 : dict, optional
                    The occurrence law for the transition from st2 to st1
                    (default is {"cls": "delay", "time": 0}).
                occ_interruptible_21 : bool, optional
                    If True, the transition from st2 to st1 is interruptible (default is True).
                effects_st2 : dict or list, optional
                    Effects to apply when in state st2 (default is {}).
                    Format depends on effects_st2_format parameter.
                effects_st2_format : str, optional
                    Format of effects_st2: "dict" for {var: value} or "records" for
                    [{"var": var_obj, "value": value}] (default is "dict").
                step : object, optional
                    Step object to add the sensitive methods to (default is None).
                pdmp_managers : list or object, optional
                    PDMP manager(s) to watch the transitions (default is []).

                Returns
                -------
                PycAutomaton
                    The created automaton object.

                Raises
                ------
                ValueError
                    If unsupported condition types or effect formats are provided.

                Examples
                --------
                >>> # Simple two-state automaton
                >>> comp.add_aut2st("power", st1="off", st2="on")

                >>> # With variable effects
                >>> comp.add_aut2st(
                ...     "valve",
                ...     st1="closed",
        b        ...     st2="open",
                ...     effects_st2={"flow_rate": 100}
                ... )
        """

        # Normalise mutable-default sentinels: each ``None`` parameter
        # falls back to the matching empty collection / canonical value.
        if occ_law_12 is None:
            occ_law_12 = {"cls": "delay", "time": 0}
        if occ_law_21 is None:
            occ_law_21 = {"cls": "delay", "time": 0}
        if effects_st1 is None:
            effects_st1 = {}
        if effects_st2 is None:
            effects_st2 = {}
        if pdmp_managers is None:
            pdmp_managers = []

        # st1_name = st_name_fmt.format(name=name, st=st1)
        # st2_name = st_name_fmt.format(name=name, st=st2)
        st1_name = st1
        st2_name = st2

        trans_name_12 = trans_name_12_fmt.format(name=name, st1=st1, st2=st2)
        trans_name_21 = trans_name_21_fmt.format(name=name, st1=st1, st2=st2)

        aut = PycAutomaton(
            # name=f"{self.name()}_{name}",
            name=name,
            states=[st1_name, st2_name],
            init_state=st2_name if init_st2 else st1_name,
            transitions=[
                {
                    "name": trans_name_12,
                    "source": st1_name,
                    "target": st2_name,
                    "is_interruptible": occ_interruptible_12,
                    "occ_law": occ_law_12,
                },
                {
                    "name": trans_name_21,
                    "source": st2_name,
                    "target": st1_name,
                    "is_interruptible": occ_interruptible_21,
                    "occ_law": occ_law_21,
                },
            ],
        )

        aut.update_bkd(self)

        # Jump 1 -> 2
        # -----------
        # Conditions
        if isinstance(cond_occ_12, bool) or callable(cond_occ_12):
            aut.get_transition_by_name(trans_name_12)._bkd.setCondition(cond_occ_12)

        elif isinstance(cond_occ_12, str):
            aut.get_transition_by_name(trans_name_12)._bkd.setCondition(
                self.variable(cond_occ_12)
            )
        else:
            raise ValueError(
                f"Condition '{cond_occ_12}' for transition {trans_name_12} not supported"
            )

        # Effects
        st2_bkd = aut.get_state_by_name(st2_name)._bkd
        #    var_value_list_12 = self.pat_to_var_value(*effects_12)
        if len(effects_st2) > 0:

            if effects_st2_format == "dict":

                def sensitive_method_st_2():
                    if st2_bkd.isActive():
                        for var, value in effects_st2.items():
                            v = self.variable(var)
                            if v.value() != value:
                                v.setValue(value)

            elif effects_st2_format == "records":

                def sensitive_method_st_2():
                    if st2_bkd.isActive():
                        for elt in effects_st2:
                            # print(
                            #     f'{elt["var"].name()} [{elt["var"].value()}] -> {elt["value"]}'
                            # )
                            if elt["var"].value() != elt["value"]:
                                elt["var"].setValue(elt["value"])

            else:
                raise ValueError(
                    f"effects_st_2_format {effects_st2_format} not supported"
                )
            # setattr(comp._bkd, method_name, sensitive_method)
            sensitive_method_name_st_2 = f"effect__{self.name()}_{name}_{trans_name_12}"
            aut._bkd.addSensitiveMethod(
                sensitive_method_name_st_2, sensitive_method_st_2
            )
            if effects_st2_format == "dict":

                for var in effects_st2.keys():
                    # getattr(self, var).addSensitiveMethod(
                    #     method_name_12, sensitive_method_12
                    # )
                    self.variable(var).addSensitiveMethod(
                        sensitive_method_name_st_2, sensitive_method_st_2
                    )
            elif effects_st2_format == "records":

                for elt in effects_st2:
                    # getattr(self, var).addSensitiveMethod(
                    #     method_name_12, sensitive_method_12
                    # )
                    elt["var"].addSensitiveMethod(
                        sensitive_method_name_st_2, sensitive_method_st_2
                    )
            else:
                raise ValueError(
                    f"effects_st_2_format {effects_st2_format} not supported"
                )

            self.addStartMethod(sensitive_method_name_st_2, sensitive_method_st_2)
            if step:
                step.addMethod(self, sensitive_method_name_st_2)

        # Jump 2 -> 1
        # -----------
        # Conditions
        if isinstance(cond_occ_21, bool) or callable(cond_occ_21):
            aut.get_transition_by_name(trans_name_21)._bkd.setCondition(cond_occ_21)

        elif isinstance(cond_occ_21, str):
            aut.get_transition_by_name(trans_name_21)._bkd.setCondition(
                self.variable(cond_occ_21)
            )
        else:
            raise ValueError(
                f"Condition '{cond_occ_21}' for transition {trans_name_21} not supported"
            )
        # Effects
        # __import__("ipdb").set_trace()

        st1_bkd = aut.get_state_by_name(st1_name)._bkd
        # var_value_list_21 = self.pat_to_var_value(*effects_21)
        if len(effects_st1) > 0:
            if effects_st1_format == "dict":

                def sensitive_method_st_1():
                    if st1_bkd.isActive():
                        for var, value in effects_st1.items():
                            v = self.variable(var)
                            if v.value() != value:
                                v.setValue(value)

            elif effects_st1_format == "records":

                def sensitive_method_st_1():
                    if st1_bkd.isActive():
                        for elt in effects_st1:
                            if elt["var"].value() != elt["value"]:
                                elt["var"].setValue(elt["value"])

            else:
                raise ValueError(
                    f"effects_st_1_format {effects_st1_format} not supported"
                )

            # def sensitive_method_st_1():
            #     if st1_bkd.isActive():
            #         # if "T2_f3_fed_control" in effects_21.keys():
            #         #     __import__("ipdb").set_trace()

            #         [
            #             # getattr(self, var).setValue(value)
            #             self.variable(var).setValue(value)
            #             for var, value in effects_st_1.items()
            #         ]

            # setattr(comp._bkd, method_name, sensitive_method)
            sensitive_method_name_st_1 = f"effect__{self.name()}_{name}_{trans_name_21}"
            aut._bkd.addSensitiveMethod(
                sensitive_method_name_st_1, sensitive_method_st_1
            )

            if effects_st1_format == "dict":

                for var in effects_st1.keys():
                    # getattr(self, var).addSensitiveMethod(
                    #     method_name_12, sensitive_method_12
                    # )
                    self.variable(var).addSensitiveMethod(
                        sensitive_method_name_st_1, sensitive_method_st_1
                    )
            elif effects_st1_format == "records":

                for elt in effects_st1:
                    # getattr(self, var).addSensitiveMethod(
                    #     method_name_12, sensitive_method_12
                    # )
                    elt["var"].addSensitiveMethod(
                        sensitive_method_name_st_1, sensitive_method_st_1
                    )
            else:
                raise ValueError(
                    f"effects_st_1_format {effects_st1_format} not supported"
                )

            # for var, value in effects_st_1.items():
            #     # getattr(self, var).addSensitiveMethod(
            #     #     method_name_21, sensitive_method_21
            #     # )
            #     # print(var, method_name_21, sensitive_method_21)
            #     self.variable(var).addSensitiveMethod(
            #         sensitive_method_name_st_1, sensitive_method_st_1
            #     )

            self.addStartMethod(sensitive_method_name_st_1, sensitive_method_st_1)

            if step:
                step.addMethod(self, sensitive_method_name_st_1)

        # Update automata dict
        # --------------------
        if pdmp_managers:
            if not isinstance(pdmp_managers, list):
                pdmp_managers = [pdmp_managers]
            for pdmp_manager in pdmp_managers:
                pdmp_manager.addWatchedTransition(
                    aut.get_transition_by_name(trans_name_12)._bkd
                )
                pdmp_manager.addWatchedTransition(
                    aut.get_transition_by_name(trans_name_21)._bkd
                )

        self.automata_d[aut.name] = aut

        return aut

    def pat_to_var_value_list(self, *pat_value_list):
        """
        Converts pattern-value pairs to variable-value pairs.

        Parameters
        ----------
        *pat_value_list : list of tuples
            List of pattern-value pairs.

        Returns
        -------
        list of tuples
            List of variable-value pairs.
        """

        variables = self.variables()

        var_value_list = []

        for pat, value in pat_value_list:
            var_list = [
                (var, value) for var in variables if re.search(pat, var.basename())
            ]
            var_value_list.extend(var_list)

        return var_value_list

    def pat_to_var_value_dict(self, **pat_value_dict):
        """
        Converts pattern-value dictionary to variable-value dictionary.

        Parameters
        ----------
        **pat_value_dict : dict
            Dictionary of pattern-value pairs where keys are regex patterns
            and values are the values to assign to matching variables.

        Returns
        -------
        dict
            Dictionary of variable-value pairs where keys are variable objects
            and values are the assigned values.
        """

        variables = self.variables()

        var_value_dict = {}

        for pat, value in pat_value_dict.items():
            var_dict = {
                var: value for var in variables if re.search(pat, var.basename())
            }
            var_value_dict.update(var_dict)

        return var_value_dict

    def get_cnct_info(self):
        """
        Returns information on object connections.

        This method retrieves connection information for all message boxes
        of the component, including connection counts and target details.

        Returns:
            dict: Dictionary containing connection information for each message box,
                  with keys being connection names and values containing:
                  - count: Number of connections
                  - targets: List of target objects with their names and connections
        """
        cnct_info = {}
        for mb in self.messageBoxes():
            cnct_name = mb.basename()
            targets = []
            for cnt_i in range(mb.cnctCount()):
                cnct_cur = mb.cnct(cnt_i)
                targets.append(
                    {
                        "obj": cnct_cur.parent().name(),
                        "cnct": cnct_cur.basename(),
                    }
                )

            cnct_info[cnct_name] = {
                "count": mb.cnctCount(),
                "targets": targets,
            }

        return cnct_info


# FailureModeBaseSpec fields with no native ObjMode2S meaning: accepted
# when they carry their BaseSpec default (the ObjFMGenericSpec wire path
# always emits defaults through ``model_dump``), rejected with a clear
# error on any explicit non-default value (never silently ignored).
# ``fm_name`` and ``failure_cond`` are FUNCTIONAL wire aliases instead
# (mode_name / occ_cond).
_MODE2S_BASESPEC_PASSTHROUGH_DEFAULTS: dict = {
    "failure_state": ("occ",),
    "repair_state": ("rep",),
    "failure_effects": (None, {}),
    "failure_effects_trans": (None, {}),
    "repair_cond": (None, True),
    "repair_effects": (None, {}),
    "repair_effects_trans": (None, {}),
    "failure_param_name": (None, [], ""),
    "repair_param_name": (None, [], ""),
    "failure_param": (None, []),
    "repair_param": (None, []),
}

# Identifier-like, regex-safe state names: they are interpolated into
# monitor masks and sequence-filter patterns.
_MODE2S_STATE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _legacy_alias(generic_name):
    """Return a property exposing ``generic_name`` under a legacy name.

    The façades keep the historical ``failure_*`` / ``repair_*`` API as
    *views* on the engine's ``occ_*`` / ``not_occ_*`` storage rather than
    as mirrored copies: a hook (or user code) writing the legacy name is
    immediately visible to the engine, and reading either name always
    yields the current value.
    """

    def getter(self):
        return getattr(self, generic_name)

    def setter(self, value):
        setattr(self, generic_name, value)

    return property(
        getter, setter, doc=f"Legacy alias of the engine's ``{generic_name}``."
    )


class ObjMode2S(FmWiringMixin, PycComponent):
    """Generic two-state mode engine (logical states ``occ`` / ``not_occ``).

    ``ObjMode2S`` is the engine behind the mode-like components: it owns
    the common-cause combinatorics (one automaton per target
    combination), the three behaviours (``internal``, ``external``,
    ``external_rep_indep``), the effect wiring (state-based level clamps
    and trans-based one-shot pulses via :class:`FmWiringMixin`), and —
    since the ObjMode2S chantier — the per-direction occurrence laws
    declared through :mod:`cod3s.pycatshoo.mode_law` specs.

    Vocabulary note (edge vs state): ``occ_law`` / ``occ_cond`` are
    properties of the EDGE entering ``occ`` (``not_occ -> occ``), while
    ``occ_effects`` is the level clamp maintained WHILE in ``occ``; the
    ``not_occ_*`` fields mirror this for the return edge / state. This
    follows the historical ``failure_*`` convention of ``ObjFM``.

    The historical classes ``ObjFM`` / ``ObjFMExp`` / ``ObjFMDelay`` /
    ``ObjFMInst`` / ``ObjEvent`` are thin backward-compatible façades
    over this engine. The engine consumes laws, conditions and defaults
    exclusively through its template hooks (below); the ``ModeLaw``
    specs are merely the *default implementation* of those hooks, so a
    façade (or a third-party subclass through a façade) can keep
    providing arbitrary backend law dicts:

    * ``_default_direction_param_names(direction)`` -> list[str]
    * ``_default_direction_params(direction)`` -> list
    * ``_is_direction_law_active(direction, params)`` -> bool
    * ``_direction_law_bkd(direction, params)`` -> backend law dict
    * ``_direction_cond(direction, target_comps, param=None)`` -> callable
    * ``_validate_trans_effects()``
    * ``_build_mode_automaton(...)`` -> PycAutomaton
    * ``_build_target_automaton(...)`` (external behaviours)

    ``direction`` is ``"occ"`` (edge ``not_occ -> occ``) or
    ``"not_occ"`` (edge ``occ -> not_occ``).

    Engine code must never reference the façade classes or the
    failure/repair vocabulary — the façade layer owns that mapping.
    ``self.fm_name`` is kept as a plain read alias of ``mode_name`` for
    duck-typed tooling (sequence discovery, wiring labels).

    ``effects_priority`` (int, optional) ranks the held effects
    (``occ_effects`` and ``not_occ_effects``) of the mode against those
    of other modes writing the same variable of the same target. Such a
    variable is written by one arbiter
    (:class:`~cod3s.pycatshoo.fm_wiring.HeldEffectArbiter`): the value of
    the active writer of highest rank applies, recomputed at every
    occurrence and every repair, and nothing is written while no writer
    is active. Construction refuses two different values at the same
    rank, and a variable held both by ranked modes and by a mode without
    ``effects_priority``. The one-shot ``*_effects_trans`` are not held
    writers. Without ``effects_priority`` the mode is wired exactly as
    before.
    """

    VALID_BEHAVIOURS = ("internal", "external", "external_rep_indep")

    #: True when the held effects are applied once per target over the
    #: covering combinations (internal behaviour, overlapping
    #: combinations), see :meth:`_shared_target_clamp_effects`. Set by
    #: the constructor before any combination is built.
    shared_target_clamps = False

    #: Automata and transitions this class builds for given constructor
    #: arguments, computed without building them (``n_targets`` in place
    #: of the target names). See :mod:`cod3s.pycatshoo.mode_footprint`.
    footprint = staticmethod(mode_footprint)

    #: Native engine instances reject unknown constructor kwargs
    #: (silent-typo hardening). Façades restore the historical
    #: passthrough by turning this off.
    _engine_strict_kwargs = True

    #: Kwargs consumed by ``PycComponent.__init__`` and therefore always
    #: legitimate.
    _PYC_COMPONENT_KWARGS = ("label", "description", "metadata")

    def __init__(
        self,
        mode_name=None,
        *,
        targets=None,
        target_name=None,
        aut_name=None,
        behaviour="internal",
        occ_state="occ",
        occ_law=None,
        occ_cond=True,
        occ_effects=None,
        occ_effects_trans=None,
        occ_param_name=None,
        occ_param=None,
        not_occ_state="not_occ",
        not_occ_law=None,
        not_occ_cond=True,
        not_occ_effects=None,
        not_occ_effects_trans=None,
        not_occ_param_name=None,
        not_occ_param=None,
        occ_parked_state=None,
        not_occ_parked_state=None,
        param_name_order_prefix="__{order}_o_{order_max}",
        trans_name_prefix="__cc_{target_comb_u}",
        trans_name_prefix_fun=None,
        drop_inactive_automata=True,
        cond_inner_logic=all,
        cond_outer_logic=any,
        step=None,
        effects_priority=None,
        fm_name=None,
        failure_cond=None,
        **kwargs,
    ):
        # ---- Wire aliases (ObjFMGenericSpec path: fm_cls(**spec_dict)) ----
        if fm_name is not None:
            if mode_name is not None and mode_name != fm_name:
                raise ValueError(
                    f"ObjMode2S: both mode_name={mode_name!r} and its wire "
                    f"alias fm_name={fm_name!r} are set — set exactly one."
                )
            mode_name = fm_name
        if not mode_name or not isinstance(mode_name, str):
            raise ValueError("ObjMode2S: mode_name must be a non-empty string.")
        if failure_cond is not None and failure_cond is not True:
            # Wire alias of occ_cond.
            if occ_cond is not True:
                raise ValueError(
                    f"Mode {mode_name!r}: both occ_cond and its wire alias "
                    f"failure_cond are set — set exactly one."
                )
            occ_cond = failure_cond

        # ---- BaseSpec compatibility table (never silently ignore) ----
        if self._engine_strict_kwargs:
            for key, accepted in _MODE2S_BASESPEC_PASSTHROUGH_DEFAULTS.items():
                if key in kwargs:
                    value = kwargs.pop(key)
                    if not any(value == acc for acc in accepted):
                        raise ValueError(
                            f"ObjMode2S {mode_name!r}: field {key!r}={value!r} "
                            f"belongs to the two-state ObjFM façade API and "
                            f"has no native meaning. Use the engine fields "
                            f"(occ_* / not_occ_*), or declare the mode with "
                            f"an ObjFM* class."
                        )
            unknown = [k for k in kwargs if k not in self._PYC_COMPONENT_KWARGS]
            if unknown:
                raise TypeError(
                    f"ObjMode2S got unexpected keyword argument(s) "
                    f"{sorted(unknown)}. Known extra kwargs: "
                    f"{list(self._PYC_COMPONENT_KWARGS)}. A typo here would "
                    f"otherwise silently build a wrong model."
                )

        # ---- State-name validation (mask / pattern safety) ----
        for label, st in (
            ("occ_state", occ_state),
            ("not_occ_state", not_occ_state),
            ("occ_parked_state", occ_parked_state),
            ("not_occ_parked_state", not_occ_parked_state),
        ):
            if st is None and label.endswith("parked_state"):
                continue
            if not isinstance(st, str) or not _MODE2S_STATE_NAME_RE.match(st):
                raise ValueError(
                    f"Mode {mode_name!r}: {label}={st!r} is not a valid state "
                    f"name (identifier-like, regex-safe names only — they are "
                    f"interpolated into monitor masks and filter patterns)."
                )
        if occ_state == not_occ_state:
            raise ValueError(
                f"Mode {mode_name!r}: occ_state and not_occ_state must be "
                f"distinct, both are {occ_state!r}."
            )

        # ``targets=None`` activates the SELF-HOSTED mode: one automaton
        # on the component itself, no CC machinery, no behaviour
        # machinery, no parameter variables (zero-overhead contract —
        # the ObjEvent substrate). ``targets=[]`` keeps the historical
        # silent no-op of the ObjFM façade.
        self._self_hosted = targets is None

        if effects_priority is not None:
            self._validate_effects_priority(mode_name, effects_priority, step)

        # Normalise mutable-default sentinels.
        if targets is None:
            targets = []
        if occ_effects is None:
            occ_effects = {}
        if occ_effects_trans is None:
            occ_effects_trans = {}
        if occ_param_name is None:
            occ_param_name = []
        if occ_param is None:
            occ_param = []
        if not_occ_effects is None:
            not_occ_effects = {}
        if not_occ_effects_trans is None:
            not_occ_effects_trans = {}
        if not_occ_param_name is None:
            not_occ_param_name = []
        if not_occ_param is None:
            not_occ_param = []

        self.mode_name = mode_name
        # Plain read alias for duck-typed tooling (sequence discovery,
        # FmWiringMixin labels). Documented legacy alias — do not use in
        # engine logic.
        self.fm_name = mode_name
        self.targets = [targets] if isinstance(targets, str) else targets
        if target_name is None and len(self.targets) == 1:
            target_name = self.targets[0]
        self.target_name = target_name or self._factorize_target_names(targets)

        if self._self_hosted:
            # Self-hosted modes are named directly (no target prefix).
            comp_name = self.mode_name
        else:
            comp_name = f"{self.target_name}__{self.mode_name}"

        super().__init__(comp_name, **kwargs)
        self.effects_priority = effects_priority

        order_max = len(self.targets)

        if behaviour not in self.VALID_BEHAVIOURS:
            raise ValueError(
                f"behaviour must be one of {self.VALID_BEHAVIOURS}, got '{behaviour}'"
            )
        self.behaviour = behaviour

        # Per-direction law specs (ModeLaw | dict | None). None = the
        # law is provided by the template hooks (façade / subclass).
        self.occ_law = (
            parse_mode_law(occ_law, what="occ_law") if occ_law is not None else None
        )
        self.not_occ_law = (
            parse_mode_law(not_occ_law, what="not_occ_law")
            if not_occ_law is not None
            else None
        )

        # Create control variables for external behaviours
        self.ctrl_vars = {}
        if self.behaviour in ("external", "external_rep_indep"):
            for target_name_cur in self.targets:
                ctrl_var_name = f"ctrl_{self.mode_name}_{target_name_cur}"
                ctrl_var = self.addVariable(ctrl_var_name, pyc.TVarType.t_bool, False)
                self.ctrl_vars[target_name_cur] = ctrl_var

        self.occ_cond = copy.deepcopy(occ_cond)
        self.not_occ_cond = copy.deepcopy(not_occ_cond)

        self.occ_state = occ_state
        self.not_occ_state = not_occ_state
        #: Parked micro-state BASE names per inst direction (the CC
        #: suffix is appended per combination). ``occ_parked_state``
        #: parks failed draws of the occ edge (it lives beside the
        #: armed ``not_occ`` state); symmetrically for the return edge.
        self.occ_parked_state = occ_parked_state
        self.not_occ_parked_state = not_occ_parked_state
        #: Explicit inactive CC orders per direction ((direction, order)),
        #: recorded from ``None`` vector entries at variable-build time
        #: (1.14.4). Consulted by the drop gate ahead of the law's own
        #: activity rule.
        self._inactive_orders: set = set()
        #: How each inst draw was built, keyed by the name of the
        #: parameter variable it reads: ``"certain"`` (probability 1,
        #: single branch) or ``"random"`` (two branches). The structure
        #: is decided at construction, so a runtime override that
        #: crosses probability 1 cannot be honoured; the study runner
        #: reads this map to refuse it by name (1.17.1).
        self._inst_draw_kind: dict = {}

        # Native inst guards (law-spec-driven; façade routing keeps its
        # own historical rules through the hook overrides). inst x
        # external/external_rep_indep is allowed since 1.14.1: the
        # external machinery composes before the inst routing, exactly
        # as the ObjFMInst façade has always exercised it (draws are
        # independent per combination automaton on a shared front).
        if isinstance(self.not_occ_law, ModeLawInst) and len(self.targets) > 1:
            raise ValueError(
                f"Mode {mode_name!r}: inst on the return direction "
                f"(not_occ_law) is not supported with CC order > 1 "
                f"(len(targets)={len(self.targets)}) — locked decision, "
                f"liftable later."
            )
        if isinstance(self.occ_law, ModeLawInst) and isinstance(
            self.not_occ_law, ModeLawInst
        ):
            # Certain-livelock guard: a same-instant occ/not_occ
            # ping-pong continues with probability p_occ * p_ret per
            # cycle — it terminates almost surely unless BOTH are 1.
            occ_probs = self.occ_law.values()
            ret_probs = self.not_occ_law.values()
            pairs_both_one = any(
                p1 == 1 and p2 == 1 for p1, p2 in zip(occ_probs, ret_probs)
            )
            if pairs_both_one:
                if occ_cond is True and not_occ_cond is True:
                    raise ValueError(
                        f"Mode {mode_name!r}: inst/inst with prob 1 on both "
                        f"directions and trivially-true conditions is a "
                        f"certain same-instant livelock."
                    )
                warnings.warn(
                    f"Mode {mode_name!r}: inst/inst with prob 1 on both "
                    f"directions — termination then relies entirely on the "
                    f"conditions; a runtime state where both hold yields a "
                    f"same-instant livelock (stepForward hang).",
                    stacklevel=2,
                )

        if isinstance(step, str):
            step_name = step
            step = self.system().step(step_name)
            if step is None:
                raise ValueError(f"Step {step_name} does not exist in this system")
        self.step = step

        self.cond_inner_logic = cond_inner_logic
        self.cond_outer_logic = cond_outer_logic

        # Sequence-monitoring masks of the inst machinery, re-applied by
        # the study runner after ``monitorTransition`` (duck-typed hook).
        self._monitor_masks = []

        self.var_params = {}
        self.occ_effects = copy.deepcopy(occ_effects)
        self.not_occ_effects = copy.deepcopy(not_occ_effects)
        # Trans-based effects (mode="trans_based"): applied once at the
        # instant the occ / not_occ transition fires, via a
        # transition-edge sensitive method (see
        # ``_wire_transition_effects``), unlike the state-clamped
        # ``occ_effects`` / ``not_occ_effects``.
        self.occ_effects_trans = copy.deepcopy(occ_effects_trans)
        self.not_occ_effects_trans = copy.deepcopy(not_occ_effects_trans)
        self._validate_trans_effects()

        # Silent-failure hardening: resolve every effect against every
        # target BEFORE creating any variable or automaton, so a typo on
        # one target fails cleanly instead of leaving a half-built mode.
        self._dry_run_resolve_effects()
        # Held writers of each target variable, recorded (and their
        # conflicts refused) before anything is built.
        self._arbiter_entries = self._declare_held_writers()

        if self._self_hosted:
            self.occ_param_name = []
            self.not_occ_param_name = []
            self.occ_param = []
            self.not_occ_param = []
            self.param_name_order_prefix = param_name_order_prefix
            self.trans_name_prefix = trans_name_prefix
            self.trans_name_prefix_fun = trans_name_prefix_fun
            self.not_occ_var_params_order1 = None
            self.target_impacting_automata = {}
            self._validate_self_hosted(
                aut_name,
                occ_param_name,
                occ_param,
                not_occ_param_name,
                not_occ_param,
            )
            self._build_self_automaton(aut_name or self.mode_name)
            return

        if aut_name is not None:
            raise ValueError(
                f"Mode {mode_name!r}: aut_name is only meaningful in "
                f"self-hosted mode (targets=None); targeted modes name "
                f"their automata after mode_name + the CC suffix."
            )

        self.occ_param_name = (
            [occ_param_name]
            if isinstance(occ_param_name, str)
            else copy.deepcopy(occ_param_name)
        )
        self.occ_param_name = self._default_direction_param_names("occ")

        self.not_occ_param_name = (
            [not_occ_param_name]
            if isinstance(not_occ_param_name, str)
            else copy.deepcopy(not_occ_param_name)
        )
        self.not_occ_param_name = self._default_direction_param_names("not_occ")

        self.param_name_order_prefix = param_name_order_prefix
        self.trans_name_prefix = trans_name_prefix
        self.trans_name_prefix_fun = trans_name_prefix_fun

        self.occ_param = (
            [occ_param] if not isinstance(occ_param, list) else copy.deepcopy(occ_param)
        )
        occ_param_diff = len(self.targets) - len(self.occ_param)
        if occ_param_diff > 0:
            self.occ_param = self._default_direction_params("occ")
        elif occ_param_diff < 0:
            raise ValueError(
                f"Mode of order {order_max} but you provide "
                f"{len(self.occ_param)} occ (failure) parameters: {self.occ_param}"
            )

        self.not_occ_param = (
            [not_occ_param]
            if not isinstance(not_occ_param, list)
            else copy.deepcopy(not_occ_param)
        )
        not_occ_param_diff = len(self.targets) - len(self.not_occ_param)
        if not_occ_param_diff > 0:
            self.not_occ_param = self._default_direction_params("not_occ")
        elif not_occ_param_diff < 0:
            raise ValueError(
                f"Mode of order {order_max} but you provide "
                f"{len(self.not_occ_param)} not_occ (repair) parameters: "
                f"{self.not_occ_param}"
            )

        # Store order 1 return-direction params for external_rep_indep
        self.not_occ_var_params_order1 = None

        # Track impacting automata for each target in external modes
        self.target_impacting_automata = {t: [] for t in self.targets}

        # Two passes over the CC orders. The first creates every parameter
        # variable and decides which orders keep their combination
        # automata; the second builds them. The effects of a mode whose
        # combinations overlap on a target are validated in between
        # (``_validate_shared_target_effects``), from the orders really
        # kept, before any automaton exists (cod3s#4, cod3s#9).
        kept_orders = []
        for order in range(1, order_max + 1):

            occ_var_params_cur = self._build_order_param_variables(
                "occ", order, order_max
            )
            not_occ_var_params_cur = self._build_order_param_variables(
                "not_occ", order, order_max
            )

            # Store order 1 params
            if order == 1:
                self.not_occ_var_params_order1 = not_occ_var_params_cur

            occ_none = ("occ", order) in self._inactive_orders
            not_occ_none = ("not_occ", order) in self._inactive_orders

            def _dir_inactive(direction, params, marked):
                return marked or not self._is_direction_law_active(direction, params)

            # An explicit None on exactly ONE direction of a combination that
            # would still be built is a silent-wrong-model channel (the None
            # direction would run at value 0 — for delay: IMMEDIATE). Refuse.
            # Only evaluated when a marker exists: the façade path never sets
            # markers, preserving the historical LAZY hook evaluation order
            # (is_occ_law_repair_active is not called when occ is active —
            # pinned by test_objfm_subclass_compat).
            if occ_none != not_occ_none and not (
                _dir_inactive("occ", occ_var_params_cur, occ_none)
                and _dir_inactive("not_occ", not_occ_var_params_cur, not_occ_none)
            ):
                raise ValueError(
                    f"Mode {self.mode_name!r}: CC order {order} marks exactly one "
                    f"direction inactive (None) while the other is active — mark "
                    f"both directions None for an undeclared order, or give both "
                    f"a value."
                )
            if (
                drop_inactive_automata
                and _dir_inactive("occ", occ_var_params_cur, occ_none)
                and _dir_inactive("not_occ", not_occ_var_params_cur, not_occ_none)
            ):
                continue
            kept_orders.append((order, occ_var_params_cur, not_occ_var_params_cur))

        kept_order_ids = [order for order, _, _ in kept_orders]
        self._validate_shared_target_effects(kept_order_ids, order_max)
        # Internal mode whose combinations overlap on a target: the held
        # effects are applied once per target over the combinations
        # covering it (``_wire_shared_target_clamp``), not by each
        # combination (cod3s#4, cod3s#10). Set before any combination is
        # built, so the build hooks can read it.
        self.shared_target_clamps = (
            self._writers_per_target(kept_order_ids, order_max) > 1
        )
        shared_clamps = self.shared_target_clamps
        # Ranked held effects go to the per-variable arbiters, never to
        # the combination automata nor to the target mirrors.
        arbitrated = self.effects_priority is not None
        # (automaton, occ state) pairs of the combinations covering each
        # target, for the shared clamps.
        covering_automata: dict[str, list[tuple]] = {t: [] for t in self.targets}
        # (automaton, logical occ states) of the combinations covering
        # each target, for the arbiters (internal behaviour).
        arbitrated_covering: dict[str, list[tuple]] = {t: [] for t in self.targets}

        for order, occ_var_params_cur, not_occ_var_params_cur in kept_orders:

            for target_set_idx in itertools.combinations(range(order_max), order):

                # Prepare effects based on behaviour.
                # external: level (state) effects on the target are handled by
                #   the centralized ctrl_var sensitive method below (the mode's
                #   own transitions carry no direct level effects on ctrl_vars).
                # external_rep_indep: trigger model (mode.occ sets ctrl=True
                #   directly on the transition; mode.not_occ does NOT touch
                #   ctrl, the target owns the reset on its own return
                #   transition).
                # In both external behaviours the trans-based one-shot effects
                #   are NOT wired on the mode automaton: they go on each
                #   target's mirror automaton (``_wire_target_transition_effects``,
                #   after the mirrors are built), so a pulse fires when the
                #   target actually changes state (cod3s#8).
                occ_effects_trans_cur = []
                not_occ_effects_trans_cur = []
                if self.behaviour == "external":
                    occ_effects_cur = []
                    not_occ_effects_cur = []
                elif self.behaviour == "external_rep_indep":
                    occ_effects_cur = [
                        {"var": self.ctrl_vars[self.targets[idx]], "value": True}
                        for idx in target_set_idx
                    ]
                    not_occ_effects_cur = []
                elif shared_clamps or arbitrated:
                    # internal, overlapping combinations or ranked effects:
                    # held effects wired per target after the loop, none
                    # on the combinations.
                    occ_effects_cur = []
                    not_occ_effects_cur = []
                else:  # internal behaviour, one combination per target
                    occ_effects_cur = []
                    for var, value in self.occ_effects.items():
                        for target_idx in target_set_idx:
                            comp_cur = self.system().component(self.targets[target_idx])

                            if hasattr(comp_cur, var):
                                comp_var = getattr(comp_cur, var)
                            elif var in [v.basename() for v in comp_cur.variables()]:
                                comp_var = comp_cur.variable(var)
                            else:
                                raise ValueError(
                                    f"Component {repr(comp_cur)} has no attribute nor variable named {var}"
                                )
                            occ_effects_cur.append({"var": comp_var, "value": value})

                    not_occ_effects_cur = []
                    for var, value in self.not_occ_effects.items():
                        for target_idx in target_set_idx:
                            comp_cur = self.system().component(self.targets[target_idx])

                            if hasattr(comp_cur, var):
                                comp_var = getattr(comp_cur, var)
                            elif var in [v.basename() for v in comp_cur.variables()]:
                                comp_var = comp_cur.variable(var)
                            else:
                                raise ValueError(
                                    f"Component {repr(comp_cur)} has no attribute nor variable named {var}"
                                )
                            not_occ_effects_cur.append(
                                {"var": comp_var, "value": value}
                            )

                # Trans-based (one-shot edge) effects, internal only: resolved
                # against the targets (var_name -> target variable) and wired
                # on the mode's occ / not_occ transition edge by
                # ``_wire_transition_effects`` rather than on the state. The
                # external behaviours wire them on the target mirrors below.
                trans_target_idx = (
                    target_set_idx if self.behaviour == "internal" else ()
                )
                for target_idx in trans_target_idx:
                    comp_cur = self.system().component(self.targets[target_idx])
                    occ_effects_trans_cur += self._resolve_target_effects(
                        comp_cur,
                        self.targets[target_idx],
                        self.occ_effects_trans,
                        kind="failure_effects_trans",
                    )
                    not_occ_effects_trans_cur += self._resolve_target_effects(
                        comp_cur,
                        self.targets[target_idx],
                        self.not_occ_effects_trans,
                        kind="repair_effects_trans",
                    )

                occ_state_name_cur = self.occ_state
                not_occ_state_name_cur = self.not_occ_state
                aut_name_cur = self.mode_name
                cc_suffix_cur = ""
                if order_max > 1:
                    cc_suffix_cur = cc_comb_suffix(
                        target_set_idx,
                        order_max,
                        trans_name_prefix=self.trans_name_prefix,
                        trans_name_prefix_fun=self.trans_name_prefix_fun,
                    )
                    aut_name_cur += cc_suffix_cur
                    occ_state_name_cur += cc_suffix_cur
                    not_occ_state_name_cur += cc_suffix_cur

                target_comps_cur = [
                    self.system().component(self.targets[idx]) for idx in target_set_idx
                ]

                occ_cond_cur = self._direction_cond(
                    "occ", target_comps=target_comps_cur, param=occ_var_params_cur
                )
                not_occ_cond_cur = self._direction_cond(
                    "not_occ",
                    target_comps=target_comps_cur,
                    param=not_occ_var_params_cur,
                )

                if self.behaviour in ("external", "external_rep_indep"):

                    def make_external_cond(
                        base_cond, targets, mode_name, required_state_name
                    ):
                        def cond():
                            # Check base condition
                            if not base_cond():
                                return False
                            # Check all targets are in required state
                            for t in targets:
                                if mode_name not in t.automata_d:
                                    return False
                                st = t.automata_d[mode_name].get_state_by_name(
                                    required_state_name
                                )
                                if not st._bkd.isActive():
                                    return False
                            return True

                        return cond

                    # Occ edge: targets must be in the not_occ (resting)
                    # state. The target automaton's state is name-prefixed
                    # since the multi-mode-per-target fix; mirror that here.
                    occ_cond_cur = make_external_cond(
                        occ_cond_cur,
                        target_comps_cur,
                        self.mode_name,
                        f"{self.mode_name}__{self.not_occ_state}",
                    )

                    if self.behaviour == "external":
                        # Return edge: targets must be in the occ state.
                        not_occ_cond_cur = make_external_cond(
                            not_occ_cond_cur,
                            target_comps_cur,
                            self.mode_name,
                            f"{self.mode_name}__{self.occ_state}",
                        )
                    # external_rep_indep: the mode's return edge is
                    # unconditional (trigger model — instantaneous
                    # delay(0), see the law override below).
                    else:
                        not_occ_cond_cur = _always_true

                # Inst routing happens HERE, at engine level, before any
                # legacy delegation: a direction carrying an inst law
                # takes the armed/parked draw machinery; timed
                # directions never build any `_star` state or re-arm
                # transition.
                inst_occ = self._direction_is_inst("occ")
                inst_not_occ = self._direction_is_inst("not_occ")

                # Mode return law: instantaneous in external_rep_indep
                # (trigger — the mode emits a one-shot signal then resets).
                if self.behaviour == "external_rep_indep":
                    mode_return_law = {"cls": "delay", "time": 0}
                elif inst_not_occ:
                    mode_return_law = None  # built as a draw, not a law dict
                else:
                    mode_return_law = self._direction_law_bkd(
                        "not_occ", not_occ_var_params_cur
                    )

                if inst_occ or inst_not_occ:
                    # Forwarded only when non-empty, so an override of
                    # this hook with the pre-1.21 signature keeps working
                    # as long as it never opts into trans effects.
                    inst_trans_kwargs = (
                        {
                            "occ_effects_trans": occ_effects_trans_cur,
                            "not_occ_effects_trans": not_occ_effects_trans_cur,
                        }
                        if (occ_effects_trans_cur or not_occ_effects_trans_cur)
                        else {}
                    )
                    aut = self._build_inst_mode_automaton(
                        aut_name=aut_name_cur,
                        not_occ_state_name=not_occ_state_name_cur,
                        occ_state_name=occ_state_name_cur,
                        occ_cond=occ_cond_cur,
                        not_occ_cond=not_occ_cond_cur,
                        occ_var_params=occ_var_params_cur,
                        not_occ_var_params=not_occ_var_params_cur,
                        occ_effects=occ_effects_cur,
                        not_occ_effects=not_occ_effects_cur,
                        not_occ_law=mode_return_law,
                        inst_occ=inst_occ,
                        inst_not_occ=inst_not_occ,
                        cc_suffix=cc_suffix_cur,
                        **inst_trans_kwargs,
                    )
                else:
                    aut = self._build_mode_automaton(
                        aut_name=aut_name_cur,
                        not_occ_state_name=not_occ_state_name_cur,
                        occ_state_name=occ_state_name_cur,
                        occ_cond=occ_cond_cur,
                        not_occ_cond=not_occ_cond_cur,
                        occ_var_params=occ_var_params_cur,
                        not_occ_var_params=not_occ_var_params_cur,
                        occ_effects=occ_effects_cur,
                        not_occ_effects=not_occ_effects_cur,
                        not_occ_law=mode_return_law,
                        occ_effects_trans=occ_effects_trans_cur,
                        not_occ_effects_trans=not_occ_effects_trans_cur,
                    )

                if arbitrated and self.behaviour == "internal":
                    # Logically in occ: the occ state, and the parked
                    # micro-state of a failed inst return draw.
                    occ_logical = [occ_state_name_cur]
                    parked = f"{self._parked_state_name('not_occ')}{cc_suffix_cur}"
                    if parked in {st.name for st in aut.states}:
                        occ_logical.append(parked)
                    for idx in target_set_idx:
                        arbitrated_covering[self.targets[idx]].append(
                            (aut, occ_logical)
                        )
                elif shared_clamps:
                    for idx in target_set_idx:
                        covering_automata[self.targets[idx]].append(
                            (aut, occ_state_name_cur)
                        )

                # Record impacting automata for centralized control
                if self.behaviour in ("external", "external_rep_indep"):
                    for idx in target_set_idx:
                        impacted_target = self.targets[idx]
                        self.target_impacting_automata[impacted_target].append(
                            (aut, occ_state_name_cur)
                        )

        if arbitrated and self.behaviour == "internal":
            for target_name_cur, covering in arbitrated_covering.items():
                self._bind_arbiter_entries(target_name_cur, covering)
        elif shared_clamps:
            for target_name_cur, covering in covering_automata.items():
                self._wire_shared_target_clamp(target_name_cur, covering)

        # Centralized ctrl_var management for `external` only.
        # `external_rep_indep` does NOT use this: mode.occ sets ctrl=True via
        # a direct effect on the transition (trigger model), and target.rep
        # clears it via the target automaton's own return effect.
        # Re-introducing the OR-based sensitive method here would reset
        # ctrl_var as soon as the mode triggers back, breaking the model.
        if self.behaviour == "external":
            for (
                ctrl_target_name,
                impacting_info,
            ) in self.target_impacting_automata.items():
                ctrl_var = self.ctrl_vars[ctrl_target_name]

                def make_ctrl_method(cv, info_list):
                    def ctrl_method():
                        should_be_failed = any(
                            a.get_state_by_name(st_name)._bkd.isActive()
                            for a, st_name in info_list
                        )
                        if cv.value() != should_be_failed:
                            cv.setValue(should_be_failed)

                    return ctrl_method

                method = make_ctrl_method(ctrl_var, impacting_info)
                method_name = f"ctrl_sync__{self.name()}_{ctrl_target_name}"

                for aut, _ in impacting_info:
                    aut._bkd.addSensitiveMethod(method_name, method)

                self.addStartMethod(method_name, method)

        # In external_rep_indep, the target's self-return uses the order-1
        # return law. If that law is inactive the targets would never
        # return — which is almost certainly a config mistake. Raise a
        # clear error rather than silently produce a one-shot model.
        if self.behaviour == "external_rep_indep":
            if self.not_occ_var_params_order1 is None or not (
                self._is_direction_law_active("not_occ", self.not_occ_var_params_order1)
            ):
                raise ValueError(
                    f"behaviour='external_rep_indep' requires the order-1 "
                    f"return (repair) law to be active for mode "
                    f"'{self.mode_name}'. Provide a non-zero order-1 "
                    f"parameter (repair_param / not_occ_param)."
                )

        # Create automata in target components for external behaviours
        if self.behaviour in ("external", "external_rep_indep"):
            for target_name_cur in self.targets:
                # Create fresh dict each time to avoid mutation issues
                if self.behaviour == "external":
                    target_return_law = {"cls": "delay", "time": 0}
                else:  # external_rep_indep
                    target_return_law = self._direction_law_bkd(
                        "not_occ", self.not_occ_var_params_order1
                    )

                self._build_target_automaton(
                    target_name_cur,
                    target_return_law,
                    occ_effects={} if arbitrated else self.occ_effects,
                    not_occ_effects={} if arbitrated else self.not_occ_effects,
                )
                self._wire_target_transition_effects(target_name_cur)
                if arbitrated:
                    mirror = (
                        self.system()
                        .component(target_name_cur)
                        .automata_d[self.mode_name]
                    )
                    self._bind_arbiter_entries(
                        target_name_cur,
                        [(mirror, [f"{self.mode_name}__{self.occ_state}"])],
                    )

    # ------------------------------------------------------------------
    # Template hooks — native (law-spec-driven) default implementations.
    # The façades override these to delegate to the historical
    # failure/repair-named hooks.
    # ------------------------------------------------------------------

    def _validate_self_hosted(
        self, aut_name, occ_param_name, occ_param, not_occ_param_name, not_occ_param
    ):
        """Self-hosted validation matrix — reject, never silently ignore.

        The self-hosted mode is the zero-overhead ObjEvent substrate:
        no behaviour machinery, no parameter variables, no effects, and
        laws baked as literals. Every targeted-mode option that has no
        meaning here raises a clear error.
        """
        label = f"Self-hosted mode {self.mode_name!r}"
        if self.behaviour != "internal":
            raise ValueError(
                f"{label}: behaviour={self.behaviour!r} is not supported "
                f"(no targets to synchronise — self-hosted modes are "
                f"structurally internal)."
            )
        if occ_param_name or occ_param or not_occ_param_name or not_occ_param:
            raise ValueError(
                f"{label}: parameter variables (occ_param / occ_param_name "
                f"/ not_occ_*) are not supported — laws are baked as "
                f"literals (zero-overhead contract)."
            )
        if (
            self.occ_effects
            or self.not_occ_effects
            or self.occ_effects_trans
            or self.not_occ_effects_trans
        ):
            raise ValueError(
                f"{label}: effects are not supported (no targets to apply "
                f"them to) — deferred."
            )
        if self.trans_name_prefix_fun is not None:
            raise ValueError(
                f"{label}: trans_name_prefix_fun has no meaning without CC "
                f"combinations."
            )
        for direction in ("occ", "not_occ"):
            law = self._require_direction_law(direction)
            if isinstance(law, ModeLawInst):
                raise ValueError(
                    f"{label}: inst laws are not supported in self-hosted "
                    f"mode — deferred."
                )
            if len(law.values()) != 1:
                raise ValueError(
                    f"{label}: per-order law vectors have no meaning "
                    f"without CC combinations (scalar expected)."
                )
            cond = self.occ_cond if direction == "occ" else self.not_occ_cond
            if not (isinstance(cond, bool) or callable(cond)):
                raise ValueError(
                    f"{label}: structured condition trees are not supported "
                    f"natively in self-hosted mode — compile the condition "
                    f"to a callable (the ObjEvent façade does this)."
                )
        if aut_name is not None and not _MODE2S_STATE_NAME_RE.match(aut_name):
            raise ValueError(
                f"{label}: aut_name={aut_name!r} is not a valid automaton "
                f"name (identifier-like names only)."
            )

    def _build_self_automaton(self, aut_name):
        """Build the single two-state automaton of a self-hosted mode.

        Zero-overhead contract (pinned by the ObjEvent characterization
        suite): no parameter variables, no sensitive / start method
        registrations — the laws carry literal values and there are no
        effects. Transitions are named after their destination state
        (``trans_name_12_fmt="{st2}"`` / ``"{st1}"``), the frozen
        grammar the sequence filters rely on.
        """
        occ_law = self._require_direction_law("occ")
        not_occ_law = self._require_direction_law("not_occ")
        self.add_aut2st(
            name=aut_name,
            st1=self.not_occ_state,
            st2=self.occ_state,
            init_st2=False,
            trans_name_12_fmt="{st2}",
            cond_occ_12=self._direction_cond("occ", target_comps=[]),
            occ_law_12=occ_law.to_bkd_law(occ_law.values()[0]),
            occ_interruptible_12=True,
            trans_name_21_fmt="{st1}",
            cond_occ_21=self._direction_cond("not_occ", target_comps=[]),
            occ_law_21=not_occ_law.to_bkd_law(not_occ_law.values()[0]),
            occ_interruptible_21=True,
        )

    def _build_order_param_variables(self, direction, order, order_max):
        """Create the ``t_double`` parameter variables of ``direction``
        for one CC ``order`` and return them as ``{base_name: variable}``.

        Variables are created for every order — including orders whose
        automata are later dropped by ``drop_inactive_automata`` — so
        study indicators can always reference them.
        """
        param_names = (
            self.occ_param_name if direction == "occ" else self.not_occ_param_name
        )
        param_cur = (
            self.occ_param[order - 1]
            if direction == "occ"
            else self.not_occ_param[order - 1]
        )
        if not isinstance(param_cur, tuple):
            param_cur = (param_cur,)

        var_params_cur = {}
        for param_name_cur, param_value in zip(param_names, param_cur):
            param_var_name = order_param_name(
                param_name_cur,
                order,
                order_max,
                fmt=self.param_name_order_prefix,
            )
            # ``None`` = explicit inactive-order marker (1.14.4): the
            # variable still exists (indicators may reference it) at 0.0,
            # and the order is recorded so the drop gate skips the
            # combination automata regardless of the law's activity rule
            # (a delay 0 is IMMEDIATE, never an implicit inactive).
            if param_value is None:
                self._inactive_orders.add((direction, order))
                param_value = 0.0
            var_param = self.addVariable(
                param_var_name, pyc.TVarType.t_double, param_value
            )
            var_params_cur.update({param_name_cur: var_param})
        return var_params_cur

    def _dry_run_resolve_effects(self):
        """Resolve all effect dicts against all targets (build nothing).

        Runs before any variable/automaton creation. Reuses the exact
        historical resolution code paths so the error messages stay
        identical — only earlier.
        """
        for tgt in self.targets:
            try:
                comp_cur = self.system().component(tgt)
            except Exception as exc:
                comp_cur = None
                cause = exc
            else:
                cause = None
            if comp_cur is None:
                raise ValueError(
                    f"Mode '{self.mode_name}': target component {tgt!r} not "
                    f"found in the system. Create the targets before the mode."
                ) from cause
            if self.behaviour == "internal":
                for effects in (self.occ_effects, self.not_occ_effects):
                    for var in effects:
                        if not (
                            hasattr(comp_cur, var)
                            or var in [v.basename() for v in comp_cur.variables()]
                        ):
                            raise ValueError(
                                f"Component {repr(comp_cur)} has no attribute nor variable named {var}"
                            )
            else:
                self._resolve_target_effects(
                    comp_cur, tgt, self.occ_effects, kind="failure_effects"
                )
                self._resolve_target_effects(
                    comp_cur, tgt, self.not_occ_effects, kind="repair_effects"
                )
            self._resolve_target_effects(
                comp_cur, tgt, self.occ_effects_trans, kind="failure_effects_trans"
            )
            self._resolve_target_effects(
                comp_cur, tgt, self.not_occ_effects_trans, kind="repair_effects_trans"
            )

    def _direction_law(self, direction):
        """Return the law spec of ``direction`` (may be None)."""
        return self.occ_law if direction == "occ" else self.not_occ_law

    def _require_direction_law(self, direction):
        law = self._direction_law(direction)
        if law is None:
            raise ValueError(
                f"Mode '{self.mode_name}': no "
                f"{'occ_law' if direction == 'occ' else 'not_occ_law'} "
                f"provided (and no subclass hook supplies one). Declare the "
                f"law with a ModeLaw spec, e.g. {{'cls': 'exp', 'rate': ...}}."
            )
        return law

    def _default_direction_param_names(self, direction):
        """Return the parameter variable base names of ``direction``.

        Called right after the user-provided names are normalised; the
        return value is assigned back. Native default: keep the provided
        names, or derive ``occ_<field>`` / ``not_occ_<field>`` from the
        law spec when none were provided.
        """
        current = self.occ_param_name if direction == "occ" else self.not_occ_param_name
        if current:
            return current
        law = self._direction_law(direction)
        if law is not None:
            return [f"{direction}_{field}" for field in law.param_fields]
        return current

    def _default_direction_params(self, direction):
        """Return the per-order parameter values of ``direction``.

        Called only when fewer values than targets were provided
        (mirrors the historical padding hook call sites). Native rule:
        strict — the values come from the law spec vector, a scalar
        being only meaningful for a single-target mode; anything else
        must be explicit (no silent padding).
        """
        current = self.occ_param if direction == "occ" else self.not_occ_param
        law = self._direction_law(direction)
        order_max = len(self.targets)
        # ``not current`` (emptiness), NOT ``not any(current)``: an
        # explicitly provided vector of zeros is a deliberate "inactive
        # order" declaration, never an absent one — substituting the law
        # values there would be exactly the silent padding this engine
        # refuses.
        if law is not None and not current:
            values = law.values()
            if len(values) == order_max:
                return values
            if len(values) == 1 and order_max >= 1:
                if order_max == 1:
                    return values
                raise ValueError(
                    f"Mode '{self.mode_name}': "
                    f"{'occ_law' if direction == 'occ' else 'not_occ_law'} "
                    f"provides a scalar parameter but the mode has "
                    f"{order_max} targets. Provide the full per-order "
                    f"vector (explicit 0 for inactive orders — no silent "
                    f"padding)."
                )
            raise ValueError(
                f"Mode '{self.mode_name}': "
                f"{'occ_law' if direction == 'occ' else 'not_occ_law'} "
                f"vector has {len(values)} entries but the mode has "
                f"{order_max} targets (strict length, no silent padding)."
            )
        raise ValueError(
            f"Mode '{self.mode_name}': {len(current)} {direction} "
            f"parameter(s) provided for {order_max} targets (strict "
            f"length, no silent padding). Provide the full per-order "
            f"vector — explicit 0 for inactive orders — or omit "
            f"{direction}_param entirely to derive it from "
            f"{direction}_law."
        )

    def _is_direction_law_active(self, direction, params):
        """Whether the ``direction`` law is active for one CC order.

        ``params`` is the ``{base_name: variable}`` dict of that order.
        Native rule: delegate to the law spec (exp active iff rate > 0;
        delay and inst always active). Without a law spec: active.
        """
        law = self._direction_law(direction)
        if law is None:
            return True
        param_names = (
            self.occ_param_name if direction == "occ" else self.not_occ_param_name
        )
        if not param_names:
            return True
        return law.is_active_value(params[param_names[0]].value())

    def _direction_law_bkd(self, direction, params):
        """Return the backend law dict of ``direction`` for one order.

        A multi-parameter law (uniform) receives its variables as a tuple,
        in ``param_fields`` order.
        """
        law = self._require_direction_law(direction)
        param_names = (
            self.occ_param_name if direction == "occ" else self.not_occ_param_name
        )
        if len(law.param_fields) > 1:
            return law.to_bkd_law(
                tuple(params[name] for name in param_names[: len(law.param_fields)])
            )
        return law.to_bkd_law(params[param_names[0]])

    def _direction_cond(self, direction, target_comps, param=None, **kwrds):
        """Compile the ``direction`` condition into a zero-arg callable.

        Native semantics (shared by both directions — historically
        duplicated in ``get_failure_cond`` / ``get_repair_cond``):
        structured trees are resolved per target and ANDed across
        targets; callables pass through; other values are truthy
        constants.

        When the direction carries an ``exp`` law spec and ``param``
        holds the per-order variables, the compiled guard is composed
        with the LATE-BOUND law activity (``rate > 0``) — the exact
        mirror of ``ObjFMExp.get_failure_cond`` / ``get_repair_cond``
        (``param[...].bValue() and cond``). Without it, a zero-rate
        direction stays scheduled and draws exp(0) = +inf, consuming
        one RNG sample the façade never consumes: every subsequent
        draw of the SYSTEM shifts, silently breaking seeded façade ≡
        native parity (found by the cod3s-platform emission-parity
        validation on a real study, 2026-07-28). ``delay``/``inst``
        laws are always-active (``is_active_value``) and stay ungated,
        matching ObjFMDelay/ObjFMInst.
        """
        base_cond = self._compile_direction_cond(direction, target_comps)
        law = self._direction_law(direction)
        param_names = (
            self.occ_param_name if direction == "occ" else self.not_occ_param_name
        )
        if law is None or param is None or not param_names:
            return base_cond
        var = param.get(param_names[0])
        if var is None or (law.is_active_value(1) and law.is_active_value(0)):
            # Always-active law (delay / inst): no gate, façade parity.
            return base_cond

        def law_gated_cond():
            return law.is_active_value(var.value()) and base_cond()

        return law_gated_cond

    def _compile_direction_cond(self, direction, target_comps):
        """Compile the raw ``direction`` condition (no law-activity gate)."""
        cond_spec = self.occ_cond if direction == "occ" else self.not_occ_cond

        cond_sanitized = sanitize_cond_format(cond_spec)

        if isinstance(cond_spec, list):

            cond_bis_list = [
                prepare_attr_tree(
                    cond_sanitized,
                    obj_default=comp,
                    system=self.system(),
                )
                for comp in target_comps
            ]

            def direction_cond_fun():
                return all(
                    [
                        self.cond_outer_logic(
                            [
                                self.cond_inner_logic(
                                    [
                                        get_operator_function(c_inner.get("ope", "=="))(
                                            getattr(
                                                c_inner["attr"],
                                                c_inner["attr_val_name"],
                                            )(),
                                            c_inner["value"],
                                        )
                                        for c_inner in c_outer
                                    ]
                                )
                                for c_outer in cond_bis_cur
                            ]
                        )
                        for cond_bis_cur in cond_bis_list
                    ]
                )

            return direction_cond_fun

        if callable(cond_spec):
            return cond_spec

        # Constant conditions stay LATE-bound: the guard re-reads the
        # attribute at every evaluation, so rebinding ``occ_cond`` (or
        # its ``failure_cond`` alias) after construction still inhibits
        # or re-enables the mode — a historical idiom. Callables and
        # structured trees are compiled once, as they always were.
        attr_name = "occ_cond" if direction == "occ" else "not_occ_cond"

        def direction_cond_const():
            return getattr(self, attr_name)

        return direction_cond_const

    def _validate_trans_effects(self):
        """Reject trans-based effects on unsupported configurations.

        Static part of the validation, run before anything is built: the
        same-face level+pulse overlap. The façades override this to keep
        the historical messages verbatim (they are pinned by tests).

        Every behaviour is accepted: in ``external`` and
        ``external_rep_indep`` the pulses are wired on each target's
        mirror automaton, whose occ / not_occ edges form a symmetric pair
        in both behaviours (see :meth:`_wire_target_transition_effects`).

        Several targets and inst directions are accepted too (cod3s#9).
        What several targets may make ill-posed depends on the CC orders
        really kept, so it is checked once they are known, by
        :meth:`_validate_shared_target_effects`. On an inst direction
        the pulse of a draw edge is guarded on the branch that lands in
        the destination state (see :meth:`_build_inst_mode_automaton`).
        """
        if not (self.occ_effects_trans or self.not_occ_effects_trans):
            return
        # Same face only: a variable held in one state and pulsed on
        # entering the OTHER state is the one-shot hand-back of a clamped
        # value (cod3s#8) and is accepted.
        overlap = same_face_level_pulse_overlap(
            self.occ_effects,
            self.not_occ_effects,
            self.occ_effects_trans,
            self.not_occ_effects_trans,
        )
        if overlap:
            raise ValueError(
                f"Mode {self.mode_name!r}: variables {overlap} are driven "
                f"by BOTH a state-based effect and a trans-based effect on "
                f"the same face (occ_effects with occ_effects_trans, or "
                f"not_occ_effects with not_occ_effects_trans). The level "
                f"clamp of a state and the one-shot pulse entering that "
                f"same state conflict (the pulse is silently overwritten). "
                f"Use distinct variables, or put the pulse on the opposite "
                f"face."
            )

    #: Effect field names used in the messages of
    #: :meth:`_validate_shared_target_effects` (the façades map them to
    #: their historical failure / repair vocabulary).
    _EFFECT_FIELD_NAMES = {
        "occ_effects": "occ_effects",
        "not_occ_effects": "not_occ_effects",
        "occ_effects_trans": "occ_effects_trans",
        "not_occ_effects_trans": "not_occ_effects_trans",
    }

    def _writers_per_target(self, kept_orders, order_max):
        """Combination automata writing each target's variables directly.

        ``internal`` only: each kept CC order ``k`` puts ``C(n-1, k-1)``
        combination automata on every target. The external behaviours
        write a target through its single mirror automaton, hence 1.
        """
        if self.behaviour != "internal" or order_max < 2:
            return 1
        return sum(math.comb(order_max - 1, k - 1) for k in kept_orders)

    def _validate_shared_target_effects(self, kept_orders, order_max):
        """Refuse the effects that overlapping combinations make ill-posed.

        Called once the CC orders that keep their combination automata
        are known (``kept_orders``), before any automaton is built.

        What matters is how many built automata write a given target's
        variable, not the number of targets (cod3s#9):

        * ``external`` / ``external_rep_indep``: the effects, held and
          one-shot, live on each target's single mirror automaton, which
          follows the OR of the combinations covering the target. One
          writer per target whatever the orders: nothing to refuse.
        * ``internal``: each kept order ``k`` puts ``C(n-1, k-1)``
          combination automata on every target. Order 1 alone, or order
          ``n`` alone, gives one writer per target, the single-target
          case. Otherwise the combinations overlap. Their held effects
          are then applied once per target over the covering
          combinations (:meth:`_wire_shared_target_clamp`), which gives
          the single-target semantics for every held shape. The one-shot
          pulses stay on each combination's edges, so one shape is
          refused: a pulse on both faces (the persistent-gate
          both-pulse), since a combination's repair clears the gate
          while another combination covering the same target is still in
          ``occ``.

          The hand-back pair (held on ``occ``, pulsed entering
          ``not_occ``) is accepted: a repaired combination's pulse is
          overwritten by the shared clamp while a combination covering
          the target is still in ``occ``, and the last repair hands the
          value back.
        """
        writers_per_target = self._writers_per_target(kept_orders, order_max)
        if writers_per_target < 2:
            return
        names = self._EFFECT_FIELD_NAMES
        context = (
            f"Mode {self.mode_name!r} (behaviour='internal', "
            f"{order_max} targets, CC orders {list(kept_orders)} kept): "
            f"{writers_per_target} combination automata write each target"
        )
        occ_pulse = set(self.occ_effects_trans)
        both_pulse = sorted(occ_pulse & set(self.not_occ_effects_trans))
        if both_pulse:
            raise ValueError(
                f"{context}. Variables {both_pulse} are pulsed on both faces "
                f"({names['occ_effects_trans']} and "
                f"{names['not_occ_effects_trans']}): one combination's repair "
                f"would clear them while another combination covering the "
                f"same target is still in occ. Hold the value in occ "
                f"({names['occ_effects']}) and hand it back with "
                f"{names['not_occ_effects_trans']}, or use "
                f"behaviour='external'."
            )

    def _wire_shared_target_clamp(self, target_name, covering):
        """Hold a target's effects over the combinations covering it.

        ``internal`` behaviour with overlapping combinations only, where
        several combination automata cover the target (``covering``:
        ``(automaton, occ_state_name)`` pairs). ONE method per target
        applies the held effects: the ``occ_effects`` values while at
        least one covering combination is in ``occ``, the
        ``not_occ_effects`` values only while all of them are at rest.
        That is the single-target semantics, and the OR the ``external``
        mirror follows.

        A clamp per combination let a combination at rest keep asserting
        ``not_occ_effects`` on a target that another combination had put
        in ``occ``: opposite values on one variable never settled
        (cod3s#4), and a variable held only at rest stayed held instead
        of falling back to its reinitialised value (cod3s#10).

        ``occ`` is the occ state alone: an inst return direction, whose
        parked state is logically in ``occ`` too, is refused with several
        targets. Same registration pattern as the per-state clamps (the
        covering automata, each written variable once, start, step).
        """
        target_comp = self.system().component(target_name)
        occ_records, not_occ_records = self._shared_target_clamp_effects(
            target_comp, target_name
        )
        if not (occ_records or not_occ_records):
            return
        occ_st_bkds = [aut.get_state_by_name(st)._bkd for aut, st in covering]

        def clamp():
            in_occ = any(st.isActive() for st in occ_st_bkds)
            for elt in occ_records if in_occ else not_occ_records:
                if elt["var"].value() != elt["value"]:
                    elt["var"].setValue(elt["value"])

        method_name = f"clamp__{self.name()}_{target_name}"
        for aut, _ in covering:
            aut._bkd.addSensitiveMethod(method_name, clamp)
        written = {elt["var"].name(): elt["var"] for elt in occ_records}
        written.update({elt["var"].name(): elt["var"] for elt in not_occ_records})
        for var in written.values():
            var.addSensitiveMethod(method_name, clamp)
        self.addStartMethod(method_name, clamp)
        if self.step:
            self.step.addMethod(self, method_name)

    def _shared_target_clamp_effects(self, target_comp, target_name):
        """The held effects the shared clamp applies on one target.

        Extension hook, called once per target when
        :attr:`shared_target_clamps` is true, after every combination is
        built. Returns ``(occ_records, not_occ_records)``, lists of
        ``{"var": variable, "value": value}``. The default resolves
        ``occ_effects`` / ``not_occ_effects`` against the target by exact
        variable name.

        A subclass that resolves its effects itself (for instance from
        name patterns, in ``_build_fm_automaton``) hands the build hooks
        no held record when :attr:`shared_target_clamps` is true and
        returns them here instead, so the target is clamped once over its
        covering combinations rather than once per combination.
        """
        return (
            self._resolve_target_effects(
                target_comp, target_name, self.occ_effects, kind="failure_effects"
            ),
            self._resolve_target_effects(
                target_comp, target_name, self.not_occ_effects, kind="repair_effects"
            ),
        )

    # ------------------------------------------------------------------
    # Ranked held effects (effects_priority)
    # ------------------------------------------------------------------

    def _validate_effects_priority(self, mode_name, effects_priority, step):
        """Refuse an ``effects_priority`` the engine would not honour."""
        if isinstance(effects_priority, bool) or not isinstance(effects_priority, int):
            raise TypeError(
                f"Mode {mode_name!r}: effects_priority must be an integer, "
                f"got {effects_priority!r}."
            )
        if not self._engine_strict_kwargs:
            # The façades resolve and wire their effects through their own
            # historical hooks, which the arbiter does not reach.
            raise ValueError(
                f"Mode {mode_name!r}: effects_priority is an ObjMode2S engine "
                f"field; {type(self).__name__} wires its effects through the "
                f"historical ObjFM hooks. Declare the mode as ObjMode2S."
            )
        if self._self_hosted:
            raise ValueError(
                f"Mode {mode_name!r}: effects_priority ranks the effects a mode "
                f"holds on its targets; a self-hosted mode (targets=None) has "
                f"none."
            )
        if step is not None:
            raise ValueError(
                f"Mode {mode_name!r}: effects_priority cannot be combined with "
                f"step: the arbiter of a variable is shared between modes and "
                f"is not attached to a step."
            )

    def _held_effect_records(self, target_comp, target_name, strict):
        """``(face, records)`` of the held effects of this mode on a target.

        ``strict`` resolves every variable by exact name and raises on a
        miss; otherwise the names that are not variables of the target
        (patterns resolved by a façade's own hooks) are skipped.
        """
        faces = (
            ("occ", self.occ_effects, "failure_effects"),
            ("not_occ", self.not_occ_effects, "repair_effects"),
        )
        result = []
        for face, effects, kind in faces:
            if strict:
                records = self._resolve_target_effects(
                    target_comp, target_name, effects, kind=kind
                )
            else:
                records = []
                for var, value in (effects or {}).items():
                    try:
                        records += self._resolve_target_effects(
                            target_comp, target_name, {var: value}, kind=kind
                        )
                    except ValueError:
                        continue
            result.append((face, records))
        return result

    def _declare_held_writers(self):
        """Record this mode as a held writer of its targets' variables.

        Runs before any automaton is built. A ranked mode records one
        arbiter entry per held value, so two different values at the same
        rank are refused (:meth:`HeldEffectArbiter.add_entry`); a mode
        without ``effects_priority`` records itself as a direct writer.
        A variable may not have both kinds of writers: the direct clamp
        would fight the arbiter exactly as two clamps fight each other.
        The one-shot ``*_effects_trans`` are not held writers.

        Returns ``{target_name: [entry, ...]}`` for a ranked mode, whose
        activity predicates :meth:`_bind_arbiter_entries` binds once the
        automata exist.
        """
        entries: dict[str, list] = {}
        if self._self_hosted:
            return entries
        arbitrated = self.effects_priority is not None
        label = self.mode_name
        for target_name in self.targets:
            target_comp = self.system().component(target_name)
            entries[target_name] = []
            for face, records in self._held_effect_records(
                target_comp, target_name, strict=arbitrated
            ):
                for elt in records:
                    writers = held_effect_writers(target_comp, elt["var"])
                    if arbitrated:
                        if writers["direct"]:
                            self._raise_mixed_writers(elt["var"], writers["direct"][0])
                        if writers["arbiter"] is None:
                            writers["arbiter"] = HeldEffectArbiter(
                                target_comp, elt["var"]
                            )
                        entry = writers["arbiter"].add_entry(
                            self, label, self.effects_priority, elt["value"], face
                        )
                        entries[target_name].append((writers["arbiter"], entry))
                    else:
                        arbiter = writers["arbiter"]
                        if arbiter is not None and arbiter.entries:
                            self._raise_mixed_writers(
                                elt["var"], arbiter.entries[0]["owner_label"]
                            )
                        writers["direct"].append(label)
        return entries

    def _raise_mixed_writers(self, var, other_label):
        raise ValueError(
            f"Variable {var.name()!r}: mode {self.mode_name!r} and mode "
            f"{other_label!r} both hold a value on it, one with "
            f"effects_priority and the other without. Their clamps would "
            f"fight each other: declare effects_priority on both."
        )

    def _bind_arbiter_entries(self, target_name, covering):
        """Bind the activity of this mode's arbiter entries on a target.

        ``covering``: ``(automaton, logical occ state names)`` of the
        automata deciding the target's state for this mode (the
        combinations covering it in ``internal``, the target mirror in
        the external behaviours). The ``occ`` entries are active while
        one of them is logically in ``occ``, the ``not_occ`` entries
        while none is: the single-target semantics, as the shared clamp.
        """
        occ_st_bkds = [
            aut.get_state_by_name(name)._bkd
            for aut, names in covering
            for name in names
        ]

        def in_occ():
            return any(st.isActive() for st in occ_st_bkds)

        def at_rest():
            return not in_occ()

        for arbiter, entry in self._arbiter_entries.get(target_name, []):
            entry["is_active"] = in_occ if entry["face"] == "occ" else at_rest
            for aut, _ in covering:
                arbiter.watch(aut)

    # ------------------------------------------------------------------
    # Automaton builders
    # ------------------------------------------------------------------

    def _build_mode_automaton(
        self,
        aut_name,
        not_occ_state_name,
        occ_state_name,
        occ_cond,
        not_occ_cond,
        occ_var_params,
        not_occ_var_params,
        occ_effects,
        not_occ_effects,
        not_occ_law,
        occ_effects_trans=None,
        not_occ_effects_trans=None,
    ):
        """Build the automaton for one cc-combination of this mode.

        Extension hook: ``__init__`` calls this once per active
        cc-combination, after having resolved the combination-specific
        names, conditions, parameter variables, effects (records
        format) and return law. The default implementation builds the
        classic two-state occ / not_occ automaton via
        :meth:`add_aut2st`.

        The occ transition is named after the occ state
        (``trans_name_12_fmt="{st2}"``) and the return transition after
        the not_occ state (``trans_name_21_fmt="{st1}"``), so those two
        names are the trans-effect wiring targets below.
        """
        aut = self.add_aut2st(
            name=aut_name,
            st1=not_occ_state_name,
            st2=occ_state_name,
            init_st2=False,
            trans_name_12_fmt="{st2}",
            cond_occ_12=occ_cond,
            occ_law_12=self._direction_law_bkd("occ", occ_var_params),
            occ_interruptible_12=True,
            effects_st2=occ_effects,
            effects_st2_format="records",
            trans_name_21_fmt="{st1}",
            cond_occ_21=not_occ_cond,
            occ_law_21=not_occ_law,
            occ_interruptible_21=True,
            effects_st1=not_occ_effects,
            effects_st1_format="records",
            step=self.step,
        )
        # Trans-based effects: one-shot edge callbacks (no-op when empty).
        self._wire_transition_effects(
            aut,
            occ_state_name,
            occ_effects_trans,
            target_state=occ_state_name,
        )
        self._wire_transition_effects(aut, not_occ_state_name, not_occ_effects_trans)
        return aut

    # ------------------------------------------------------------------
    # Generic inst machinery (armed / parked split, anti-Zeno)
    # ------------------------------------------------------------------

    #: Out-state mask that matches no state — fully silences a
    #: transition in the sequence monitoring ("#" prefix = regex, "$^"
    #: matches nothing).
    _NEVER_MATCH_MASK = "#$^"

    def _direction_is_inst(self, direction):
        """Whether ``direction`` takes the inst (draw) machinery.

        Native rule: exclusively ``isinstance(law, ModeLawInst)`` on a
        present spec — a hook-driven direction always takes the timed
        two-state path. The ``ObjFMInst`` façade overrides this (its
        gamma law flows through the legacy hooks, not a spec).
        """
        return isinstance(self._direction_law(direction), ModeLawInst)

    @staticmethod
    def _is_certain_draw(prob_var):
        """Whether an inst draw reading ``prob_var`` lands with certainty.

        Exactly 1, not "close to 1": a draw at 0.9999 can still fail
        and keeps its parked branch. 0 is NOT certain in this sense,
        it is a draw that never fires (gated on a positive probability)
        and PyCATSHOO accepts its two-branch form.
        """
        return float(prob_var.value()) == 1.0

    def _parked_state_name(self, direction):
        """BASE name of the parked micro-state of an inst ``direction``
        (the per-combination CC suffix is appended by the builder).

        The parked state lives beside the armed source state of the
        edge: ``occ`` direction parks beside ``not_occ`` (default
        ``<not_occ_state>_star``), the return direction parks beside
        ``occ`` (default ``<occ_state>_star``).
        """
        if direction == "occ":
            return self.occ_parked_state or f"{self.not_occ_state}_star"
        return self.not_occ_parked_state or f"{self.occ_state}_star"

    def _build_inst_mode_automaton(
        self,
        aut_name,
        not_occ_state_name,
        occ_state_name,
        occ_cond,
        not_occ_cond,
        occ_var_params,
        not_occ_var_params,
        occ_effects,
        not_occ_effects,
        not_occ_law,
        inst_occ,
        inst_not_occ,
        cc_suffix,
        occ_effects_trans=None,
        not_occ_effects_trans=None,
    ):
        """Build one cc-combination automaton with inst direction(s).

        Unified per-edge inst semantics (locked 2026-07-20): one draw
        per rising edge of the composite guard "armed state AND
        condition". Each inst direction splits its SOURCE logical state
        into armed + parked micro-states:

        * draw — inst law, guard = direction condition, branches
          ``[destination (prob), parked]``; named after the destination
          state (sequence-trace convention), recorded only when the
          destination branch lands (mask ``#<dest>$``);
        * parking — no draw transition leaves the parked state
          (anti-Zeno: the level-triggered inst law would otherwise
          re-draw forever within the instant);
        * re-arm — ``inst p=1`` guarded by NOT condition, named after
          the parked state (its source), fully masked from monitoring.

        Timed directions build their classic single transition — no
        ``_star`` state, no re-arm. Level clamps span BOTH micro-states
        of a logical state through ONE composite-predicate sensitive
        method (never two registrations per variable).

        The draw probability is baked as a float then re-bound to the
        per-order parameter variable so runtime overrides keep working.

        A CERTAIN draw (probability exactly 1 at construction) is the
        exception: it is built as a single-branch inst to the
        destination, with no parked state, no re-arm and no parameter.
        PyCATSHOO refuses a two-branch inst whose parameter is 1, at
        start and at any later step ("Il y a plus d'un paramètre égal
        à 1"), and a single-branch inst carrying a parameter at all.
        The outcome is the one the two-branch form would have had, since
        its parked branch could never land; the per-edge semantics hold
        too, a return to the armed state being itself a rising edge of
        the composite guard. The structure being fixed here, a runtime
        override crossing 1 is refused by the study runner
        (``_inst_draw_kind``) rather than silently ignored.

        Trans-based effects (records) are one-shot callbacks on the occ
        and not_occ edges, as in :meth:`_build_mode_automaton` (cod3s#9).
        On a timed edge the pulse fires at each crossing. On a draw edge
        it is guarded on the destination state, so it fires only when
        the draw lands there: a failed draw parks without a pulse, and
        the re-arm transitions (parked -> armed, no logical change)
        carry none. A certain draw has a single branch and always lands.
        """
        certain_occ = inst_occ and self._is_certain_draw(
            occ_var_params[self.occ_param_name[0]]
        )
        certain_not_occ = inst_not_occ and self._is_certain_draw(
            not_occ_var_params[self.not_occ_param_name[0]]
        )
        occ_parked_cur = (
            f"{self._parked_state_name('occ')}{cc_suffix}"
            if inst_occ and not certain_occ
            else None
        )
        not_occ_parked_cur = (
            f"{self._parked_state_name('not_occ')}{cc_suffix}"
            if inst_not_occ and not certain_not_occ
            else None
        )

        states = [not_occ_state_name, occ_state_name]
        if occ_parked_cur:
            states.append(occ_parked_cur)
        if not_occ_parked_cur:
            states.append(not_occ_parked_cur)

        transitions = []
        if certain_occ:
            transitions.append(
                {
                    "name": occ_state_name,
                    "source": not_occ_state_name,
                    "target": [{"state": occ_state_name, "prob": 1.0}],
                }
            )
        elif inst_occ:
            occ_prob_var = occ_var_params[self.occ_param_name[0]]
            transitions.append(
                {
                    "name": occ_state_name,
                    "source": not_occ_state_name,
                    "target": [
                        {
                            "state": occ_state_name,
                            "prob": float(occ_prob_var.value()),
                        },
                        # Complement branch (1 - prob) -> parked.
                        {"state": occ_parked_cur},
                    ],
                }
            )
            transitions.append(
                {
                    # Named after the parked state (source): naming it
                    # after its destination would collide with the
                    # return transition.
                    "name": occ_parked_cur,
                    "source": occ_parked_cur,
                    "target": not_occ_state_name,
                    # inst p=1: drains with priority over timed
                    # transitions at the same instant — a same-date
                    # fall-and-rise of the condition is re-armed and
                    # drawn instead of being missed.
                    "occ_law": {"cls": "inst", "probs": [1]},
                }
            )
        else:
            transitions.append(
                {
                    "name": occ_state_name,
                    "source": not_occ_state_name,
                    "target": occ_state_name,
                    "occ_law": self._direction_law_bkd("occ", occ_var_params),
                }
            )

        if certain_not_occ:
            transitions.append(
                {
                    "name": not_occ_state_name,
                    "source": occ_state_name,
                    "target": [{"state": not_occ_state_name, "prob": 1.0}],
                }
            )
        elif inst_not_occ:
            ret_prob_var = not_occ_var_params[self.not_occ_param_name[0]]
            transitions.append(
                {
                    "name": not_occ_state_name,
                    "source": occ_state_name,
                    "target": [
                        {
                            "state": not_occ_state_name,
                            "prob": float(ret_prob_var.value()),
                        },
                        {"state": not_occ_parked_cur},
                    ],
                }
            )
            transitions.append(
                {
                    "name": not_occ_parked_cur,
                    "source": not_occ_parked_cur,
                    "target": occ_state_name,
                    "occ_law": {"cls": "inst", "probs": [1]},
                }
            )
        else:
            transitions.append(
                {
                    "name": not_occ_state_name,
                    "source": occ_state_name,
                    "target": not_occ_state_name,
                    "occ_law": not_occ_law,
                }
            )

        aut = self.add_automaton(
            name=aut_name,
            states=states,
            init_state=not_occ_state_name,
            transitions=transitions,
        )

        # Conditions + prob re-binding + masks per inst direction.
        def _wire_inst_direction(draw_name, rearm_name, cond_fun, prob_var, law):
            draw_bkd = aut.get_transition_by_name(draw_name)._bkd
            if isinstance(law, ModeLawInst):
                # Native spec path: gate the draw on a positive prob so
                # a runtime prob=0 mode never draws (the façade gets
                # the same gate from its legacy param-gated conds —
                # no extra closure layer there).
                def gated_cond():
                    return prob_var.value() > 0 and cond_fun()

                draw_cond = gated_cond
            else:
                draw_cond = cond_fun
            draw_bkd.setCondition(draw_cond)
            self._monitor_masks.append((draw_bkd, f"#{re.escape(draw_name)}$"))
            self._inst_draw_kind[prob_var.basename()] = (
                "random" if rearm_name else "certain"
            )
            if rearm_name is None:
                # Certain draw: single branch, nothing parks, nothing to
                # re-arm, and no parameter (PyCATSHOO refuses one there).
                return

            def rearm_cond():
                return not cond_fun()

            rearm_bkd = aut.get_transition_by_name(rearm_name)._bkd
            rearm_bkd.setCondition(rearm_cond)

            # Re-bind the draw law's parameter to the prob variable
            # (the PycAutomaton path baked the float value in).
            draw_bkd.distLaw().setParameter(prob_var, 0)

            self._monitor_masks.append((rearm_bkd, self._NEVER_MATCH_MASK))

        if inst_occ:
            _wire_inst_direction(
                occ_state_name,
                occ_parked_cur,
                occ_cond,
                occ_var_params[self.occ_param_name[0]],
                self._direction_law("occ"),
            )
        else:
            aut.get_transition_by_name(occ_state_name)._bkd.setCondition(occ_cond)

        if inst_not_occ:
            _wire_inst_direction(
                not_occ_state_name,
                not_occ_parked_cur,
                not_occ_cond,
                not_occ_var_params[self.not_occ_param_name[0]],
                self._direction_law("not_occ"),
            )
        else:
            aut.get_transition_by_name(not_occ_state_name)._bkd.setCondition(
                not_occ_cond
            )

        # Level clamps: a logical state's effects stay active while the
        # mode is logically there — including its parked micro-state
        # (a failed return draw keeps the occ effects applied while
        # waiting in occ_star). One composite method per state.
        #
        # BEHAVIOUR CHANGE vs the pre-engine ObjFMInst (1.13.0), which
        # clamped its repair effects on the armed state only: the parked
        # state now carries them too. It is the symmetric reading of
        # "logically still in the source state", but a model declaring
        # non-empty repair_effects on an ObjFMInst *and* letting another
        # automaton write the same variable will see that write undone
        # during the parked window. The documented convention (CLAUDE.md)
        # is to leave repair_effects empty and rely on reinitialised
        # variables, which is why this is a safe generalisation — see
        # the user guide's "ObjFMInst repair effects" warning.
        occ_logical_states = [occ_state_name]
        if not_occ_parked_cur:
            occ_logical_states.append(not_occ_parked_cur)
        not_occ_logical_states = [not_occ_state_name]
        if occ_parked_cur:
            not_occ_logical_states.append(occ_parked_cur)
        self._wire_state_effects_multi(
            aut, occ_logical_states, occ_effects, trans_name=occ_state_name
        )
        self._wire_state_effects_multi(
            aut,
            not_occ_logical_states,
            not_occ_effects,
            trans_name=not_occ_state_name,
        )

        # One-shot effects (no-op when empty). The destination-state
        # guard is what makes a pulse on a two-branch draw edge fire on
        # the landed branch only; on a timed or single-branch edge it is
        # always active after the firing, hence harmless.
        self._wire_transition_effects(
            aut,
            occ_state_name,
            occ_effects_trans,
            target_state=occ_state_name,
        )
        self._wire_transition_effects(
            aut,
            not_occ_state_name,
            not_occ_effects_trans,
            target_state=not_occ_state_name,
        )

        self.reapply_monitor_masks()
        return aut

    def reapply_monitor_masks(self):
        """(Re-)apply the out-state monitoring masks of this mode.

        Called at construction, and again by the study runner *after*
        ``monitorTransition`` patterns are applied — monitoring a
        transition may reset its out-state mask, and the masks are what
        keeps the parked branches and the re-arm transitions out of the
        recorded sequences. No-op for modes without inst directions.
        """
        for trans_bkd, mask in self._monitor_masks:
            trans_bkd.setMonitoredOutStateMask(mask)

    def _wire_target_transition_effects(self, target_name):
        """Wire the trans-based effects on the mirror automaton of a target.

        External behaviours only (``external``, ``external_rep_indep``).
        The held effects of an external mode live on the mirror automaton
        that each target hosts (``<fm>__<not_occ>`` / ``<fm>__<occ>``,
        built by :meth:`_build_target_automaton`), which follows the mode
        automaton through ``ctrl_var`` with a ``delay(0)`` transition, or
        repairs on its own in ``external_rep_indep``. The one-shot pulses
        go on the same mirror's transitions, so they fire at the instant
        the target itself changes state.

        Wired on the mode automaton instead, a repair pulse would fire
        while the target is still in ``<fm>__<occ>``: its held occurrence
        effect would write the clamped value back before the mirror
        leaves, and the value would never be handed back (cod3s#8). In
        ``external_rep_indep`` the mode automaton has no repair edge
        matching the target's own repair at all.

        Looked up by name rather than taken from the build hook's return
        value: ``_build_target_automaton`` / ``_create_target_automaton``
        are extension hooks whose overrides historically return nothing.
        """
        if not (self.occ_effects_trans or self.not_occ_effects_trans):
            return
        target_comp = self.system().component(target_name)
        target_aut = target_comp.automata_d.get(self.mode_name)
        if target_aut is None:
            raise ValueError(
                f"Mode {self.mode_name!r}: no mirror automaton named "
                f"{self.mode_name!r} on target {target_name!r} to carry the "
                f"trans-based effects (an overridden target-automaton hook "
                f"must register it in the target's automata_d)."
            )
        st_occ = f"{self.mode_name}__{self.occ_state}"
        st_not_occ = f"{self.mode_name}__{self.not_occ_state}"
        self._wire_transition_effects(
            target_aut,
            st_occ,
            self._resolve_target_effects(
                target_comp,
                target_name,
                self.occ_effects_trans,
                kind="failure_effects_trans",
            ),
            target_state=st_occ,
        )
        self._wire_transition_effects(
            target_aut,
            st_not_occ,
            self._resolve_target_effects(
                target_comp,
                target_name,
                self.not_occ_effects_trans,
                kind="repair_effects_trans",
            ),
        )

    def _build_target_automaton(
        self, target_name, return_occ_law, occ_effects=None, not_occ_effects=None
    ):
        """Create a synchronized automaton in the target component.

        Args:
            target_name: Name of the target component
            return_occ_law: Occurrence law for the return transition
                - {"cls": "delay", "time": 0} for external behaviour
                - the order-1 law dict for external_rep_indep behaviour
            occ_effects: Effects applied while in the occ state
            not_occ_effects: Effects applied while in the not_occ state
        """
        if occ_effects is None:
            occ_effects = {}
        if not_occ_effects is None:
            not_occ_effects = {}
        target_comp = self.system().component(target_name)

        # Check for name conflict
        existing_aut_names = [aut.basename() for aut in target_comp.automata()]
        if self.mode_name in existing_aut_names:
            raise ValueError(
                f"Target '{target_name}' already has an automaton named "
                f"'{self.mode_name}'. Cannot create external FM automaton."
            )

        ctrl_var = self.ctrl_vars[target_name]

        # Condition to transition to the occ state
        def occ_condition():
            return ctrl_var.value() is True

        # Condition for the return transition
        if self.behaviour == "external":
            # Synchronized with the mode
            def return_condition():
                return ctrl_var.value() is False

        else:  # external_rep_indep
            # Reuse the user's original return condition on this target
            # alone. We pass the order-1 params because the target's
            # return law is the order-1 law — keeps the cond and the law
            # referring to the same parameters.
            return_condition = self._direction_cond(
                "not_occ",
                target_comps=[target_comp],
                param=self.not_occ_var_params_order1,
            )

        final_occ_effects = self._resolve_target_effects(
            target_comp, target_name, occ_effects, kind="failure_effects"
        )
        final_not_occ_effects = self._resolve_target_effects(
            target_comp, target_name, not_occ_effects, kind="repair_effects"
        )

        # Prefix the state and transition names with the mode's name so
        # the target can host several modes in ``external`` /
        # ``external_rep_indep`` mode without colliding on the bare
        # ``occ`` / ``not_occ`` namespace. The resulting sequence trace
        # also disambiguates which mode fired the event (e.g.
        # ``C1.frun__occ`` instead of ``C1.occ``).
        st_not_occ_prefixed = f"{self.mode_name}__{self.not_occ_state}"
        st_occ_prefixed = f"{self.mode_name}__{self.occ_state}"
        target_aut = target_comp.add_aut2st(
            name=self.mode_name,
            st1=st_not_occ_prefixed,
            st2=st_occ_prefixed,
            init_st2=False,
            # ``st1`` / ``st2`` are already prefixed, so the bare ``{st2}``
            # / ``{st1}`` format yields the prefixed transition name.
            trans_name_12_fmt="{st2}",
            cond_occ_12=occ_condition,
            occ_law_12={"cls": "delay", "time": 0},  # Always instantaneous
            occ_interruptible_12=True,
            effects_st2=final_occ_effects,
            effects_st2_format="records",
            trans_name_21_fmt="{st1}",
            cond_occ_21=return_condition,
            occ_law_21=return_occ_law,
            occ_interruptible_21=True,
            effects_st1=final_not_occ_effects,
            effects_st1_format="records",
            step=self.step,
        )

        # In external_rep_indep, the mode does NOT reset ctrl_var on its
        # own return (trigger model). The target clears ctrl_var when its
        # automaton transitions back to the resting state. We use a
        # sensitive method on the target's automaton (NOT on the
        # variable) to avoid the cascading re-evaluation that would
        # happen if ctrl_var=False was placed in the state effects
        # (which registers the effect on the variable itself, creating a
        # conflict with the mode.occ effect at simulation start).
        if self.behaviour == "external_rep_indep":
            not_occ_state_bkd = target_aut.get_state_by_name(st_not_occ_prefixed)._bkd

            def reset_ctrl_on_target_return():
                if not_occ_state_bkd.isActive() and ctrl_var.value() is True:
                    ctrl_var.setValue(False)

            target_aut._bkd.addSensitiveMethod(
                f"reset_ctrl__{self.mode_name}__{target_name}",
                reset_ctrl_on_target_return,
            )

    @staticmethod
    def _factorize_target_names(
        targets: list[str],
        rep_char: str = "X",
        ignored_char: tuple = ("_",),
        concat_char: tuple = ("__",),
    ) -> str:
        """
        Creates a factorized name from a list of target component names.

        This utility method generates a compact representation of multiple
        target names by identifying common patterns and replacing differing
        characters with a placeholder. This is particularly useful for modes
        that affect multiple similar components.

        The algorithm works as follows:
        1. If targets have different lengths, concatenate with separator
        2. For same-length targets, compare character by character
        3. Keep common characters, replace differences with rep_char
        4. Ignore specified characters (like underscores) during comparison

        Parameters
        ----------
        targets : list[str]
            List of target component names to factorize
        rep_char : str, optional
            Character to use for differing positions (default: "X")
        ignored_char : tuple, optional
            Characters to ignore during comparison (default: ("_",))
        concat_char : tuple, optional
            Characters to use for concatenation when lengths differ
            (default: ("__",))

        Returns
        -------
        str
            Factorized name representing all targets

        Examples
        --------
        >>> _factorize_target_names(["pump1", "pump2", "pump3"])
        "pumpX"

        >>> _factorize_target_names(["motor_A1", "motor_B1"])
        "motor_X1"

        >>> _factorize_target_names(["component1", "very_long_name"])
        "component1__very_long_name"
        """
        if not targets:
            return ""
        if len(targets) == 1:
            return targets[0]

        first_len = len(targets[0])
        # If targets have different lengths, concatenate them
        if not all(len(t) == first_len for t in targets):
            return concat_char[0].join(targets)

        # Character-by-character comparison for same-length targets
        result_chars = []
        for i in range(first_len):
            ref_char = targets[0][i]

            # Skip ignored characters (keep them as-is)
            if ref_char in ignored_char:
                result_chars.append(ref_char)
                continue

            # Check if character is common across all targets
            is_common = all(t[i] == ref_char for t in targets)

            if is_common:
                result_chars.append(ref_char)
            else:
                result_chars.append(rep_char)

        return "".join(result_chars)


def _always_true():
    return True


class ObjFM(ObjMode2S):
    """
    A component that models failure modes affecting multiple target components.

    Backward-compatible façade over :class:`ObjMode2S`: the historical
    ``failure_*`` / ``repair_*`` vocabulary maps onto the engine's
    ``occ_*`` / ``not_occ_*`` fields, and the engine's template hooks
    delegate to the historical hook protocol (``set_occ_law_failure``,
    ``set_default_failure_param_name``, ``get_failure_cond``,
    ``_build_fm_automaton``, ...) so existing subclasses keep working
    unchanged.

    This class creates automata-based failure modes that can affect one or more
    target components simultaneously. It supports different orders of failure
    (affecting 1, 2, or more components at once) and allows customization of
    failure and repair conditions, parameters, and effects.

    The failure mode creates all possible combinations of target components up
    to the specified order and generates corresponding automata with failure
    and repair transitions. Each automaton is named using customizable prefixes
    to distinguish between different target combinations.

    Failure and Repair Conditions
    ----------------------------
    The failure_cond and repair_cond parameters support multiple formats for
    defining when transitions should occur:

    1. **Boolean values**: Simple True/False conditions
    2. **Callable functions**: Custom Python functions returning boolean values
    3. **Structured conditions**: Lists of dictionaries specifying
       attribute-based conditions

    For structured conditions, the format follows a nested list structure:
    - Outer list: OR logic between elements (controlled by cond_outer_logic)
    - Inner list: AND logic between elements (controlled by cond_inner_logic)
    - Dictionary elements: Individual attribute conditions

    Each dictionary must contain:
    - "attr": Attribute name (string) or attribute object
    - "value": Expected value for comparison
    - "ope": Comparison operator (optional, default: "==")
    - "obj": Component object reference (optional if obj_default is used)

    Attributes
    ----------
    fm_name : str
        The base name of the failure mode
    targets : list[str]
        List of target component names that can be affected by this failure mode
    target_name : str
        Factorized name representing all targets (auto-generated if not provided)
    failure_state : str
        Name of the failure state in the automaton (default: "occ")
    repair_state : str
        Name of the repair state in the automaton (default: "rep")
    failure_effects : dict
        Dictionary mapping flow names to their values when failure occurs
    repair_effects : dict
        Dictionary mapping flow names to their values when repair occurs
    failure_param_name : list[str]
        Names of the failure parameters (e.g., ["lambda"] for exponential)
    repair_param_name : list[str]
        Names of the repair parameters (e.g., ["mu"] for exponential)
    trans_name_prefix : str
        Template string for generating transition/automaton name suffixes
    trans_name_prefix_fun : callable, optional
        Custom function for generating transition/automaton name suffixes
    cond_inner_logic : callable, optional
        Logic function for combining inner condition elements (default: all)
    cond_outer_logic : callable, optional
        Logic function for combining outer condition elements (default: any)

    Examples
    --------
    Basic failure mode with default naming:

    >>> fm = ObjFM(
    ...     fm_name="common_cause",
    ...     targets=["pump1", "pump2"],
    ...     failure_effects={"flow": False},
    ...     repair_effects={"flow": True}
    ... )
    # Creates automata: "common_cause__cc_1_2", "common_cause__cc_1", "common_cause__cc_2"

    See the ObjMode2S engine docstring for the generic surface, and the
    historical examples in the user guide for condition shapes and
    naming customisation (trans_name_prefix / trans_name_prefix_fun).
    """

    #: Restore the historical constructor-kwargs passthrough.
    _engine_strict_kwargs = False

    # Historical names are *views* on the engine attributes, not copies:
    # reading or writing either name touches the same storage. A one-way
    # mirror would make a legacy write invisible to the engine (and a
    # later re-sync would clobber it), and would freeze the value read by
    # the condition closures — both were real regressions.
    failure_state = _legacy_alias("occ_state")
    repair_state = _legacy_alias("not_occ_state")
    failure_cond = _legacy_alias("occ_cond")
    repair_cond = _legacy_alias("not_occ_cond")
    failure_effects = _legacy_alias("occ_effects")
    repair_effects = _legacy_alias("not_occ_effects")
    failure_effects_trans = _legacy_alias("occ_effects_trans")
    repair_effects_trans = _legacy_alias("not_occ_effects_trans")
    failure_param_name = _legacy_alias("occ_param_name")
    repair_param_name = _legacy_alias("not_occ_param_name")
    failure_param = _legacy_alias("occ_param")
    repair_param = _legacy_alias("not_occ_param")
    repair_var_params_order1 = _legacy_alias("not_occ_var_params_order1")

    def __init__(
        self,
        fm_name,
        targets=None,
        target_name=None,
        behaviour="internal",
        failure_state="occ",
        failure_cond=True,
        failure_effects=None,
        failure_effects_trans=None,
        failure_param_name=None,
        failure_param=None,
        repair_state="rep",
        repair_cond=True,
        repair_effects=None,
        repair_effects_trans=None,
        repair_param_name=None,
        repair_param=None,
        param_name_order_prefix="__{order}_o_{order_max}",
        trans_name_prefix="__cc_{target_comb_u}",
        trans_name_prefix_fun=None,
        drop_inactive_automata=True,
        cond_inner_logic=all,
        cond_outer_logic=any,
        step=None,
        **kwargs,
    ):
        super().__init__(
            fm_name,
            # The engine reserves ``targets=None`` for its self-hosted
            # mode; the façade keeps the historical semantics where
            # ``None`` and ``[]`` are both the silent no-op.
            targets=[] if targets is None else targets,
            target_name=target_name,
            behaviour=behaviour,
            occ_state=failure_state,
            occ_cond=failure_cond,
            occ_effects=failure_effects,
            occ_effects_trans=failure_effects_trans,
            occ_param_name=failure_param_name,
            occ_param=failure_param,
            not_occ_state=repair_state,
            not_occ_cond=repair_cond,
            not_occ_effects=repair_effects,
            not_occ_effects_trans=repair_effects_trans,
            not_occ_param_name=repair_param_name,
            not_occ_param=repair_param,
            param_name_order_prefix=param_name_order_prefix,
            trans_name_prefix=trans_name_prefix,
            trans_name_prefix_fun=trans_name_prefix_fun,
            drop_inactive_automata=drop_inactive_automata,
            cond_inner_logic=cond_inner_logic,
            cond_outer_logic=cond_outer_logic,
            step=step,
            **kwargs,
        )

    # ------------------------------------------------------------------
    # Engine template hooks -> historical hook protocol bridges.
    # The legacy names are properties over the engine storage, so the
    # historical hooks read and mutate exactly what the engine uses —
    # no mirroring step is needed.
    # ------------------------------------------------------------------

    _EFFECT_FIELD_NAMES = {
        "occ_effects": "failure_effects",
        "not_occ_effects": "repair_effects",
        "occ_effects_trans": "failure_effects_trans",
        "not_occ_effects_trans": "repair_effects_trans",
    }

    def _validate_trans_effects(self):
        self._validate_trans_effects_supported()

    def _default_direction_param_names(self, direction):
        if direction == "occ":
            self.set_default_failure_param_name()
            return self.failure_param_name
        self.set_default_repair_param_name()
        return self.repair_param_name

    def _default_direction_params(self, direction):
        if direction == "occ":
            self.set_default_failure_param()
            return self.failure_param
        self.set_default_repair_param()
        return self.repair_param

    def _is_direction_law_active(self, direction, params):
        if direction == "occ":
            return self.is_occ_law_failure_active(params)
        return self.is_occ_law_repair_active(params)

    def _direction_law_bkd(self, direction, params):
        if direction == "occ":
            return self.set_occ_law_failure(params)
        return self.set_occ_law_repair(params)

    def _direction_cond(self, direction, target_comps, param=None, **kwrds):
        if direction == "occ":
            return self.get_failure_cond(
                target_comps=target_comps, param=param, **kwrds
            )
        return self.get_repair_cond(target_comps=target_comps, param=param, **kwrds)

    def _build_inst_mode_automaton(
        self,
        aut_name,
        not_occ_state_name,
        occ_state_name,
        occ_cond,
        not_occ_cond,
        occ_var_params,
        not_occ_var_params,
        occ_effects,
        not_occ_effects,
        not_occ_law,
        inst_occ,
        inst_not_occ,
        cc_suffix,
        occ_effects_trans=None,
        not_occ_effects_trans=None,
    ):
        """Route an inst build through the historical extension hook.

        ``_build_fm_automaton`` is the documented override point of the
        ObjFM family — including ``ObjFMInst``, which used to build its
        own 3-state automaton there. The machinery now lives in the
        engine, but a subclass override must still be invoked, so the
        inst path is bridged onto the same hook. The engine-only
        arguments travel through ``_inst_build_context`` rather than
        widening the frozen historical signature. The trans-based
        effects travel as on the timed path, only when non-empty.
        """
        self._inst_build_context = {
            "inst_occ": inst_occ,
            "inst_not_occ": inst_not_occ,
            "cc_suffix": cc_suffix,
        }
        trans_kwargs = (
            {
                "failure_effects_trans": occ_effects_trans,
                "repair_effects_trans": not_occ_effects_trans,
            }
            if (occ_effects_trans or not_occ_effects_trans)
            else {}
        )
        return self._build_fm_automaton(
            aut_name=aut_name,
            repair_state_name=not_occ_state_name,
            failure_state_name=occ_state_name,
            failure_cond=occ_cond,
            repair_cond=not_occ_cond,
            failure_var_params=occ_var_params,
            repair_var_params=not_occ_var_params,
            failure_effects=occ_effects,
            repair_effects=not_occ_effects,
            repair_law=not_occ_law,
            **trans_kwargs,
        )

    def _build_mode_automaton(
        self,
        aut_name,
        not_occ_state_name,
        occ_state_name,
        occ_cond,
        not_occ_cond,
        occ_var_params,
        not_occ_var_params,
        occ_effects,
        not_occ_effects,
        not_occ_law,
        occ_effects_trans=None,
        not_occ_effects_trans=None,
    ):
        self._inst_build_context = None
        # Only forward the trans-effect kwargs when non-empty, so a
        # third-party ObjFM subclass that overrides _build_fm_automaton
        # with the pre-feature signature keeps working as long as it
        # never opts into trans effects (it would otherwise raise
        # TypeError on unexpected kwargs). These lists are non-empty
        # only for internal FMs (the external behaviours wire their
        # pulses on the target mirrors instead).
        trans_kwargs = (
            {
                "failure_effects_trans": occ_effects_trans,
                "repair_effects_trans": not_occ_effects_trans,
            }
            if (occ_effects_trans or not_occ_effects_trans)
            else {}
        )
        return self._build_fm_automaton(
            aut_name=aut_name,
            repair_state_name=not_occ_state_name,
            failure_state_name=occ_state_name,
            failure_cond=occ_cond,
            repair_cond=not_occ_cond,
            failure_var_params=occ_var_params,
            repair_var_params=not_occ_var_params,
            failure_effects=occ_effects,
            repair_effects=not_occ_effects,
            repair_law=not_occ_law,
            **trans_kwargs,
        )

    def _build_target_automaton(
        self, target_name, return_occ_law, occ_effects=None, not_occ_effects=None
    ):
        return self._create_target_automaton(
            target_name,
            return_occ_law,
            failure_effects=occ_effects,
            repair_effects=not_occ_effects,
        )

    # ------------------------------------------------------------------
    # Historical hook protocol (public extension surface — kept
    # verbatim; subclasses override these).
    # ------------------------------------------------------------------

    def _build_fm_automaton(
        self,
        aut_name,
        repair_state_name,
        failure_state_name,
        failure_cond,
        repair_cond,
        failure_var_params,
        repair_var_params,
        failure_effects,
        repair_effects,
        repair_law,
        failure_effects_trans=None,
        repair_effects_trans=None,
    ):
        """Build the automaton for one cc-combination of this failure mode.

        Extension hook: called once per active cc-combination, after the
        combination-specific names, conditions, parameter variables,
        effects (records format) and repair law are resolved. The
        default implementation builds the classic two-state occ/rep
        automaton (the exact behaviour of ``ObjFMExp`` / ``ObjFMDelay``)
        through the engine.

        Subclasses whose occurrence model does not fit a two-state
        single-target automaton (e.g. :class:`ObjFMInst` and its 3-state
        probabilistic-branching automaton) override this method. They
        must return the built :class:`PycAutomaton` (already registered
        in ``self.automata_d``) whose ``failure_state_name`` state is
        queryable by name — the external behaviours rely on it.

        ``failure_effects_trans`` / ``repair_effects_trans`` (records
        format) are trans-based (mode="trans_based") effects wired on
        the occ / rep transition edge — fired once per crossing —
        instead of clamped on the state. On the inst path a pulse on a
        draw edge fires only when the draw lands in its destination.
        """
        # Qualified calls: the engine implementations, not the façade
        # overrides above (a subclass overriding BOTH hooks must not
        # recurse). ``_inst_build_context`` is set by the bridge that
        # routed us here and tells which engine builder applies.
        inst_context = getattr(self, "_inst_build_context", None)
        if inst_context:
            return ObjMode2S._build_inst_mode_automaton(
                self,
                aut_name=aut_name,
                not_occ_state_name=repair_state_name,
                occ_state_name=failure_state_name,
                occ_cond=failure_cond,
                not_occ_cond=repair_cond,
                occ_var_params=failure_var_params,
                not_occ_var_params=repair_var_params,
                occ_effects=failure_effects,
                not_occ_effects=repair_effects,
                not_occ_law=repair_law,
                occ_effects_trans=failure_effects_trans,
                not_occ_effects_trans=repair_effects_trans,
                **inst_context,
            )
        return ObjMode2S._build_mode_automaton(
            self,
            aut_name=aut_name,
            not_occ_state_name=repair_state_name,
            occ_state_name=failure_state_name,
            occ_cond=failure_cond,
            not_occ_cond=repair_cond,
            occ_var_params=failure_var_params,
            not_occ_var_params=repair_var_params,
            occ_effects=failure_effects,
            not_occ_effects=repair_effects,
            not_occ_law=repair_law,
            occ_effects_trans=failure_effects_trans,
            not_occ_effects_trans=repair_effects_trans,
        )

    def _validate_trans_effects_supported(self):
        """Reject trans-based effects that cannot be wired correctly.

        Supported: ``internal`` (edge callback on the FM's own occ / rep
        transition, target == carrier), ``external`` and
        ``external_rep_indep`` (edge callback on each target's mirror
        automaton, ``<fm>__occ`` / ``<fm>__rep``, writing the *target*
        component once per crossing of the target itself; cod3s#8).
        Several targets and the inst draw of ``ObjFMInst`` are supported
        too (cod3s#9): what several targets may make ill-posed depends on
        the CC orders really kept and is checked by the engine's
        :meth:`ObjMode2S._validate_shared_target_effects`.

        Rejected here: the same variable driven by a level (state) effect
        AND a trans-based (pulse) effect on the SAME face
        (``failure_effects`` with ``failure_effects_trans``,
        ``repair_effects`` with ``repair_effects_trans``): the maintained
        level clamp re-applies on every fixpoint pass while that state is
        active and silently overwrites the pulse fired on entering it.
        Opposite faces (held in occ, pulsed on entering rep, or the
        reverse) are accepted: that is the one-shot hand-back of a
        clamped value.
        """
        if not (self.failure_effects_trans or self.repair_effects_trans):
            return
        # A level clamp and a one-shot pulse on the SAME variable and the SAME
        # face conflict: the clamp wins (re-applied every fixpoint pass while
        # its state is active) and the pulse is silently overwritten. Rejected
        # upfront for every behaviour rather than let it slip through.
        overlap = same_face_level_pulse_overlap(
            self.failure_effects,
            self.repair_effects,
            self.failure_effects_trans,
            self.repair_effects_trans,
        )
        if overlap:
            raise ValueError(
                f"FM {self.fm_name!r}: variables {overlap} are driven by BOTH "
                f"a state-based effect and a trans-based effect on the same "
                f"face (failure_effects with failure_effects_trans, or "
                f"repair_effects with repair_effects_trans). The level clamp "
                f"of a state and the one-shot pulse entering that same state "
                f"conflict (the pulse is silently overwritten). Use distinct "
                f"variables, or put the pulse on the opposite face."
            )

    def _create_target_automaton(
        self, target_name, repair_occ_law, failure_effects=None, repair_effects=None
    ):
        """Create a synchronized automaton in the target component.

        Extension hook (historical signature). Args:
            target_name: Name of the target component
            repair_occ_law: Occurrence law for the repair transition
                - {"cls": "delay", "time": 0} for external behaviour
                - {"cls": "exp", "rate": mu_var} for external_rep_indep
            failure_effects: Effects applied when failure occurs
            repair_effects: Effects applied when repair occurs
        """
        return ObjMode2S._build_target_automaton(
            self,
            target_name,
            repair_occ_law,
            occ_effects=failure_effects,
            not_occ_effects=repair_effects,
        )

    def get_failure_cond(self, target_comps, **kwrds):
        # Same compilation as the engine's generic direction condition
        # (the historical duplicated bodies were deduplicated there).
        return ObjMode2S._direction_cond(self, "occ", target_comps)

    def get_repair_cond(self, target_comps, **kwrds):
        return ObjMode2S._direction_cond(self, "not_occ", target_comps)

    # TO BE OVERLOADED IF NEEDED
    def set_default_failure_param_name(self):
        pass

    # TO BE OVERLOADED IF NEEDED
    def set_default_repair_param_name(self):
        pass

    def is_occ_law_failure_active(self, params):
        return True

    def is_occ_law_repair_active(self, params):
        return True


class ObjEvent(ObjMode2S):
    """Two-state event component (``occ`` / ``not_occ``).

    Backward-compatible façade over the :class:`ObjMode2S` self-hosted
    mode: one automaton (default ``ev``) hosted on the component itself,
    both transitions carried by interruptible delay laws
    (``tempo_occ`` / ``tempo_not_occ``), the ``occ`` edge driven by the
    compiled ``cond`` and the ``not_occ`` edge by its automatic
    negation.

    The condition compilation (structured attr tree with
    ``inner_logic`` / ``outer_logic`` / ``cond_operator`` /
    ``cond_value``, or a plain callable) stays in this façade — the
    engine only consumes the compiled callables through its
    ``_direction_cond`` hook, which also defers the compilation until
    the system is available.

    Frozen grammar (relied upon by ``SequenceAnalyser``
    auto-discovery and ``filter_objevent_cycles``): a monitored
    transition's ``basename()`` equals the state names because the
    self-hosted builder names transitions after their destination state.
    ``event_aut_name`` / ``occ_state_name`` / ``not_occ_state_name``
    stay exposed as attributes for introspection.
    """

    #: Restore the historical constructor-kwargs passthrough.
    _engine_strict_kwargs = False

    #: Only the documented logic names — a plain ``getattr(builtins,
    #: ...)`` would silently accept any builtin (``"sum"``,
    #: ``"breakpoint"``, ...) and produce wrong truth logic instead of
    #: an error.
    _LOGIC_FUNCTIONS = {"all": all, "any": any}

    def __init__(
        self,
        name,
        cond,
        inner_logic=all,
        outer_logic=any,
        cond_operator="==",
        cond_value=True,
        tempo_occ=0,
        tempo_not_occ=0,
        event_aut_name="ev",
        occ_state_name="occ",
        not_occ_state_name="not_occ",
        **kwargs,
    ):
        # Expose the automaton names so post-mortem sequence tooling
        # (``SequenceAnalyser._discover_objevent_specs`` /
        # ``filter_objevent_cycles``) can rebuild the occ/not_occ
        # transition patterns by introspection rather than guessing.
        self.event_aut_name = event_aut_name
        self.occ_state_name = occ_state_name
        self.not_occ_state_name = not_occ_state_name

        if isinstance(inner_logic, str):
            inner_logic = self._resolve_logic("inner_logic", inner_logic)
        if isinstance(outer_logic, str):
            outer_logic = self._resolve_logic("outer_logic", outer_logic)

        # Compilation inputs, consumed lazily by ``_direction_cond``
        # (the system reference only exists once the component is
        # constructed).
        self._event_cond_raw = sanitize_cond_format(cond)
        self._event_inner_logic = inner_logic
        self._event_outer_logic = outer_logic
        self._event_cond_operator_fun = get_operator_function(cond_operator)
        self._event_cond_value = cond_value
        self._event_cond_fun = None

        super().__init__(
            name,
            targets=None,  # self-hosted
            aut_name=event_aut_name,
            occ_state=occ_state_name,
            not_occ_state=not_occ_state_name,
            occ_law={"cls": "delay", "time": tempo_occ},
            not_occ_law={"cls": "delay", "time": tempo_not_occ},
            **kwargs,
        )

    @classmethod
    def _resolve_logic(cls, label, value):
        try:
            return cls._LOGIC_FUNCTIONS[value]
        except KeyError:
            raise ValueError(
                f"ObjEvent {label} must be one of "
                f"{sorted(cls._LOGIC_FUNCTIONS)}, got {value!r}."
            ) from None

    def _compile_event_cond(self):
        """Compile (once) the event condition into a zero-arg callable.

        Structured trees go through ``prepare_attr_tree`` with a
        system-wide resolution (no per-target ``obj_default`` — events
        observe arbitrary components), then the inner/outer logic and
        the ``cond_operator`` / ``cond_value`` comparison. Callables
        pass through unchanged (operator/value are NOT applied to
        them — historical behaviour).
        """
        if self._event_cond_fun is None:
            cond = self._event_cond_raw
            if isinstance(cond, list):
                cond_bis = prepare_attr_tree(cond, system=self.system())
                inner_logic = self._event_inner_logic
                outer_logic = self._event_outer_logic
                cond_operator_fun = self._event_cond_operator_fun
                cond_value = self._event_cond_value

                def cond_fun():
                    return cond_operator_fun(
                        outer_logic(
                            [
                                inner_logic(
                                    [
                                        get_operator_function(c_inner.get("ope", "=="))(
                                            getattr(
                                                c_inner["attr"],
                                                c_inner["attr_val_name"],
                                            )(),
                                            c_inner["value"],
                                        )
                                        for c_inner in c_outer
                                    ]
                                )
                                for c_outer in cond_bis
                            ]
                        ),
                        cond_value,
                    )

                self._event_cond_fun = cond_fun
            else:
                self._event_cond_fun = cond
        return self._event_cond_fun

    def _direction_cond(self, direction, target_comps, param=None, **kwrds):
        cond_fun = self._compile_event_cond()
        if direction == "occ":
            return cond_fun

        def negated_cond():
            return not cond_fun()

        return negated_cond


class ObjFMExp(ObjFM):

    def set_default_failure_param_name(self):
        if not self.failure_param_name:
            self.failure_param_name = ["lambda"]

    def set_default_repair_param_name(self):
        if not self.repair_param_name:
            self.repair_param_name = ["mu"]

    def set_default_failure_param(self):
        failure_param_diff = len(self.targets) - len(self.failure_param)
        if failure_param_diff > 0:
            self.failure_param += [(0,)] * failure_param_diff

    def set_default_repair_param(self):
        repair_param_diff = len(self.targets) - len(self.repair_param)
        if repair_param_diff > 0:
            self.repair_param += [(0,)] * repair_param_diff

    def is_occ_law_failure_active(self, params):
        return params[self.failure_param_name[0]].value() > 0

    def is_occ_law_repair_active(self, params):
        return params[self.repair_param_name[0]].value() > 0

    def set_occ_law_failure(self, params):
        return {"cls": "exp", "rate": params[self.failure_param_name[0]]}

    def set_occ_law_repair(self, params):
        return {"cls": "exp", "rate": params[self.repair_param_name[0]]}

    def get_failure_cond(self, target_comps, param, **kwrds):

        parent_failure_cond_fun = super().get_failure_cond(target_comps)

        def failure_cond_fun():
            return (
                param[self.failure_param_name[0]].bValue() and parent_failure_cond_fun()
            )

        return failure_cond_fun

    def get_repair_cond(self, target_comps, param, **kwrds):

        parent_repair_cond_fun = super().get_repair_cond(target_comps)

        def repair_cond_fun():
            return (
                param[self.repair_param_name[0]].bValue() and parent_repair_cond_fun()
            )

        return repair_cond_fun


class ObjFMDelay(ObjFM):

    def set_default_failure_param_name(self):
        if not self.failure_param_name:
            self.failure_param_name = ["ttf"]

    def set_default_repair_param_name(self):
        if not self.repair_param_name:
            self.repair_param_name = ["ttr"]

    def set_default_failure_param(self):
        failure_param_diff = len(self.targets) - len(self.failure_param)
        if failure_param_diff > 0:
            self.failure_param += [(0,)] * failure_param_diff

    def set_default_repair_param(self):
        repair_param_diff = len(self.targets) - len(self.repair_param)
        if repair_param_diff > 0:
            self.repair_param += [(0,)] * repair_param_diff

    def set_occ_law_failure(self, params):
        return {"cls": "delay", "time": params[self.failure_param_name[0]]}

    def set_occ_law_repair(self, params):
        return {"cls": "delay", "time": params[self.repair_param_name[0]]}


class ObjFMInst(ObjFM):
    """On-demand failure mode: one Bernoulli draw per demand front.

    Models a failure *on solicitation*: whenever the demand
    (``failure_cond``) becomes true, the mode fails with probability
    ``gamma`` — instantaneously, via a PyCATSHOO ``inst`` law with
    probabilistic branching. The repair transition stays governed by an
    **exponential** law (``mu``), exactly like ``ObjFMExp``.

    Automaton (3 states, per cc-combination)::

                     inst, guard = failure_cond
        rep ──────────────────────────────────────► occ      (prob gamma)
         ▲  └───────────────────────────────────► not_occ   (prob 1-gamma)
         │                                            │
         │   exp(mu), guard = repair_cond             │ inst p=1,
         └────────────────────────── occ ◄────────────┘ guard = NOT failure_cond

    Since the ObjMode2S chantier the 3-state machinery lives in the
    ENGINE (generic armed/parked inst path,
    :meth:`ObjMode2S._build_inst_mode_automaton`); this façade only
    routes its occ direction onto it (``_direction_is_inst``) and pins
    the historical parked-state name: the state historically called
    ``not_occ`` here is the engine's *parked* micro-state of the occ
    direction (engine-native modes call it ``<not_occ_state>_star``) —
    NOT the engine's logical ``not_occ`` resting state, which this
    façade names ``rep``.

    Design (ADR 2026-07-05, cod3s-specs):

    * ``not_occ`` absorbs the demand front: while ``failure_cond`` stays
      true the automaton waits there (no re-draw — anti-Zeno). It
      returns to ``rep`` through an **inst p=1** transition guarded by
      ``NOT failure_cond``: inst transitions drain before any timed
      transition of the same instant, so a demand that falls and rises
      at the same simulated date is re-armed and drawn, not missed.
      One front = one draw.
    * If the repair completes while the demand still holds, the
      automaton re-draws immediately (the repaired component is
      re-solicited). Model "one failure per demand, never repaired
      within the demand" with ``mu = 0``.
    * CC combinations follow the ``ObjFM`` structure unchanged:
      ``failure_param = [gamma_1, ..., gamma_n]`` (probability of the
      order-k event on solicitation, symmetric to ``lambda_k``). Each
      combination automaton draws **independently** on a shared front.
    * Sequence monitoring: the draw transition is named after the
      failure state (``occ`` [+ ``__cc_`` suffix]) so recorded events
      match the ObjFMExp convention. The success branch and the re-arm
      transition are masked out of monitoring via
      ``setMonitoredOutStateMask`` — see
      :meth:`ObjMode2S.reapply_monitor_masks`.
    """

    def set_default_failure_param_name(self):
        if not self.failure_param_name:
            self.failure_param_name = ["gamma"]

    def set_default_repair_param_name(self):
        if not self.repair_param_name:
            self.repair_param_name = ["mu"]

    def set_default_failure_param(self):
        failure_param_diff = len(self.targets) - len(self.failure_param)
        if failure_param_diff > 0:
            self.failure_param += [(0,)] * failure_param_diff

    def set_default_repair_param(self):
        repair_param_diff = len(self.targets) - len(self.repair_param)
        if repair_param_diff > 0:
            self.repair_param += [(0,)] * repair_param_diff

    def is_occ_law_failure_active(self, params):
        return params[self.failure_param_name[0]].value() > 0

    def is_occ_law_repair_active(self, params):
        return params[self.repair_param_name[0]].value() > 0

    def _direction_is_inst(self, direction):
        # The gamma draw flows through the legacy hook protocol (no
        # ModeLaw spec) — route the occ direction onto the engine's
        # inst machinery explicitly.
        return direction == "occ"

    def _parked_state_name(self, direction):
        # Historical grammar: the parked micro-state of the occ
        # direction is literally named ``not_<failure_state>``
        # (``not_occ``) — frozen by tests, masks and studies.
        if direction == "occ":
            return f"not_{self.failure_state}"
        return super()._parked_state_name(direction)

    def set_occ_law_failure(self, params):
        raise NotImplementedError(
            "ObjFMInst builds its draw transition through the engine's "
            "inst machinery (inst law + probabilistic branching); "
            "set_occ_law_failure has no meaning here."
        )

    def set_occ_law_repair(self, params):
        # Repair stays exponential — never inst (ADR decision).
        return {"cls": "exp", "rate": params[self.repair_param_name[0]]}

    def get_failure_cond(self, target_comps, param, **kwrds):
        parent_failure_cond_fun = super().get_failure_cond(target_comps)

        def failure_cond_fun():
            return (
                param[self.failure_param_name[0]].bValue() and parent_failure_cond_fun()
            )

        return failure_cond_fun

    def get_repair_cond(self, target_comps, param, **kwrds):
        parent_repair_cond_fun = super().get_repair_cond(target_comps)

        def repair_cond_fun():
            return (
                param[self.repair_param_name[0]].bValue() and parent_repair_cond_fun()
            )

        return repair_cond_fun

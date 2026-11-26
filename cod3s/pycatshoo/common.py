import Pycatshoo as pyc

from ..specs.conditions import (  # noqa: F401
    parse_inequality,
    parse_quantile,
    sanitize_cond_format,
)


def get_pyc_type(var_type):
    if var_type == "bool":
        return (bool, pyc.TVarType.t_bool)
    elif var_type == "int":
        return (int, pyc.TVarType.t_integer)
    elif var_type == "float":
        return (float, pyc.TVarType.t_double)
    else:
        raise ValueError(f"Type {var_type} not supported by PyCATSHOO")


def get_pyc_simu_mode(simu_mode):

    if simu_mode == pyc.TSimuMode.sm_stopped:
        return "stop"
    elif simu_mode == pyc.TSimuMode.sm_standard:
        return "standard"
    elif simu_mode == pyc.TSimuMode.sm_interactive:
        return "interactive"
    else:
        raise ValueError(f"Simu type {simu_mode} not supported for now")


def get_pyc_attr_list_name(attr_type):
    if attr_type == "VAR":
        return "variables"
    elif attr_type == "ST":
        return "states"
    elif attr_type == "AUT":
        return "automata"
    else:
        raise ValueError(f"{attr_type} not supported by PyCATSHOO")


def compute_reference_mean(var_ref, default_value=0):
    # Get the sum of all values in the reference
    total_value = var_ref.sumValue(default_value)
    # Get the number of connected values
    count = var_ref.cnctCount()
    # Compute the mean
    mean_value = total_value / count if count > 0 else total_value
    return mean_value


def cod3s_deepcopy(obj):
    """Custom deep copy that handles Pycatshoo objects that can't be pickled."""
    if isinstance(obj, list):
        return [cod3s_deepcopy(item) for item in obj]
    elif isinstance(obj, dict):
        return {key: cod3s_deepcopy(value) for key, value in obj.items()}
    elif hasattr(obj, "__dict__") and hasattr(obj, "__class__"):
        # For Pycatshoo objects, just return the original reference
        # since we'll replace them with actual objects anyway
        return obj
    else:
        # For primitive types, return as-is
        return obj


def prepare_attr_tree(attr_tree, obj_default=None, system=None):
    """
    Prepare an attribute tree by replacing string attribute names with actual objects.

    Takes a hierarcbhical structure of nested lists where terminal elements are dictionaries
    containing at least an "attr" key. Returns a deep copy of this structure where string
    attribute names are replaced with the corresponding variable or state objects.

    Args:
        attr_tree: Hierarchical structure of lists and dictionaries containing attribute specifications
        obj_default (pyc.CComponent, optional): Default component object to use when "obj" key is not
            specified in dictionary elements. If None, each dictionary must contain an "obj" key.
        system (pyc.CSystem, optional): System object used to resolve component names when "obj"
            contains a string reference. Required when obj references are strings.

    Returns:
        Deep copy of attr_tree with string attributes replaced by objects

    Raises:
        ValueError: If an attribute name is not found in variables or states, or if required
            parameters are missing

    Examples:
        Basic usage with obj_default:
        >>> component = pyc_system.comp["pump_01"]
        >>> attr_tree = [{"attr": "flow_rate", "operator": ">=", "value": 10}]
        >>> processed_tree = prepare_attr_tree(attr_tree, obj_default=component)

        Usage with explicit obj references:
        >>> attr_tree = [
        ...     {"attr": "pressure", "obj": pump_component, "operator": ">", "value": 5},
        ...     {"attr": "temperature", "obj": "heater_01", "operator": "<=", "value": 100}
        ... ]
        >>> processed_tree = prepare_attr_tree(attr_tree, system=pyc_system)

        Complex nested structure:
        >>> attr_tree = [
        ...     [
        ...         {"attr": "state_active", "obj": component1},
        ...         {"attr": "flow_rate", "obj": component2, "operator": ">=", "value": 0}
        ...     ],
        ...     [{"attr": "temperature", "operator": "<", "value": 80}]
        ... ]
        >>> processed_tree = prepare_attr_tree(attr_tree, obj_default=default_comp, system=sys)
    """

    # Make a deep copy of attr_tree
    attr_tree_copy = cod3s_deepcopy(attr_tree)

    def process_element(element):
        """Recursively process elements in the tree structure."""
        if isinstance(element, list):
            # Process each element in the list
            for item in element:
                process_element(item)
        elif isinstance(element, dict):
            # Process dictionary elements
            if "attr" in element:
                if isinstance(element["attr"], str):
                    attr_name = element["attr"]

                    obj = element.get("obj", obj_default)

                    if obj:
                        # obj = element["obj"]
                        if isinstance(obj, str):
                            if system and isinstance(system, pyc.CSystem):
                                obj = system.comp[obj]
                            else:
                                raise ValueError(
                                    "system argument is required in this case and must be of type pyc.CSystem"
                                )

                        if not isinstance(obj, pyc.CComponent):
                            raise ValueError(
                                "Key 'obj' must contain an object of type pyc.CComponent"
                            )
                    else:
                        raise ValueError(
                            "'attr' key provided as a string, you must reference the related object as the value of key 'obj'"
                        )
                    # Get variable and state names for lookup
                    variable_names = [v.basename() for v in obj.variables()]
                    state_names = [s.basename() for s in obj.states()]

                    # Check if it's a variable
                    if attr_name in variable_names:
                        element["attr"] = obj.variable(attr_name)
                    # Check if it's a state
                    elif attr_name in state_names:
                        element["attr"] = obj.state(attr_name)
                    elif hasattr(obj, attr_name):
                        element["attr"] = getattr(obj, attr_name)
                    else:
                        raise ValueError(
                            f"{attr_name} must be a variable or a state or an attribute of {repr(obj)}"
                        )
                if isinstance(element["attr"], pyc.IVariable):
                    element["attr_val_name"] = "value"
                elif isinstance(element["attr"], pyc.IState):
                    element["attr_val_name"] = "isActive"
                else:
                    raise ValueError(
                        f"Attribute type {type(element['attr'])} not supported"
                    )
            else:
                raise ValueError(f"Element {element} must have a key 'attr'")

            # Recursively process other dictionary values
            for value in element.values():
                if isinstance(value, (list, dict)):
                    process_element(value)

    # Scan depth first attr_tree_copy and process as requested
    process_element(attr_tree_copy)

    return attr_tree_copy


if __name__ == "__main__":
    import doctest

    doctest.testmod()

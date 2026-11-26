"""Parsing of condition, inequality and quantile specifications.

Pure helpers: they read the textual or nested-list forms a study carries
and never touch an engine object.
"""

import operator
import re


# TODO: Why not uniformizing it using cod3s.utils.get_operator_function ?
def parse_inequality(input_string, default_ope=">="):

    if input_string is None:
        return None, None

    if isinstance(input_string, float):
        return input_string, default_ope

    # Mapping from string operators to the respective functions in the operator module
    # WARNING NOTE: Here key ordering matters for the following comparisons
    operator_map = {
        "<=": operator.le,
        ">=": operator.ge,
        "<": operator.lt,
        ">": operator.gt,
    }

    # Iterate over the operators to find which one is in the input string
    for op_str in operator_map:
        if input_string.startswith(op_str):
            # Extract the number part after the operator
            try:
                number = float(input_string[len(op_str) :].strip())
                return number, operator_map[op_str]
            except ValueError:
                raise ValueError("Invalid number format in input string")

    raise ValueError("Invalid input format or unsupported operator")


def parse_quantile(quantile_string, return_pct=False):
    """
    Parse a string in the form 'qle(q1, q2, ..., qn)' or 'qgt(q1, q2, ..., qn)' and return a list of float values [q1, q2, ..., qn].

    Args:
        quantile_string (str): A string in the format 'qle(q1, q2, ..., qn)' or 'qgt(q1, q2, ..., qn)' where q1, q2, ..., qn are float values.
        return_pct (bool, optional): If True, return percentiles instead of quantiles. Defaults to False.

    Returns:
        list: A list of float values extracted from the input string. If return_pct is True, values are multiplied by 100.

    Raises:
        ValueError: If the input string format is invalid or if any value can't be converted to float.

    Examples:
        >>> parse_quantile("qle(0.1, 0.5, 0.9)")
        [0.1, 0.5, 0.9]

        >>> parse_quantile("qgt(0.25, 0.75)")
        [0.25, 0.75]

        >>> parse_quantile("qle(0.1)")
        [0.1]

        >>> parse_quantile("qgt()")
        []

        >>> parse_quantile("qle(0.1, 0.2, 0.3, 0.4, 0.5)")
        [0.1, 0.2, 0.3, 0.4, 0.5]

        >>> parse_quantile("qle(0.1, 0.5, 0.9)", return_pct=True)
        [10.0, 50.0, 90.0]

        >>> parse_quantile("qgt(invalid)")
        Traceback (most recent call last):
            ...
        ValueError: could not convert string to float: 'invalid'

        >>> parse_quantile("invalid_format")
        Traceback (most recent call last):
            ...
        ValueError: Invalid quantile string format. Expected 'qle(q1, q2, ..., qn)' or 'qgt(q1, q2, ..., qn)'
    """
    match = re.search(r"q(?:le|gt)\((.*?)\)", quantile_string)

    if not match:
        raise ValueError(
            "Invalid quantile string format. Expected 'qle(q1, q2, ..., qn)' or 'qgt(q1, q2, ..., qn)'"
        )

    content = match.group(1).strip()
    if content:
        quantiles = [float(q.strip()) for q in content.split(",")]
        if return_pct:
            quantiles = [q * 100 for q in quantiles]
    else:
        quantiles = []

    return quantiles


def sanitize_cond_format(cond):

    if isinstance(cond, dict):
        cond = [[cond]]
    else:
        if isinstance(cond, list):
            if all([isinstance(c, list) for c in cond]):
                if any([any([not isinstance(ci, dict) for ci in co]) for co in cond]):
                    raise ValueError(
                        "Condition specification must be a list of list of dict"
                    )
            elif all([isinstance(c, dict) for c in cond]):
                # Just add the second level of list
                cond = [cond]
            else:
                raise ValueError(
                    "Condition specification must be a list of list of dict"
                )

    return cond

"""Naming of common-cause combinations and per-order parameters.

Pure helpers shared by every engine: the ``__cc_<i>_<j>`` suffix that
identifies the subset of targets a transition hits, and the per-order
parameter names ``<base>__<order>_o_<order_max>``.
"""

DEFAULT_ORDER_PARAM_PREFIX = "__{order}_o_{order_max}"
DEFAULT_CC_TRANS_PREFIX = "__cc_{target_comb_u}"


def order_param_name(base, order, order_max, fmt=DEFAULT_ORDER_PARAM_PREFIX):
    """Return the per-order parameter variable name.

    Single-target FMs (``order_max == 1``) keep the bare ``base`` name
    (no suffix), matching the historical ObjFM behaviour.
    """
    if order_max <= 1:
        return base
    return base + fmt.format(order=order, order_max=order_max)


def cc_comb_suffix(
    target_set_idx,
    order_max,
    trans_name_prefix=DEFAULT_CC_TRANS_PREFIX,
    trans_name_prefix_fun=None,
):
    """Return the combination suffix appended to automaton/state names.

    ``target_set_idx`` holds 0-based target indices; the rendered
    ``target_comb*`` fields are 1-based (sequence-trace convention:
    ``occ__cc_1_2`` = targets 1 and 2 together). Returns ``""`` for
    single-target FMs (no combination namespace needed).

    ``trans_name_prefix_fun`` (callable) takes precedence over the
    format-string ``trans_name_prefix``; both receive the same fields.
    """
    if order_max <= 1:
        return ""
    order = len(target_set_idx)
    target_comb = "".join([str(i + 1) for i in target_set_idx])
    target_comb_u = "_".join([str(i + 1) for i in target_set_idx])
    target_binary = "".join(
        ["1" if i in target_set_idx else "0" for i in range(order_max)]
    )
    if callable(trans_name_prefix_fun):
        return trans_name_prefix_fun(
            target_set_idx=target_set_idx,
            target_comb=target_comb,
            target_binary=target_binary,
            target_comb_u=target_comb_u,
            order=order,
            order_max=order_max,
        )
    return trans_name_prefix.format(
        target_comb=target_comb,
        target_binary=target_binary,
        target_comb_u=target_comb_u,
        order=order,
        order_max=order_max,
    )


def factorize_target_names(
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
    >>> factorize_target_names(["pump1", "pump2", "pump3"])
    "pumpX"

    >>> factorize_target_names(["motor_A1", "motor_B1"])
    "motor_X1"

    >>> factorize_target_names(["component1", "very_long_name"])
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

"""Project files as earlier versions of Flexus wrote them, for the tests that open them."""

import copy


def as_version(data, version):
    """``data``, the document that native_json.to_dict makes of a project with one load case, as
    file version ``version``, 1 to 4, had it: the loads and the self-weight in no load case, and
    below 3 no units, and below 2 no studies."""
    data = copy.deepcopy(data)
    data["version"] = version
    (case,), combinations = data.pop("load_cases"), data.pop("combinations")
    assert not combinations and "generated_with" not in data, "it had no combinations"
    data["settings"]["self_weight"] = case["self_weight"]
    data["node_loads"], data["member_loads"] = case["node_loads"], case["member_loads"]
    for study in data["studies"]:
        study.pop("loads", None)
    if version < 3:
        data["units"] = data.pop("base_units")
    if version < 2:
        del data["studies"]
    return data

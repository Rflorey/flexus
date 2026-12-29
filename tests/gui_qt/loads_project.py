"""The load cases and combinations that the loads' boards show (Generate and StudyLoads .dc.html
in docs/design/mockups), put into a project."""

from flexus.core import combinations
from flexus.core.model.loads import LoadCase


def board_cases(project):
    """Self-weight (dead), Crowd 5 kN/m² (live, where people gather) and Wind."""
    first = next(iter(project.load_cases))
    project.update_load_case(first, LoadCase("Self-weight", "dead", self_weight=True))
    project.add_load_case(LoadCase("Crowd 5 kN/m²", "live", category="C"))
    project.add_load_case(LoadCase("Wind", "wind"))
    return project


def board_combinations(project):
    """board_cases, and the 15 combinations EN 1990, 6.10, makes of them."""
    board_cases(project)
    project.replace_generated(combinations.generate(
        project.load_cases, combinations.Options()).combinations, combinations.Options())
    return project

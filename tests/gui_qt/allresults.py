"""The window's studies as the tests of U3 to U6 knew them, one analysis with three parts: the
default project's studies have the ids 1, 2 and 3 (Static, Modal, Buckling), and all_results
puts the results of the three together, as one Results, once Run all has run them."""

from flexus.app import reports

STATIC, MODAL, BUCKLING = 1, 2, 3
IDS = {"static": STATIC, "modal": MODAL, "buckling": BUCKLING}


def all_results(window):
    """The results of the window's session's studies 1, 2 and 3 as one Results, or None if none
    has any. Where a kind has several studies, the first's."""
    session = window.session
    parts = {kind: session.results_of(sid) for kind, sid in IDS.items()}
    if not any(part is not None for part in parts.values()):
        return None
    mesh = next(part.mesh for part in parts.values() if part is not None)
    merged = reports.Results(mesh)
    for kind, part in parts.items():
        if part is not None:
            setattr(merged, kind, getattr(part, kind))
            merged.notes.extend(n for n in part.notes if n not in merged.notes)
    return merged


def give_results(window, results):
    """Hand the session ``results`` as its three studies' own, as results that come another
    way (undo will bring them back) would be: whichever study is current shows them."""
    for sid in IDS.values():
        window.session.set_study_results(sid, results)

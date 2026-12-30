"""The input tabs of the desktop app: a table of items, with a form to add and change them."""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from dataclasses import replace
from tkinter import messagebox, ttk

from ..app import templates
from ..app.tables import SHAPE_TEXT
from ..core import units
from ..core.dofs import DOF_NAMES
from ..core.model.project import (SHAPE_PARAMS, MaterialDef, MemberDef, MemberLoad, NodeLoad,
                                  ProjectError, SectionDef, support_type)
from ..core.sections import NEW_SHAPES
from ..core.sections import properties as section_properties

RELEASE_LABELS = {
    "none": "None (rigid)",
    "start": "Pin at start",
    "end": "Pin at end",
    "both": "Pin at both ends",
}
SHAPE_LABELS = {
    "rectangle": "Rectangle (solid)",
    "circle": "Circle (solid)",
    "pipe": "Pipe (round tube)",
    "general": "General (type in properties)",
}
#: The shapes this window shows but can't change, as the new app names them: it edits them.
OTHER_SHAPES = {shape: SHAPE_TEXT[shape] for shape in NEW_SHAPES}
#: What the form says of a section of one of them.
OTHER_NOTE = ("This window shows this section but can't change it: edit its shape and sizes in "
              "the new Flexus app.")
AXES_LABELS = {"global": "Global (X, Y, Z)", "local": "Member (x, y, z)"}


def _key_for(labels, text, default):
    return next((k for k, v in labels.items() if v == text), default)


class Editor(ttk.Frame):
    """A table of one kind of item, with a form underneath to add, change and delete them.

    Subclasses describe the table (``columns``, ``rows``), build the form
    (``build_form``), move values between the form and the project
    (``load_form``, ``clear_form``, ``add``, ``update``, ``delete``), and may
    adjust choices that depend on the rest of the project (``refresh_choices``).
    """

    title = ""
    form_title = ""
    noun = "item"
    hint = ""
    columns = ()        # (heading, width at 100% scaling, anchor)
    table_rows = 7
    highlight_kind = None

    def __init__(self, master, app):
        super().__init__(master, padding=app.px(8))
        self.app = app
        self.vars = {}
        self.widgets = {}
        self.keys = {}
        self.selected = None
        self.hint_label = None
        if self.hint:
            self.hint_label = ttk.Label(self, text=self.hint, style="Hint.TLabel", justify="left")
            self.hint_label.pack(side="top", fill="x", pady=(0, app.px(6)))
        # Pack from the bottom up and the table last, so that on a short screen the
        # table shrinks and the form and its buttons stay whole.
        self.message = ttk.Label(self, style="Error.TLabel", justify="left")
        self.message.pack(side="bottom", fill="x", pady=(app.px(4), 0))
        self._build_buttons()
        form = ttk.LabelFrame(self, text=self.form_title, padding=app.px(8))
        form.pack(side="bottom", fill="x", pady=(app.px(8), 0))
        self.build_form(form)
        self._build_table()
        self.bind("<Configure>", self._wrap_text)
        self.refresh()
        self.clear_form()

    # ---- layout -----------------------------------------------------------------------
    def _build_table(self):
        frame = ttk.Frame(self)
        frame.pack(side="top", fill="both", expand=True)
        ids = [f"c{i}" for i in range(len(self.columns))]
        self.tree = ttk.Treeview(frame, columns=ids, show="headings", selectmode="browse",
                                 height=self.table_rows)
        font = tkfont.nametofont("TkHeadingFont")
        for cid, (heading, width, anchor) in zip(ids, self.columns, strict=True):
            # Columns share out any spare width, and scroll rather than squash.
            width = max(self.app.px(width), font.measure(heading) + self.app.px(14))
            self.tree.heading(cid, text=heading, anchor=anchor)
            self.tree.column(cid, width=width, minwidth=width, anchor=anchor, stretch=True)
        down = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        across = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=down.set, xscrollcommand=across.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        down.grid(row=0, column=1, sticky="ns")
        across.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Delete>", lambda _e: self.on_delete())

    def _build_buttons(self):
        row = ttk.Frame(self)
        row.pack(side="bottom", fill="x", pady=(self.app.px(8), 0))
        ttk.Button(row, text="Add", command=self.on_add).pack(side="left")
        ttk.Button(row, text="Update", command=self.on_update).pack(side="left",
                                                                    padx=self.app.px(6))
        ttk.Button(row, text="Delete", command=self.on_delete).pack(side="left")
        ttk.Button(row, text="Clear form", command=self.on_clear).pack(side="right")

    def _wrap_text(self, event):
        width = max(event.width - self.app.px(24), self.app.px(200))
        self.message.configure(wraplength=width)
        if self.hint_label is not None:
            self.hint_label.configure(wraplength=width)

    def field(self, parent, name, label, row, col=0, unit="", kind="entry", values=(),
              width=12, editable=False):
        """Add a labelled input to the form grid. ``col`` picks one of the side-by-side columns."""
        px = self.app.px
        ttk.Label(parent, text=label).grid(row=row, column=2 * col, sticky="w",
                                           padx=(px(20) if col else 0, px(8)), pady=px(2))
        cell = ttk.Frame(parent)  # keeps the unit right beside its box
        cell.grid(row=row, column=2 * col + 1, sticky="w", pady=px(2))
        if kind == "check":
            var = tk.BooleanVar(value=False)
            widget = ttk.Checkbutton(cell, variable=var)
        else:
            var = tk.StringVar()
            if kind == "combo":
                widget = ttk.Combobox(cell, textvariable=var, values=list(values), width=width,
                                      state="normal" if editable else "readonly")
            else:
                widget = ttk.Entry(cell, textvariable=var, width=width)
            widget.bind("<Return>", lambda _e: self.on_enter())
        widget.pack(side="left")
        if unit:
            ttk.Label(cell, text=unit, style="Hint.TLabel").pack(side="left", padx=(px(4), 0))
        self.vars[name] = var
        self.widgets[name] = widget
        return widget

    def get(self, name):
        value = self.vars[name].get()
        return value.strip() if isinstance(value, str) else value

    def set(self, name, value):
        self.vars[name].set(value)

    # ---- table ------------------------------------------------------------------------
    def refresh(self):
        """Redraw the table from the project, keeping the selected row if it still exists."""
        self.refresh_choices()
        self.tree.delete(*self.tree.get_children())
        self.keys = {}
        chosen = None
        for key, values in self.rows():
            iid = self.tree.insert("", "end", values=list(values))
            self.keys[iid] = key
            if key == self.selected:
                chosen = iid
        if chosen is not None:
            self.tree.selection_set(chosen)
            self.tree.see(chosen)
            self.load_form(self.selected)
        elif self.selected is not None:
            self.selected = None
            self.clear_form()

    def reset(self):
        """Forget the selection and start a fresh form, for a newly opened project."""
        self.selected = None
        self.message.configure(text="")
        self.refresh()
        self.clear_form()

    def _on_select(self, _event=None):
        chosen = self.tree.selection()
        key = self.keys.get(chosen[0]) if chosen else None
        if key == self.selected:
            return
        self.selected = key
        if key is not None:
            self.load_form(key)
        self.message.configure(text="")
        self.app.set_highlight(*self.current_highlight())

    def current_highlight(self):
        if self.highlight_kind is None or self.selected is None:
            return None, None
        return self.highlight_kind, self.highlight_key(self.selected)

    def highlight_key(self, key):
        return key

    # ---- actions ----------------------------------------------------------------------
    def on_enter(self):
        if self.selected is None:
            self.on_add()
        else:
            self.on_update()

    def on_add(self):
        try:
            key = self.add()
        except (ProjectError, ValueError) as exc:
            self.show_error(exc)
            return
        self.selected = None
        self.message.configure(text="")
        self.app.project_changed(f"Added {self.noun} {key}.")
        self.after_add(key)

    def on_update(self):
        if self.selected is None:
            self.show_error(f"Select a row in the table to change it, or press Add for a new "
                            f"{self.noun}.")
            return
        try:
            key = self.update(self.selected)
        except (ProjectError, ValueError) as exc:
            self.show_error(exc)
            return
        self.selected = key
        self.message.configure(text="")
        self.app.project_changed(f"Updated {self.noun} {key}.")

    def on_delete(self):
        if self.selected is None:
            self.show_error("Select a row in the table to delete it.")
            return
        key = self.selected
        try:
            if not self.delete(key):
                return
        except ProjectError as exc:
            self.show_error(exc)
            return
        self.selected = None
        self.message.configure(text="")
        self.app.project_changed(f"Deleted {self.noun} {key}.")
        self.clear_form()

    def on_clear(self):
        self.selected = None
        chosen = self.tree.selection()
        if chosen:
            self.tree.selection_remove(chosen)
        self.message.configure(text="")
        self.clear_form()
        self.app.set_highlight(None, None)

    def show_error(self, exc):
        self.message.configure(text=str(exc))
        self.bell()

    # ---- hooks for subclasses -----------------------------------------------------------
    def build_form(self, frame):
        raise NotImplementedError

    def rows(self):
        raise NotImplementedError

    def load_form(self, key):
        raise NotImplementedError

    def clear_form(self):
        raise NotImplementedError

    def add(self):
        raise NotImplementedError

    def update(self, old):
        raise NotImplementedError

    def delete(self, key):
        raise NotImplementedError

    def after_add(self, key):
        self.clear_form()

    def refresh_choices(self):
        pass

    def _set_node_choices(self, *names):
        nodes = [str(n) for n in self.app.project.nodes]
        for name in names:
            self.widgets[name].configure(values=nodes)


class NodesTab(Editor):
    title = "Nodes"
    form_title = "Node"
    noun = "node"
    highlight_kind = "node"
    hint = "Nodes are the joints of the frame. Coordinates are in metres, and Z points up."
    columns = (("Node", 64, "center"), ("X (m)", 96, "e"), ("Y (m)", 96, "e"), ("Z (m)", 96, "e"))

    def build_form(self, f):
        self.field(f, "id", "Node number", 0, width=8)
        for row, axis in enumerate("xyz", 1):
            self.field(f, axis, axis.upper(), row, unit="m")

    def rows(self):
        for nid, xyz in self.app.project.nodes.items():
            yield nid, (nid, *(units.fmt(v, 6) for v in xyz))

    def load_form(self, nid):
        self.set("id", nid)
        for axis, value in zip("xyz", self.app.project.nodes[nid], strict=True):
            self.set(axis, units.field_text(value))

    def clear_form(self):
        self.set("id", self.app.project.next_node_id())
        for axis in "xyz":
            self.set(axis, "0")

    def _read(self):
        return self.get("id"), tuple(units.parse(self.get(a), a.upper()) for a in "xyz")

    def add(self):
        return self.app.project.add_node(*self._read())

    def update(self, old):
        return self.app.project.update_node(old, *self._read())

    def delete(self, nid):
        also = self.app.project.node_dependents(nid)
        if also and not messagebox.askyesno(
                "Delete node", f"Deleting node {nid} also deletes:\n\n"
                + "\n".join(f"  • {item}" for item in also) + "\n\nContinue?", parent=self):
            return False
        self.app.project.delete_node(nid)
        return True

    def after_add(self, nid):
        self.set("id", self.app.project.next_node_id())


class MembersTab(Editor):
    title = "Members"
    form_title = "Member"
    noun = "member"
    highlight_kind = "member"
    hint = ("Members are straight beams between two nodes. Each one's local x axis runs from its "
            "start node to its end node.")
    columns = (("Member", 58, "center"), ("Start", 46, "center"), ("End", 46, "center"),
               ("Length (m)", 72, "e"), ("Section", 100, "w"), ("Material", 100, "w"),
               ("Pinned ends", 80, "w"), ("Roll (°)", 54, "e"), ("Shear", 46, "center"))

    def build_form(self, f):
        self.field(f, "id", "Member number", 0, width=8)
        self.field(f, "start", "Start node", 1, kind="combo", editable=True, width=8)
        self.field(f, "end", "End node", 1, col=1, kind="combo", editable=True, width=8)
        self.field(f, "section", "Section", 2, kind="combo", width=20)
        self.field(f, "material", "Material", 3, kind="combo", width=20)
        self.field(f, "releases", "End releases", 4, kind="combo",
                   values=RELEASE_LABELS.values(), width=20)
        self.field(f, "roll", "Roll angle", 5, unit="°", width=8)
        self.field(f, "shear", "Shear deformation", 6, kind="check")

    def refresh_choices(self):
        p = self.app.project
        self._set_node_choices("start", "end")
        self.widgets["section"].configure(values=list(p.sections))
        self.widgets["material"].configure(values=list(p.materials))

    def rows(self):
        p = self.app.project
        for mid, m in p.members.items():
            yield mid, (mid, m.start, m.end, units.fmt(p.member_length(mid), 5), m.section,
                        m.material, m.releases.capitalize(), units.fmt(m.roll),
                        "Yes" if m.shear else "")

    def load_form(self, mid):
        m = self.app.project.members[mid]
        for name, value in (("id", mid), ("start", m.start), ("end", m.end),
                            ("section", m.section), ("material", m.material),
                            ("releases", RELEASE_LABELS[m.releases]),
                            ("roll", units.field_text(m.roll)), ("shear", m.shear)):
            self.set(name, value)

    def clear_form(self):
        p = self.app.project
        nodes = list(p.nodes)
        self.set("id", p.next_member_id())
        self.set("start", nodes[0] if nodes else "")
        self.set("end", nodes[1] if len(nodes) > 1 else "")
        self.set("section", next(iter(p.sections), ""))
        self.set("material", next(iter(p.materials), ""))
        self.set("releases", RELEASE_LABELS["none"])
        self.set("roll", "0")
        self.set("shear", False)

    def _read(self):
        member = MemberDef(
            start=self.get("start"), end=self.get("end"), section=self.get("section"),
            material=self.get("material"),
            roll=units.parse(self.get("roll"), "The roll angle", default=0.0),
            releases=_key_for(RELEASE_LABELS, self.get("releases"), "none"),
            shear=bool(self.get("shear")))
        return self.get("id"), member

    def add(self):
        return self.app.project.add_member(*self._read())

    def update(self, old):
        return self.app.project.update_member(old, *self._read())

    def delete(self, mid):
        loads = len(self.app.project.loads_on("member", mid))  # in every load case
        if loads and not messagebox.askyesno(
                "Delete member", f"Member {mid} has {'a load' if loads == 1 else 'loads'}, which "
                "will be deleted too. Continue?", parent=self):
            return False
        self.app.project.delete_member(mid)
        return True

    def after_add(self, mid):
        p = self.app.project
        nodes = list(p.nodes)
        end = p.members[mid].end
        self.set("id", p.next_member_id())
        self.set("start", end)
        i = nodes.index(end)
        self.set("end", nodes[i + 1] if i + 1 < len(nodes) else "")


class SectionsTab(Editor):
    title = "Sections"
    form_title = "Section"
    noun = "section"
    highlight_kind = "members"
    hint = ("b (width) runs along a member's local y axis and h (depth) along local z. On "
            "horizontal and sloping members h is vertical; on vertical members it runs along X. "
            "Iy resists bending in the h direction.")
    columns = (("Name", 100, "w"), ("Shape", 70, "w"), ("Size", 112, "w"), ("A (mm²)", 64, "e"),
               ("Iy (10⁶ mm⁴)", 82, "e"), ("Iz (10⁶ mm⁴)", 82, "e"), ("J (10⁶ mm⁴)", 82, "e"))

    def build_form(self, f):
        self.field(f, "name", "Name", 0, width=24)
        box = self.field(f, "shape", "Shape", 1, kind="combo", values=SHAPE_LABELS.values(),
                         width=26)
        box.bind("<<ComboboxSelected>>", lambda _e: self._show_params())
        self.params = []
        for _ in range(6):
            var = tk.StringVar()
            cell = ttk.Frame(f)
            entry = ttk.Entry(cell, textvariable=var, width=14)
            entry.bind("<Return>", lambda _e: self.on_enter())
            entry.pack(side="left")
            unit = ttk.Label(cell, style="Hint.TLabel")
            unit.pack(side="left", padx=(self.app.px(4), 0))
            self.params.append((ttk.Label(f), cell, unit, var))
        self.note = ttk.Label(f, text=OTHER_NOTE, style="Hint.TLabel", wraplength=self.app.px(260))
        self.shown_shape = None

    def _shape(self):
        return _key_for(SHAPE_LABELS, self.get("shape"), "rectangle")

    def _show_params(self, values=None, other=False):
        """Show the inputs the chosen shape needs. Clears them when the shape changes. A
        section of a shape this window can't change (``other``) shows none, and a note."""
        shape = self._shape()
        if values is None and shape == self.shown_shape:
            return
        self.shown_shape = None if other else shape
        specs = () if other else SHAPE_PARAMS[shape]
        if other:
            self.note.grid(row=2, column=0, columnspan=2, sticky="w", pady=self.app.px(2))
        else:
            self.note.grid_remove()
        px = self.app.px
        for i, (label, cell, unit, var) in enumerate(self.params):
            if i < len(specs):
                key, text, quantity, required = specs[i]
                label.configure(text=text if required else f"{text} (optional)")
                unit.configure(text=units.unit(quantity))
                label.grid(row=2 + i, column=0, sticky="w", padx=(0, px(8)), pady=px(2))
                cell.grid(row=2 + i, column=1, sticky="w", pady=px(2))
                var.set((values or {}).get(key, ""))
            else:
                label.grid_remove()
                cell.grid_remove()
                var.set("")

    def rows(self):
        for name, s in self.app.project.sections.items():
            worked = section_properties(s)
            shape = (SHAPE_LABELS if s.shape in SHAPE_LABELS else OTHER_SHAPES)[s.shape]
            yield name, (name, shape.split(" (")[0], s.size_text(),
                         units.fmt_display("area", worked.A),
                         *(units.fmt_display("inertia", v)
                           for v in (worked.Iy, worked.Iz, worked.It)))

    def load_form(self, name):
        s = self.app.project.sections[name]
        self.set("name", name)
        if s.shape not in SHAPE_LABELS:
            self.set("shape", OTHER_SHAPES[s.shape])
            self._show_params({}, other=True)
            return
        self.set("shape", SHAPE_LABELS[s.shape])
        self._show_params({key: units.field_text(units.to_display(q, s.params[key]))
                           for key, _, q, _ in SHAPE_PARAMS[s.shape] if key in s.params})

    def clear_form(self):
        self.set("name", "")
        self.set("shape", SHAPE_LABELS["rectangle"])
        self._show_params({})

    def _other(self):
        """Whether the form shows a section of a shape this window can't change."""
        return self.get("shape") in OTHER_SHAPES.values()

    def _read(self, old=None):
        shape = self._shape()
        kept = self.app.project.sections.get(old)
        params = {}
        for (key, label, quantity, required), (_, _, _, var) in zip(SHAPE_PARAMS[shape],
                                                                    self.params,
                                                                    strict=False):
            text = var.get().strip()
            if text or required:
                params[key] = units.to_si(quantity, units.parse(text, label))
        if kept is None or kept.shape != shape:
            return self.get("name"), SectionDef(shape, params)
        # The project keeps the catalogue size only while the sizes are still that size's.
        return self.get("name"), SectionDef(shape, params, kept.size, kept.made)

    def add(self):
        if self._other():
            raise ProjectError(OTHER_NOTE)
        return self.app.project.add_section(*self._read())

    def update(self, old):
        if self._other():  # it can be renamed here, its shape and sizes kept
            kept = self.app.project.sections[old]
            return self.app.project.update_section(
                old, self.get("name"), replace(kept, params=dict(kept.params)))
        return self.app.project.update_section(old, *self._read(old))

    def delete(self, name):
        self.app.project.delete_section(name)
        return True

    def highlight_key(self, name):
        return tuple(self.app.project.section_users(name))


class MaterialsTab(Editor):
    title = "Materials"
    form_title = "Material"
    noun = "material"
    highlight_kind = "members"
    hint = ("Materials are linear-elastic and the same in every direction. Density is needed for "
            "self-weight and for natural frequencies.")
    columns = (("Name", 140, "w"), ("E (GPa)", 84, "e"), ("Poisson ν", 84, "e"),
               ("Density (kg/m³)", 120, "e"))

    def build_form(self, f):
        box = self.field(f, "preset", "Fill in from", 0, kind="combo",
                         values=templates.MATERIALS, width=24)
        box.bind("<<ComboboxSelected>>", lambda _e: self._use_preset())
        self.field(f, "name", "Name", 1, width=26)
        self.field(f, "E", "Young's modulus E", 2, unit="GPa")
        self.field(f, "nu", "Poisson's ratio ν", 3)
        self.field(f, "rho", "Density", 4, unit="kg/m³")

    def _use_preset(self):
        name = self.get("preset")
        material = templates.MATERIALS.get(name)
        if material is None:
            return
        self.set("name", name)
        self.set("E", units.field_text(units.to_display("modulus", material.E)))
        self.set("nu", units.field_text(material.nu))
        self.set("rho", units.field_text(material.rho))

    def rows(self):
        for name, m in self.app.project.materials.items():
            yield name, (name, units.fmt_display("modulus", m.E), units.fmt(m.nu),
                         units.fmt(m.rho))

    def load_form(self, name):
        m = self.app.project.materials[name]
        self.set("preset", "")
        self.set("name", name)
        self.set("E", units.field_text(units.to_display("modulus", m.E)))
        self.set("nu", units.field_text(m.nu))
        self.set("rho", units.field_text(m.rho))

    def clear_form(self):
        for name, value in (("preset", ""), ("name", ""), ("E", ""), ("nu", "0.3"), ("rho", "")):
            self.set(name, value)

    def _read(self, old=None):
        material = MaterialDef(
            E=units.to_si("modulus", units.parse(self.get("E"), "Young's modulus E")),
            nu=units.parse(self.get("nu"), "Poisson's ratio"),
            rho=units.parse(self.get("rho"), "Density", default=0.0))
        kept = self.app.project.materials.get(old)
        if kept is not None:  # this window has no fields for its grade and strengths
            material = replace(material, grade=kept.grade, strengths=kept.strengths)
        return self.get("name"), material

    def add(self):
        return self.app.project.add_material(*self._read())

    def update(self, old):
        return self.app.project.update_material(old, *self._read(old))

    def delete(self, name):
        self.app.project.delete_material(name)
        return True

    def highlight_key(self, name):
        return tuple(self.app.project.material_users(name))


class SupportsTab(Editor):
    title = "Supports"
    form_title = "Support"
    noun = "support"
    highlight_kind = "node"
    hint = ("Tick what each support holds: u is movement along an axis and r is rotation about "
            "it. Fixed holds everything. Pinned holds movement but lets the node turn.")
    columns = (("Node", 64, "center"), ("Type", 80, "w"),
               *((dof, 44, "center") for dof in DOF_NAMES))

    def build_form(self, f):
        px = self.app.px
        self.field(f, "node", "Node", 0, kind="combo", editable=True, width=8)
        ticks = ttk.Frame(f)
        ticks.grid(row=1, column=0, columnspan=6, sticky="w", pady=(px(6), px(2)))
        ttk.Label(ticks, text="Holds").pack(side="left", padx=(0, px(8)))
        for dof in DOF_NAMES:
            self.vars[dof] = tk.BooleanVar(value=False)
            ttk.Checkbutton(ticks, text=dof, variable=self.vars[dof]).pack(side="left",
                                                                           padx=(0, px(6)))
        quick = ttk.Frame(f)
        quick.grid(row=2, column=0, columnspan=6, sticky="w", pady=(px(4), 0))
        ttk.Label(quick, text="Quick set").pack(side="left", padx=(0, px(8)))
        for text, dofs in (("Fixed", DOF_NAMES), ("Pinned", ("ux", "uy", "uz")),
                           ("Roller (Z)", ("uz",)), ("None", ())):
            ttk.Button(quick, text=text, command=lambda d=dofs: self._tick(d)).pack(
                side="left", padx=(0, px(4)))

    def _tick(self, dofs):
        for dof in DOF_NAMES:
            self.vars[dof].set(dof in dofs)

    def refresh_choices(self):
        self._set_node_choices("node")
        if self.hint_label is not None:
            extra = (" Planar frame mode already holds uy, rx and rz at every node."
                     if self.app.project.settings.planar else "")
            self.hint_label.configure(text=self.hint + extra)

    def rows(self):
        planar = self.app.project.settings.planar
        for n, dofs in self.app.project.supports.items():
            yield n, (n, support_type(dofs, planar), *("✓" if d in dofs else "" for d in DOF_NAMES))

    def load_form(self, n):
        self.set("node", n)
        self._tick(self.app.project.supports[n])

    def clear_form(self):
        p = self.app.project
        free = [n for n in p.nodes if n not in p.supports]
        self.set("node", free[0] if free else "")
        self._tick(DOF_NAMES)

    def _read(self):
        return self.get("node"), [d for d in DOF_NAMES if self.vars[d].get()]

    def add(self):
        return self.app.project.add_support(*self._read())

    def update(self, old):
        return self.app.project.update_support(old, *self._read())

    def delete(self, n):
        self.app.project.delete_support(n)
        return True


class NodeLoadsTab(Editor):
    title = "Point loads"
    form_title = "Point load at a node"
    noun = "point load at node"
    highlight_kind = "node"
    hint = ("Forces in kN and moments in kN·m, applied at nodes in the global directions. Z "
            "points up, so a downward load has a negative Fz. Self-weight is switched on in the "
            "toolbar.")
    columns = (("Node", 60, "center"), ("Fx (kN)", 72, "e"), ("Fy (kN)", 72, "e"),
               ("Fz (kN)", 72, "e"), ("Mx (kN·m)", 82, "e"), ("My (kN·m)", 82, "e"),
               ("Mz (kN·m)", 82, "e"))

    def build_form(self, f):
        self.field(f, "node", "Node", 0, kind="combo", editable=True, width=8)
        for row, axis in enumerate("xyz", 1):
            self.field(f, f"f{axis}", f"F{axis}", row, unit="kN", width=10)
            self.field(f, f"m{axis}", f"M{axis}", row, col=1, unit="kN·m", width=10)

    def refresh_choices(self):
        self._set_node_choices("node")

    def rows(self):
        for n, load in self.app.project.node_loads.items():
            yield n, (n, *(units.fmt_display("force", v) for v in (load.fx, load.fy, load.fz)),
                      *(units.fmt_display("moment", v) for v in (load.mx, load.my, load.mz)))

    def load_form(self, n):
        load = self.app.project.node_loads[n]
        self.set("node", n)
        for axis in "xyz":
            self.set(f"f{axis}", units.field_text(units.to_display("force",
                                                                   getattr(load, f"f{axis}"))))
            self.set(f"m{axis}", units.field_text(units.to_display("moment",
                                                                   getattr(load, f"m{axis}"))))

    def clear_form(self):
        nodes = list(self.app.project.nodes)
        self.set("node", nodes[-1] if nodes else "")
        for axis in "xyz":
            self.set(f"f{axis}", "")
            self.set(f"m{axis}", "")

    def _read(self):
        values = {}
        for axis in "xyz":
            for kind, quantity in (("f", "force"), ("m", "moment")):
                name = f"{kind}{axis}"
                label = f"{kind.upper()}{axis}"
                values[name] = units.to_si(quantity, units.parse(self.get(name), label,
                                                                 default=0.0))
        return self.get("node"), NodeLoad(**values)

    def add(self):
        return self.app.project.add_node_load(*self._read())

    def update(self, old):
        return self.app.project.update_node_load(old, *self._read())

    def delete(self, n):
        self.app.project.delete_node_load(n)
        return True


class MemberLoadsTab(Editor):
    title = "Member loads"
    form_title = "Uniform load along a member"
    noun = "uniform load on member"
    highlight_kind = "member"
    hint = ("Loads spread evenly along whole members, in kN per metre. In global directions a "
            "downward load has a negative wz. Member directions use the member's own x, y and z "
            "axes, so the load turns with the member.")
    columns = (("Member", 64, "center"), ("wx (kN/m)", 80, "e"), ("wy (kN/m)", 80, "e"),
               ("wz (kN/m)", 80, "e"), ("Axes", 120, "w"))

    def build_form(self, f):
        self.field(f, "member", "Member", 0, kind="combo", editable=True, width=8)
        for row, axis in enumerate("xyz", 1):
            self.field(f, f"w{axis}", f"w{axis}", row, unit="kN/m", width=10)
        self.field(f, "axes", "Directions", 1, col=1, kind="combo", values=AXES_LABELS.values(),
                   width=18)

    def refresh_choices(self):
        self.widgets["member"].configure(values=[str(m) for m in self.app.project.members])

    def rows(self):
        for mid, load in self.app.project.member_loads.items():
            yield mid, (mid, *(units.fmt_display("line_load", v)
                               for v in (load.wx, load.wy, load.wz)), AXES_LABELS[load.axes])

    def load_form(self, mid):
        load = self.app.project.member_loads[mid]
        self.set("member", mid)
        for axis in "xyz":
            self.set(f"w{axis}", units.field_text(units.to_display("line_load",
                                                                   getattr(load, f"w{axis}"))))
        self.set("axes", AXES_LABELS[load.axes])

    def clear_form(self):
        members = list(self.app.project.members)
        self.set("member", members[0] if members else "")
        for axis in "xyz":
            self.set(f"w{axis}", "")
        self.set("axes", AXES_LABELS["global"])

    def _read(self):
        values = {f"w{a}": units.to_si("line_load", units.parse(self.get(f"w{a}"), f"w{a}",
                                                                default=0.0)) for a in "xyz"}
        axes = _key_for(AXES_LABELS, self.get("axes"), "global")
        return self.get("member"), MemberLoad(**values, axes=axes)

    def add(self):
        return self.app.project.add_member_load(*self._read())

    def update(self, old):
        return self.app.project.update_member_load(old, *self._read())

    def delete(self, mid):
        self.app.project.delete_member_load(mid)
        return True


TABS = (NodesTab, MembersTab, SectionsTab, MaterialsTab, SupportsTab, NodeLoadsTab,
        MemberLoadsTab)

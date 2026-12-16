"""What any user interface needs apart from drawing.

flexus.app.session keeps the project being edited: its file, whether it has unsaved
changes, and its latest results. flexus.app.reports solves a project and reports its
results per node and member: the tables, the summary and the CSV export.
flexus.app.templates holds a blank project, material presets and the worked examples.
flexus.app.help holds the help texts: the quick start, the units and axes, and About.
flexus.app.jobs runs analyses in the background, with progress and cancel, and
flexus.app.analysis holds the analyses it runs. Undo comes later.
flexus.app.viz turns a project and its results into what a 3D view draws, as plain
arrays, and finds what is under the pointer, and flexus.app.views has the rules of a 3D
view of results: which there are, and what each says.
"""

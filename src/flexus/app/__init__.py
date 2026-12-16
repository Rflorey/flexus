"""What any user interface needs apart from drawing.

flexus.app.session keeps the project being edited: its file, whether it has unsaved
changes, and its latest results. flexus.app.reports solves a project and reports its
results per node and member: the tables, the summary and the CSV export.
flexus.app.templates holds a blank project, material presets and the worked examples.
flexus.app.jobs runs analyses in the background, with progress and cancel. Undo comes later.
"""

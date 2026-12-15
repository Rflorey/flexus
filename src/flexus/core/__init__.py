"""What every Flexus engine shares: dof names, member axes, the linear solvers, display
units, and the project model that the desktop app edits.

core imports nothing else from Flexus, so every engine can build on it, and it reads and
writes no files: flexus.io does that.
"""

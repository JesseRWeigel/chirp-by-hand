# Present so `unittest discover -s tests -t <root>` can import the package when the working
# directory is somewhere else entirely. Without it discovery raises
# "Start directory is not importable", and the suite silently only works in place.

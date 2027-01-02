# A job for --background: print every graph kind. build.ps1 compares the built program with the source.
print(" ".join(sorted(k["kind"] for k in xy.plot_kinds())))

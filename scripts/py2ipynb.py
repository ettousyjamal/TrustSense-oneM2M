"""Convert a percent-format .py (# %% cells) to .ipynb. Stdlib only."""
import json, sys, re

def convert(src, dst):
    cells, cur, kind = [], [], "code"
    def flush():
        if any(l.strip() for l in cur):
            lines = cur[:]
            if kind == "markdown":
                lines = [re.sub(r"^# ?", "", l) for l in lines]
            while lines and not lines[-1].strip():
                lines.pop()
            src_lines = [l + "\n" for l in lines]
            if src_lines: src_lines[-1] = src_lines[-1].rstrip("\n")
            c = {"cell_type": kind, "metadata": {}, "source": src_lines}
            if kind == "code": c.update(outputs=[], execution_count=None)
            cells.append(c)
    for line in open(src).read().splitlines():
        if line.startswith("# %%"):
            flush(); cur.clear()
            kind = "markdown" if "[markdown]" in line else "code"
        else:
            cur.append(line)
    flush()
    nb = {"cells": cells, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}},
          "nbformat": 4, "nbformat_minor": 5}
    json.dump(nb, open(dst, "w"), indent=1)

if __name__ == "__main__":
    convert(sys.argv[1], sys.argv[2])

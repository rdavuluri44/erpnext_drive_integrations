"""Prints what each process of a program may do; ends with 1 when a page process is not sandboxed.  rights.py <pid>"""
import sys

import win

ours = [(p, win.kind(p), win.rights(p)) for p in win.tree(int(sys.argv[1]))]
for one in ours:
    print("  process", *one)
pages = [r for _, k, r in ours if k == "renderer"]
good = pages and all(r and r["integrity"] == "0x0" and r["restricting"] for r in pages)
print(("PASS" if good else "FAIL"), "every page process is sandboxed")
sys.exit(not good)

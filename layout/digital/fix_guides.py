#!/usr/bin/env python3
"""Move Metal5 route guides down to Metal3 (both horizontal); TT forbids Metal5.

This OpenROAD build's global router ignores layer limits, so its guides are edited
before detailed routing. Usage: python fix_guides.py in.guide out.guide
"""
import sys
src = open(sys.argv[1]).read()
n = src.count(" Metal5")
open(sys.argv[2], "w").write(src.replace(" Metal5", " Metal3"))
print(f"moved {n} Metal5 guides to Metal3")

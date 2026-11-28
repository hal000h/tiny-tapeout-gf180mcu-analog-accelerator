#!/usr/bin/env bash
# Build and verify the digital macro `dig`: Verilog/SPICE from sim/ -> OpenROAD P&R ->
# Magic DRC + extraction -> netgen LVS. Run from anywhere; outputs stay in this directory.
set -euo pipefail
cd "$(dirname "$0")"
source ../../tools/env.sh
export PDK_ROOT
python3 spice2v.py > dig.v
python3 spice2v.py --spice > dig.spice
python3 gen_tt_pins.py
~/eda/pnr/bin/openroad -no_init -exit flow.tcl > flow.log 2>&1
magic -dnull -noconsole -rcfile "$PDK_ROOT/gf180mcuD/libs.tech/magic/gf180mcuD.magicrc" mag_check.tcl > mag_check.log 2>&1
netgen -batch source lvs.tcl > lvs.log 2>&1
grep -c . route_drc.rpt >/dev/null && echo "router DRC: $(wc -l < route_drc.rpt) lines" || true
echo "magic $(grep DRC_TOTAL mag_check.log)"
grep "Final result" lvs_dig.out | tail -1
if grep -qE "(NEW|ROUTED) Metal5|Via4_" dig.def; then echo "ERROR: Metal5 used"; exit 1; fi
echo "no Metal5 in routes"

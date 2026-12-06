# OpenROAD flow for the digital macro `dig` (decoder, ring oscillator + divider, tie-lows).
# The macro spans the tile width at the top; its TT pins sit exactly under the template pins.
set R $::env(PDK_ROOT)/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0
set DIE_W 346.64
set DIE_H 37.44   ;# 8 rows of 3.92 um + 2.16 um top margin (top reads this)
read_lef $R/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef
read_lef $R/lef/gf180mcu_fd_sc_mcu7t5v0.lef
read_liberty $R/lib/gf180mcu_fd_sc_mcu7t5v0__tt_025C_3v30.lib
read_verilog dig.v
link_design dig

# Floorplan: 8 rows; rows run under the left-edge power straps so the rails connect there.
initialize_floorplan -die_area "0 0 $DIE_W $DIE_H" -core_area "0.56 3.92 [expr $DIE_W - 0.56] [expr 9*3.92]" -site GF018hv5v_mcu_sc7
make_tracks

# Well taps: the 7-track cells don't tie their own wells (VNW/VPW pins), so filltie
# taps go in every 20 um, with endcaps at row ends.
tapcell -distance 20 -tapcell_master gf180mcu_fd_sc_mcu7t5v0__filltie -endcap_master gf180mcu_fd_sc_mcu7t5v0__endcap

# Power: cell rails on Metal1; Metal4 straps (this pdngen alternates nets at half the pitch:
# VDPWR centred at x = 3.84 um, VGND at x = 342.6 um, right of the last top pin), so the
# analog row below can use the whole width between them.
# The top level continues them as TT's full-height power stripes.
add_global_connection -net VDPWR -pin_pattern {^VDD$} -power
add_global_connection -net VDPWR -pin_pattern {^VNW$}
add_global_connection -net VGND -pin_pattern {^VSS$} -ground
add_global_connection -net VGND -pin_pattern {^VPW$}

set_voltage_domain -name CORE -power VDPWR -ground VGND
define_pdn_grid -name core -voltage_domains CORE
add_pdn_stripe -grid core -layer Metal1 -followpins -width 0.6
add_pdn_stripe -grid core -layer Metal4 -width 2.0 -pitch 677.52 -offset 3.28 -starts_with POWER
add_pdn_connect -grid core -layers {Metal1 Metal4}
pdngen
# The top level runs TT's VDPWR/VGND stripes (metal4) through the whole macro height, including
# the margins outside the core where these straps stop; keep the router's metal4 out of both
# strap columns over the full die height so nothing it routes there can touch a stripe.
foreach x {3.84 342.6} {
  odb::dbObstruction_create [ord::get_db_block] [[[ord::get_db] getTech] findLayer Metal4] \
    [ord::microns_to_dbu [expr $x - 1.4]] 0 [ord::microns_to_dbu [expr $x + 1.4]] [ord::microns_to_dbu $DIE_H]
}

# Pins: TT pins at the template positions; analog-side enables on the bottom edge.
source tt_pins.tcl
# every macro port that is not a TT pin is an analog enable, placed on the bottom edge
set bottom {}
foreach t [[ord::get_db_block] getBTerms] {
  set n [$t getName]
  if {![regexp {^(ui_in|uio_in|uo_out|uio_out|uio_oe)\[|^rst_n$} $n]} { lappend bottom $n }
}
set_io_pin_constraint -pin_names $bottom -region bottom:*
place_pins -hor_layers Metal3 -ver_layers Metal2 -min_distance 2

# Placement
global_placement -density 0.65 -skip_io
detailed_placement
check_placement -verbose

# Filler/tap: gf180 7t cells have their own well taps (filltie); add fillers for continuity
filler_placement {gf180mcu_fd_sc_mcu7t5v0__fill_1 gf180mcu_fd_sc_mcu7t5v0__fill_2 gf180mcu_fd_sc_mcu7t5v0__fill_4 gf180mcu_fd_sc_mcu7t5v0__fill_8}

# Routing on Metal1-Metal4 (Metal5 is forbidden by TT). This OpenROAD build ignores layer
# limits in global routing (and crashes if Metal5 is removed or obstructed), so its guides
# are written out, Metal5 guides are moved to Metal3, and detailed routing uses the result.
set_routing_layers -signal Metal1-Metal4
global_route -guide_file route.guide
exec python3 fix_guides.py route.guide route_m4.guide
detailed_route -guide route_m4.guide -output_drc route_drc.rpt -verbose 0 -bottom_routing_layer Metal1 -top_routing_layer Metal4

write_def dig.def
write_verilog -include_pwr_gnd dig_pwr.v
report_design_area
exit

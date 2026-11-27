# Import the routed macro into Magic, run full DRC, extract for LVS, and save .mag/.gds.
lef read $::env(PDK_ROOT)/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef
# OpenROAD escapes bus brackets (uio_oe\[6\]); strip them so pin names match the schematic.
set fi [open dig.def r]; set txt [read $fi]; close $fi
set fo [open dig_clean.def w]; puts -nonewline $fo [string map {"\\\[" "\[" "\\\]" "\]"} $txt]; close $fo
def read dig_clean.def
load dig
# Label the Metal4 power straps as ports (strap centres from flow.tcl: x = 3.84 and 203.84 um).
box 3.0um 5um 4.6um 6um
label VDPWR FreeSans 0.25u -metal4
port make
port use power
port class bidirectional
box 203.0um 5um 204.6um 6um
label VGND FreeSans 0.25u -metal4
port make
port use ground
port class bidirectional
select top cell
drc euclidean on
drc style drc(full)
drc check
drc catchup
set n [drc listall count total]
puts "DRC_TOTAL $n"
set f [open drc_magic.txt w]
foreach {cell cnt} $n { puts $f "$cell $cnt" }
foreach w [drc listall why] { puts $f $w }
close $f
extract all
ext2spice lvs
ext2spice -o dig_ext.spice
save dig.mag
gds write dig.gds
quit -noprompt

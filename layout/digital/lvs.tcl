set setup /home/hy/eda/pdk/gf180mcuD/libs.tech/netgen/gf180mcuD_setup.tcl
set c1 [readnet spice dig_ext.spice]
set c2 [readnet spice /home/hy/eda/pdk/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/spice/gf180mcu_fd_sc_mcu7t5v0.spice]
readnet spice dig.spice $c2
lvs "$c1 dig" "$c2 dig" $setup lvs_dig.out -json
quit

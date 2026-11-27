# Toolchain setup

User-space install under `~/eda` (no sudo). Remove with `rm -rf ~/eda` and `uv tool uninstall ciel`.

| Tool | Version | Source |
|---|---|---|
| ngspice | 41 | conda-forge |
| xschem | 3.4.7 | conda-forge |
| magic | 8.3.678 | conda-forge |
| klayout | 0.30.14 | conda-forge (TT CI uses 0.30.12) |
| netgen (LVS) | 1.5.272 | litex-hub (conda-forge `netgen` is the NGSolve mesher, not this) |
| gf180mcuD PDK (target) | `e8daeda73ca8f5814dbc0b11d1d05802251a3750` | ciel; pinned by `TinyTapeout/tt-gds-action@ttgf26d` precheck |
| OpenROAD (digital macro P&R) | litex-hub build f12e2f4 (2022), separate env `~/eda/pnr` | Newer litex-hub builds need Boost 1.73 (Anaconda defaults only). This build ignores routing-layer limits in global routing, so `layout/digital/fix_guides.py` moves Metal5 guides to Metal3 |
| Yosys | 0.33 (conda-forge, in `~/eda/pnr`) | |
| sky130A PDK | open_pdks `0536d02d875c8f67dd7cca3902ac457e62f20005` | ciel; pinned by `TinyTapeout/tt-gds-action@ttsky26d` precheck |

Reinstall:

```sh
mkdir -p ~/eda && cd ~/eda
curl -Ls https://micro.mamba.pm/api/micromamba/linux-64/latest -o mm.tar.bz2
python3 -c "import tarfile; tarfile.open('mm.tar.bz2','r:bz2').extract('bin/micromamba','.',filter='data')"
MAMBA_ROOT_PREFIX=~/eda/mamba bin/micromamba create -y -p ~/eda/env -c conda-forge -c litex-hub \
    ngspice xschem magic klayout litex-hub::netgen python=3.12 numpy matplotlib
MAMBA_ROOT_PREFIX=~/eda/mamba bin/micromamba create -y -p ~/eda/pnr -c litex-hub -c conda-forge openroad conda-forge::yosys
uv tool install ciel
ciel enable --pdk-root ~/eda/pdk --pdk-family gf180mcu e8daeda73ca8f5814dbc0b11d1d05802251a3750
ciel enable --pdk-root ~/eda/pdk --pdk-family sky130 0536d02d875c8f67dd7cca3902ac457e62f20005
```

Re-check the pinned PDK commit against the target shuttle's `tt-gds-action` tag before tapeout.

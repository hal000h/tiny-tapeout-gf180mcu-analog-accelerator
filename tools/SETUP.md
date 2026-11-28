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
| KLayout with Ruby (TT precheck DRC) | 0.30.12, built from source into `~/eda/klayout-0.30.12` | conda-forge KLayout has no Ruby; Debian's 0.30.0 crashes on the GF180 deck ("Heap lost" in deep mode). Built with conda's toolchain in `~/eda/kbuild` (see below) |
| TT precheck | tt-support-tools @ `layout/tt/SOURCE_COMMIT`, venv `~/eda/precheck-venv` | Run with `~/eda/klayout-0.30.12` and the venv first on PATH |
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

KLayout 0.30.12 (Ruby only, ~15 min on 12 cores):

```sh
MAMBA_ROOT_PREFIX=~/eda/mamba ~/eda/bin/micromamba create -y -p ~/eda/kbuild -c conda-forge \
    cxx-compiler c-compiler make "qt-main=5.15" "ruby=3.3" "python=3.12" zlib expat libgit2 \
    libcurl pkg-config libgl-devel libegl-devel
mkdir -p ~/eda/kbuild/compat && for t in gcc g++; do ln -sf ~/eda/kbuild/bin/x86_64-conda-linux-gnu-$t ~/eda/kbuild/compat/$t; done
git clone --depth 1 -b v0.30.12 https://github.com/KLayout/klayout.git ~/eda/src/klayout && cd ~/eda/src/klayout
MAMBA_ROOT_PREFIX=~/eda/mamba ~/eda/bin/micromamba run -p ~/eda/kbuild env \
    PATH=$HOME/eda/kbuild/compat:$HOME/eda/kbuild/bin:/usr/bin:/bin LD_LIBRARY_PATH=$HOME/eda/kbuild/lib \
    ./build.sh -qmake $HOME/eda/kbuild/bin/qmake -ruby $HOME/eda/kbuild/bin/ruby -nopython \
    -without-qtbinding -nolibgit2 -build $HOME/eda/src/klayout-build -bin $HOME/eda/klayout-0.30.12 -option -j12
```

Re-check the pinned PDK commit against the target shuttle's `tt-gds-action` tag before tapeout.

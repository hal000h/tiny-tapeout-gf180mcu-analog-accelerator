# Source this file to use the analog toolchain: `source tools/env.sh`
# Tools live in a user-space micromamba env; delete ~/eda to remove everything.
export EDA_ROOT="$HOME/eda"
export PDK_ROOT="$EDA_ROOT/pdk"
export PDK=gf180mcuD
export PATH="$EDA_ROOT/env/bin:$HOME/.local/bin:$PATH"

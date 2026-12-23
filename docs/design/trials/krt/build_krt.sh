#!/bin/bash
# Runs inside the seal: packages from the checked wheels, then the Rust core from source, offline.
set -e
echo "python packages"; /opt/tool/bin/python -m pip install --no-index --no-deps --no-compile --require-hashes --find-links /in/wheels --target /out/site -r /in/lock.txt 2>&1 | tail -2
echo "rust core"; mkdir -p /out/b; cp -r /in/vend/vendor /out/b/vendor; cp -r /krt/rust_router /out/b/rust_router; cd /out/b/rust_router
mkdir -p .cargo; printf '[source.crates-io]\nreplace-with = "v"\n[source.v]\ndirectory = "/out/b/vendor"\n' > .cargo/config.toml
export CARGO_HOME=/tmp/cargo CC=/opt/tool/bin/x86_64-conda-linux-gnu-cc AR=/opt/tool/bin/x86_64-conda-linux-gnu-ar
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=$CC PYO3_PYTHON=/opt/tool/bin/python
cargo build --release --offline --locked 2>&1 | tail -15
cp target/release/libgrid_router.so /out/grid_router.so; sha256sum /out/grid_router.so

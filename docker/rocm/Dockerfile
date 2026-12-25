# AMD (ROCm) image for routing runs: dependencies only, no copperway code (runs copy the commit under test).
# UNTESTED: nobody has built or run this image yet (docs/platforms/AMD_ROCM_PLAN.md). The Nvidia image is docker/pod.
# The base brings torch 2.15.0 for ROCm 10.2.0 in Python 3.12. The pip step must not replace that torch.
#
#   docker build -t copperway-rocm docker/rocm
#   docker run --rm -it --device /dev/kfd --device /dev/dri --group-add video --ipc=host -v "$PWD":/root/routed copperway-rocm bash
FROM rocm/pytorch:rocm10.2.0_ubuntu24.04_py3.12_pytorch_release_2.15.0

ENV PIP_BREAK_SYSTEM_PACKAGES=1 SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASKIFF=0.0.0
RUN before="$(python3 -c 'import torch; print(torch.__version__, torch.version.hip)')" \
    && python3 -m pip install --no-cache-dir numpy scipy matplotlib pyyaml jsonschema pytest numba \
        'askiff @ https://github.com/antmicro/askiff/archive/11f1820fa90761f1106159b62a0001d6d979ef99.zip' \
    && test "$before" = "$(python3 -c 'import torch; print(torch.__version__, torch.version.hip)')"

# gcc: Triton builds a small launcher at run time. rsync: copperway/bench/pod_run.sh fetches its results with it.
RUN export DEBIAN_FRONTEND=noninteractive \
    && apt-get update \
    && apt-get install -y --no-install-recommends software-properties-common gcc libc6-dev rsync \
    && add-apt-repository -y ppa:kicad/kicad-10.0-releases \
    && apt-get update \
    && apt-get install -y --no-install-recommends kicad \
    && rm -rf /var/lib/apt/lists/* \
    && kicad-cli version

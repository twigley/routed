# GPU pod image for routing runs on Runpod: dependencies only (no pcbroute code; runs rsync the commit under
# test). Matches the 3070 machine: torch 2.15 / triton 3.9 / CUDA 13.2 come with the base, KiCad 10 for DRC.
# The base image's start script (SSH from the PUBLIC_KEY env var) is kept: no CMD / ENTRYPOINT here.
FROM runpod/pytorch:2.2.0-cu1320-torch2150-ubuntu2404

RUN pip install --no-cache-dir --break-system-packages \
        numpy==2.5.4 scipy==1.18.1 matplotlib==3.11.2 pyyaml jsonschema pytest

RUN export DEBIAN_FRONTEND=noninteractive \
    && apt-get update \
    && apt-get install -y --no-install-recommends software-properties-common \
    && add-apt-repository -y ppa:kicad/kicad-10.0-releases \
    && apt-get update \
    && apt-get install -y --no-install-recommends kicad \
    && rm -rf /var/lib/apt/lists/* \
    && kicad-cli version

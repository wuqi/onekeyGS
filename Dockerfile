FROM nvidia/cuda:12.4.1-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV NVIDIA_VISIBLE_DEVICES=all
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility

# ── System deps ──────────────────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-venv python3-dev \
    ffmpeg \
    git cmake build-essential \
    libgl1-mesa-glx libglib2.0-0 libglew-dev \
    libgoogle-glog-dev libgflags-dev libsqlite3-dev \
    wget curl unzip \
    && rm -rf /var/lib/apt/lists/*

# ── COLMAP (build from source for CUDA support) ──────────────────
# Ubuntu 22.04 colmap package may not have CUDA, build from source
RUN apt-get update && apt-get install -y --no-install-recommends \
    colmap \
    && rm -rf /var/lib/apt/lists/*

# If apt colmap doesn't have CUDA, uncomment below to build from source:
# RUN git clone --depth 1 --branch 3.9.1 https://github.com/colmap/colmap.git /tmp/colmap \
#     && cd /tmp/colmap && mkdir build && cd build \
#     && cmake .. -DCMAKE_CUDA_ARCHITECTURES=native \
#     && make -j$(nproc) && make install \
#     && rm -rf /tmp/colmap

# ── Node.js (for splat-transform) ───────────────────────────────
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

# ── gsplat (from source with CUDA) ──────────────────────────────
RUN pip3 install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cu124

RUN git clone --depth 1 https://github.com/nerfstudio-project/gsplat.git /opt/gsplat \
    && cd /opt/gsplat \
    && pip3 install --no-cache-dir -e ".[dev]" \
    || pip3 install --no-cache-dir gsplat

# ── splat-transform ─────────────────────────────────────────────
RUN npm install -g @playcanvas/splat-transform

# ── App ──────────────────────────────────────────────────────────
WORKDIR /app
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

COPY app/ app/
COPY static/ static/
COPY templates/ templates/

RUN mkdir -p /app/projects

EXPOSE 8000

CMD ["python3", "-m", "app.main"]

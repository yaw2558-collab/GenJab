#!/usr/bin/env bash
# Install ROCm 7.2 for WSL2 on Strix Halo (gfx1151 / Radeon 8060S) + verify.
# Run INSIDE WSL Ubuntu 24.04 as a sudo-capable user:
#   bash ~/GenJab/tools/wsl/setup-rocm.sh   (or wherever this repo is reachable)
# Based on AMD "Install Radeon software for WSL with ROCm" (7.2)
# plus the andweng/wsl-rocm Strix Halo guide (8060S, verified 2026-04).
# Keep this file ASCII-only.
set -u
fail() { echo "RESULT: FAILED - $1"; exit 1; }
ok()   { echo "RESULT: OK - $1"; }

echo "=== 0. Preflight ==="
grep -E '^(NAME|VERSION)=' /etc/os-release || true
test -e /dev/dxg || fail "/dev/dxg missing - no WSL GPU support (update AMD driver / wsl --update)"
ls /usr/lib/wsl/lib/ || fail "/usr/lib/wsl/lib missing"
echo "cpus=$(nproc)"; free -g | head -2

echo "=== 1. Base packages ==="
sudo apt update || fail "apt update failed"
sudo apt install -y wget gnupg2 cmake gcc g++ git make || fail "base packages failed"

echo "=== 2. amdgpu-install repo ==="
cd /tmp
DEB=amdgpu-install_7.2.70200-1_all.deb
[ -f "$DEB" ] || wget "https://repo.radeon.com/amdgpu-install/7.2/ubuntu/noble/$DEB" || fail "deb download failed"
sudo apt install -y "./$DEB" || fail "amdgpu-install deb failed"

echo "=== 3. Remove shadowing Ubuntu ROCm 5.7 packages ==="
sudo apt remove -y libhsa-runtime64-1 libhsakmt1 || echo "(not installed, continuing)"

echo "=== 4. Install WSL+ROCm usecase (takes several minutes) ==="
sudo amdgpu-install -y --usecase=wsl,rocm --no-dkms || fail "amdgpu-install usecase failed"

echo "=== 5. WSL-specific HSA runtime ==="
if dpkg -l | grep -q hsa-runtime-rocr4wsl-amdgpu; then
  echo "rocr4wsl already installed"
else
  sudo apt remove -y hsa-rocr || echo "(hsa-rocr not installed)"
  sudo apt update || fail "apt update failed"
  sudo apt install -y hsa-runtime-rocr4wsl-amdgpu || fail "rocr4wsl install failed"
fi
dpkg -l | grep rocr4wsl || fail "rocr4wsl still missing"

echo "=== 6. Build + install librocdxg (develop branch) ==="
SDK_BASE="/mnt/c/Program Files (x86)/Windows Kits/10/Include"
[ -d "$SDK_BASE" ] || fail "Windows SDK not found ($SDK_BASE) - install it on Windows first"
SDK_VER="$(ls "$SDK_BASE" | sort -V | tail -1)"
WIN_SDK="$SDK_BASE/$SDK_VER/shared"
[ -d "$WIN_SDK" ] || fail "Windows SDK shared headers missing: $WIN_SDK"
echo "Using Windows SDK: $SDK_VER"
if [ -d "$HOME/librocdxg" ]; then
  cd "$HOME/librocdxg" && git fetch --all && git checkout develop && git pull --ff-only || echo "(keeping existing checkout)"
else
  git clone https://github.com/ROCm/librocdxg.git "$HOME/librocdxg" || fail "clone failed"
  cd "$HOME/librocdxg" && git checkout develop || fail "develop branch missing"
fi
mkdir -p build && cd build
cmake .. -DWIN_SDK="$WIN_SDK" || fail "cmake failed"
make -j"$(nproc)" || fail "build failed"
sudo make install || fail "make install failed"

ROCM_LIB="$(ls -d /opt/rocm-*/lib 2>/dev/null | sort -V | tail -1)"
[ -n "$ROCM_LIB" ] || fail "no /opt/rocm-*/lib found"
NEWEST_SO="$(ls "$ROCM_LIB"/librocdxg.so.* 2>/dev/null | grep -v '\.so\.1$' | sort -V | tail -1)"
[ -n "$NEWEST_SO" ] || fail "built librocdxg not found in $ROCM_LIB"
sudo ln -sf "$(basename "$NEWEST_SO")" "$ROCM_LIB/librocdxg.so.1"
sudo ldconfig
ls -la "$ROCM_LIB"/librocdxg.so*

echo "=== 7. Environment ==="
ROCM_BIN="$(ls -d /opt/rocm-*/bin 2>/dev/null | sort -V | tail -1)"
[ -n "$ROCM_BIN" ] || ROCM_BIN=/opt/rocm/bin
MARK="# >>> ROCm WSL2 (GenJab setup) >>>"
if ! grep -q "$MARK" "$HOME/.bashrc"; then
  {
    echo "$MARK"
    echo "export HSA_ENABLE_DXG_DETECTION=1"
    echo "export LD_LIBRARY_PATH=$ROCM_LIB:\$LD_LIBRARY_PATH"
    echo "export PATH=$ROCM_BIN:/opt/rocm/bin:\$PATH"
    echo "# AOTriton attention speedup (experimental, AMD-confirmed on gfx1151)"
    echo "export TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1"
    echo "# <<< ROCm WSL2 <<<"
  } >> "$HOME/.bashrc"
  echo "appended to ~/.bashrc"
else
  echo "~/.bashrc already configured"
fi
export HSA_ENABLE_DXG_DETECTION=1
export LD_LIBRARY_PATH="$ROCM_LIB${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PATH="$ROCM_BIN:/opt/rocm/bin:$PATH"

echo "=== 8. Verify: rocminfo ==="
command -v rocminfo >/dev/null || fail "rocminfo not found"
rocminfo | tee /tmp/rocminfo.txt | head -30
grep -q "WSL environment detected" /tmp/rocminfo.txt || fail "WSL environment NOT detected"
grep -q "gfx1151" /tmp/rocminfo.txt || fail "gfx1151 agent not found"
ok "rocminfo sees gfx1151 via DXG"

echo "=== 9. Verify: HIP compile + run on GPU ==="
cat > /tmp/hipvec.cpp <<'EOF'
#include <hip/hip_runtime.h>
#include <cstdio>
__global__ void vecadd(int *a, int *b, int *c) {
  int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i < 8) c[i] = a[i] + b[i];
}
int main() {
  int h_a[8], h_b[8], h_c[8];
  for (int i = 0; i < 8; i++) { h_a[i] = i; h_b[i] = i * 10; }
  int *d_a, *d_b, *d_c;
  if (hipMalloc(&d_a, sizeof(h_a)) != hipSuccess) { printf("hipMalloc FAILED\n"); return 1; }
  hipMalloc(&d_b, sizeof(h_b)); hipMalloc(&d_c, sizeof(h_c));
  hipMemcpy(d_a, h_a, sizeof(h_a), hipMemcpyHostToDevice);
  hipMemcpy(d_b, h_b, sizeof(h_b), hipMemcpyHostToDevice);
  hipLaunchKernelGGL(vecadd, 1, 8, 0, 0, d_a, d_b, d_c);
  if (hipMemcpy(h_c, d_c, sizeof(h_c), hipMemcpyDeviceToHost) != hipSuccess) { printf("copyback FAILED\n"); return 1; }
  for (int i = 0; i < 8; i++) if (h_c[i] != i * 11) { printf("WRONG c[%d]=%d\n", i, h_c[i]); return 1; }
  printf("HIP-VECTOR-PASS\n"); return 0;
}
EOF
command -v hipcc >/dev/null || fail "hipcc not found"
hipcc /tmp/hipvec.cpp -o /tmp/hipvec || fail "hipcc compile failed"
/tmp/hipvec | grep -q HIP-VECTOR-PASS || fail "HIP program failed on GPU"
ok "HIP program ran on GPU"

echo "RESULT: ALL DONE - ROCm works in WSL2"

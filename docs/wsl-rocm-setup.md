# ติดตั้ง WSL2 + ROCm (สำหรับ Ryzen AI MAX+ 395 / Radeon 8060S)

> สถานะ (29 ธ.ค. 2026): ขั้น Windows (ข้อ 1) ทำและทดสอบแล้วบนเครื่องนี้
> ขั้น Ubuntu/ROCm (ข้อ 2-4) รอดำเนินการหลังรีสตาร์ท — จะมาอัปเดตผลตรงนี้

สคริปต์ทั้งหมดอยู่ใน [tools/wsl/](../tools/wsl/) รันตามลำดับ 1 → 2 → 3

## ของที่ต้องมีก่อนเริ่ม

- Windows 11 (ตัวอย่างเครื่องนี้: build 28020)
- ไดรเวอร์ AMD Adrenalin **26.1.1 ขึ้นไป** (เช็กเวอร์ชันด้วย `dxdiag` หรือ Adrenalin)
  ไดรเวอร์ใหม่กว่ายิ่งดี — ROCm ใน WSL ใช้ GPU ผ่านไดรเวอร์ฝั่ง Windows
- Windows SDK (ต้องใช้ตอนคอมไพล์ `librocdxg`) ปกติมากับ Visual Studio
  เช็กว่ามีโฟลเดอร์ `C:\Program Files (x86)\Windows Kits\10\Include\`
- อินเทอร์เน็ต (ดาวน์โหลดหลาย GB)

## ขั้น 1: เปิดฟีเจอร์ WSL2 (ต้องใช้สิทธิ์ Admin + รีสตาร์ท)

เปิด PowerShell **ธรรมดา** (ไม่ต้อง Admin) ที่โฟลเดอร์ repo แล้วรันคำสั่งนี้:

```powershell
Start-Process powershell -Verb RunAs -Wait -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PWD\tools\wsl\Enable-WSL.ps1`""
```

- จะมีหน้าต่าง UAC เด้งขึ้นมา → กด **Yes**
- สคริปต์จะเปิดฟีเจอร์ `Microsoft-Windows-Subsystem-Linux` และ
  `VirtualMachinePlatform` แล้วบันทึกผลใน `tools/wsl/enable-wsl.log`
- ถ้าผลเป็น `REBOOT_REQUIRED=YES` → **รีสตาร์ทเครื่อง** แล้วทำข้อ 2 ต่อ

## ขั้น 2: ติดตั้ง Ubuntu 24.04 (ไม่ต้องใช้สิทธิ์ Admin)

```powershell
powershell -ExecutionPolicy Bypass -File tools\wsl\Install-Distro.ps1
```

สคริปต์จะ `wsl --update`, ติดตั้ง `Ubuntu-24.04` (fallback เป็น `Ubuntu`
ถ้าไม่มีชื่อนี้) แล้วสร้าง user ให้อัตโนมัติ (ชื่อเดียวกับ user Windows
แต่เป็นตัวพิมพ์เล็ก) พร้อมตั้ง `sudo` แบบไม่ถามรหัสผ่าน

เช็กผล: ท้าย log ต้องมี `RESULT: OK` และเห็น `/dev/dxg`
(อุปกรณ์ GPU ที่ Windows ส่งมาให้ WSL) ถ้าไม่มี `/dev/dxg` ให้อัปเดต
ไดรเวอร์ AMD กับ `wsl --update` ก่อน อย่าเพิ่งไปต่อ

> ตั้งรหัสผ่านให้ user ทีหลังได้ด้วยคำสั่ง `passwd` ใน WSL

## ขั้น 3: ติดตั้ง ROCm ใน WSL

รันจาก PowerShell (สคริปต์จะถูกส่งเข้า WSL ให้เอง):

```powershell
$sh = "$PWD\tools\wsl\setup-rocm.sh" -replace '\\','/' -replace '^C:','/mnt/c'
wsl -d Ubuntu-24.04 bash -c "tr -d '\r' < '$sh' > /tmp/setup-rocm.sh && bash /tmp/setup-rocm.sh"
```

> หมายเหตุ: ถ้าชื่อดิสโทรเป็น `Ubuntu` (ไม่ใช่ `Ubuntu-24.04`) ให้เปลี่ยน `-d`
> ตามจริง — ดูชื่อด้วย `wsl --list --quiet`

สคริปต์ทำตามลำดับนี้ (อ้างอิงคู่มือทางการของ AMD + ไกด์ตรงรุ่น 8060S):

1. ติดตั้งเครื่องมือพื้นฐาน (`cmake gcc g++ git make wget`)
2. ลง `amdgpu-install_7.2.70200-1` แล้วรัน
   `amdgpu-install -y --usecase=wsl,rocm --no-dkms` (หลายนาที)
3. ลบแพ็กเกจ ROCm 5.7 เก่าที่มากับ Ubuntu
   (`libhsa-runtime64-1 libhsakmt1`) เพราะบังไลบรารีตัวใหม่
4. ลง HSA runtime รุ่นเฉพาะ WSL (`hsa-runtime-rocr4wsl-amdgpu`)
5. คอมไพล์ `librocdxg` สาขา `develop` (ตัวเชื่อม GPU ผ่าน DXG)
   โดยใช้เฮดเดอร์ Windows SDK ฝั่ง Windows
6. ตั้งค่า environment (`HSA_ENABLE_DXG_DETECTION=1`, `LD_LIBRARY_PATH`,
   `PATH`) ใน `~/.bashrc`
7. ตรวจสอบ: `rocminfo` ต้องเจอ `gfx1151` และคอมไพล์+รันโปรแกรม HIP
   ทดสอบบน GPU ได้ (`HIP-VECTOR-PASS`)

จบขั้นนี้ต้องเห็น `RESULT: ALL DONE - ROCm works in WSL2`

## ขั้น 4: วิธีใช้งานวันปกติ

```powershell
wsl -d Ubuntu-24.04   # เข้า Ubuntu (รันคำสั่ง ROCm/hipcc/rocminfo ได้เลย)
```

ไฟล์ Windows อยู่ที่ `/mnt/c/...` จากใน WSL และไฟล์ WSL เปิดจาก
Windows ได้ที่ `\\wsl$\Ubuntu-24.04\home\<user>\`

## ปัญหาที่รู้แล้ว (จากไกด์ตรงรุ่น 8060S)

- `hipMallocManaged()` ใช้ไม่ได้บน gfx1151 (ได้เฉพาะ VRAM)
- มีบั๊ก bf16 ตอนเทรนบางเงื่อนไข (batch เล็ก / HEAD_DIM=32 / Adam beta2 < 0.97)
- `amd-smi`, `rocprofiler` ใช้ใน WSL ไม่ได้ — ดู metric ฝั่ง Windows
  (Task Manager / Adrenalin) แทน
- ห้ามตั้ง `PYTORCH_HIP_ALLOC_CONF` (ทำ PyTorch แครชบน gfx1151)
- ตัวช่วยความเร็ว: `TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1`
  (สคริปต์ตั้งให้แล้ว)

## ใช้กับ Docker (ถ้าต้องการ)

```bash
docker run -it \
    --device=/dev/dxg \
    -v /usr/lib/wsl/lib/libdxcore.so:/usr/lib/libdxcore.so \
    -v /opt/rocm/lib/librocdxg.so:/usr/lib/librocdxg.so \
    -e HSA_ENABLE_DXG_DETECTION=1 \
    --cap-add=SYS_PTRACE --security-opt seccomp=unconfined \
    --ipc=host --shm-size 8G \
    rocm/pytorch:latest
```

## ถอนการติดตั้ง

```bash
sudo amdgpu-uninstall          # ใน WSL: ถอน ROCm
```

```powershell
wsl --unregister Ubuntu-24.04  # ใน PowerShell: ลบดิสโทรทิ้งทั้งหมด
```

## อ้างอิง

- [AMD: Install Radeon software for WSL with ROCm (7.2)](https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-7.2/docs/install/installrad/wsl/install-radeon.html)
- [andweng/wsl-rocm: Strix Halo Setup Guide (8060S)](https://github.com/andweng/wsl-rocm)
- [librocdxg](https://github.com/ROCm/librocdxg)
- [ROCm 10.x install page (WSL = Technology Preview)](https://rocm.docs.amd.com/en/latest/install/rocm.html)

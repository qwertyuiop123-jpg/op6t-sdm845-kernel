# OnePlus 6T (fajita / sdm845) Mainline Linux Kernel Builder

使用 GitHub Actions 为运行 Ubuntu 24.04（`/dev/sda17`）的一加 6T（`oneplus,fajita` / `qcom,sdm845`）交叉编译最新 `sdm845-mainline` 主线内核（默认 `sdm845-7.3.7-r0`），保留现有 `6.16.0-rc2-sdm845+` 的完整功能配置（包括 Docker/容器支持与 USB RNDIS 网络共享）与原始 initramfs。

## 仓库结构

- `.github/workflows/build-kernel.yml` — GitHub Actions 自动编译与打包工作流
- `config/base-6.16.config` — 从现有 `boot.img` 的 `IKCONFIG` 提取的基础配置
- `config/upgrade-7.3.fragment` — 面向 SDM845 Linux 7.3+ 的增量配置（含 `CONFIG_GPIO_SHARED_PROXY=y`、内置 RNDIS、关闭 DWARF debug info 与 `-Werror`）
- `assets/initrd.cpio.gz` — 从现有 `boot.img` 原样提取的 initramfs
- `scripts/pack_bootimg.py` — Android Boot Image v0 打包与校验工具
- `scripts/install-on-phone.sh` — 手机端安装脚本（安装新模块并创建 7.3+ 固件路径软链接）

## 手动触发编译新版本

1. 打开仓库的 **Actions** -> **Build OnePlus 6T SDM845 Kernel** -> **Run workflow**。
2. 修改 `kernel_tag`（例如 `sdm845-7.3.7-r0` 或后续新 tag）。
3. 等待构建完成后，在 Run 页面下载 Artifact `op6t-kernel-<version>`。

## 刷入与验证步骤

1. 将产物中的 `modules-<KVER>.tar.gz` 与 `install-on-phone.sh` 传到手机，以 root 执行：
   ```bash
   sudo bash install-on-phone.sh
   ```
   该脚本不会覆盖 `/lib/modules/` 中原有的 `6.16.0-rc2-sdm845+` 模块，并会自动建立 Linux 7.3+ 所需的固件兼容软链接：
   - `/lib/firmware/qcom/sdm845/OnePlus/enchilada -> ../oneplus6`
   - `/lib/firmware/qca/OnePlus/enchilada -> ../oneplus6`
2. 手机重启进入 fastboot 模式：
   ```bash
   reboot bootloader
   ```
3. 先用 `fastboot boot` 临时引导测试（不写入 boot 分区）：
   ```bash
   fastboot boot boot-<KVER>.img
   ```
4. 确认 `uname -a`、Wi-Fi、触摸、音频与 `docker info` 正常后，再永久刷入：
   ```bash
   fastboot flash boot boot-<KVER>.img
   ```

## 回滚方式

如需退回原内核，重新进入 fastboot 后刷回原 `boot.img` 即可：
```bash
fastboot flash boot boot.img
```

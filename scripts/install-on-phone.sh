#!/usr/bin/env bash
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "错误: 请使用 root 权限运行此脚本 (sudo bash $0)" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "${1:-}" != "" ]; then
    TARBALL="$1"
else
    shopt -s nullglob
    MATCHES=("${SCRIPT_DIR}"/modules-*.tar.gz)
    shopt -u nullglob
    if [ "${#MATCHES[@]}" -eq 0 ]; then
        echo "错误: 未在 ${SCRIPT_DIR} 找到 modules-*.tar.gz，请作为参数传入路径。" >&2
        exit 1
    elif [ "${#MATCHES[@]}" -gt 1 ]; then
        echo "错误: 找到多个 modules-*.tar.gz，请明确指定要安装的文件路径。" >&2
        printf '  %s\n' "${MATCHES[@]}" >&2
        exit 1
    fi
    TARBALL="${MATCHES[0]}"
fi

if [ ! -f "$TARBALL" ]; then
    echo "错误: 模块包不存在: $TARBALL" >&2
    exit 1
fi

KVER="$(tar -tzf "$TARBALL" | awk -F/ '
    {
        p = $0
        sub(/^\.\//, "", p)
        n = split(p, a, "/")
        if (!found && n >= 3 && a[1] == "lib" && a[2] == "modules" && a[3] != "") {
            kver = a[3]
            found = 1
        }
    }
    END {
        if (!found) exit 1
        print kver
    }
')"

echo "==> 检测到内核模块版本: ${KVER}"
echo "==> 正在解压模块到 / (不会删除或覆盖现有旧内核模块)..."
tar -xzpf "$TARBALL" -C /

echo "==> 正在运行 depmod -a ${KVER} ..."
depmod -a "$KVER"

if [ ! -f "/lib/modules/${KVER}/modules.dep" ]; then
    echo "错误: /lib/modules/${KVER}/modules.dep 未生成！" >&2
    exit 1
fi

echo "==> 正在检查 Linux 7.3+ 固件路径兼容软链接..."
if [ -d /lib/firmware/qcom/sdm845/oneplus6 ] && [ ! -e /lib/firmware/qcom/sdm845/OnePlus/enchilada ]; then
    mkdir -p /lib/firmware/qcom/sdm845/OnePlus
    ln -s ../oneplus6 /lib/firmware/qcom/sdm845/OnePlus/enchilada
    echo "    已创建: /lib/firmware/qcom/sdm845/OnePlus/enchilada -> ../oneplus6"
elif [ -e /lib/firmware/qcom/sdm845/OnePlus/enchilada ]; then
    echo "    已存在: /lib/firmware/qcom/sdm845/OnePlus/enchilada"
else
    echo "    警告: 未找到 /lib/firmware/qcom/sdm845/oneplus6" >&2
fi

if [ -d /lib/firmware/qca/oneplus6 ] && [ ! -e /lib/firmware/qca/OnePlus/enchilada ]; then
    mkdir -p /lib/firmware/qca/OnePlus
    ln -s ../oneplus6 /lib/firmware/qca/OnePlus/enchilada
    echo "    已创建: /lib/firmware/qca/OnePlus/enchilada -> ../oneplus6"
elif [ -e /lib/firmware/qca/OnePlus/enchilada ]; then
    echo "    已存在: /lib/firmware/qca/OnePlus/enchilada"
else
    echo "    警告: 未找到 /lib/firmware/qca/oneplus6" >&2
fi

echo "==> 验证关键固件路径..."
FW_OK=1
for fw in \
    /lib/firmware/qcom/sdm845/OnePlus/enchilada/adsp.mbn \
    /lib/firmware/qcom/sdm845/OnePlus/enchilada/a630_zap.mbn \
    /lib/firmware/qca/OnePlus/enchilada/crnv21.bin; do
    if [ -e "$fw" ]; then
        echo "    [OK] $fw -> $(readlink -f "$fw")"
    else
        echo "    [MISSING] $fw" >&2
        FW_OK=0
    fi
done

echo ""
echo "============================================================"
echo "模块与固件软链接安装完成！(版本: ${KVER})"
echo "当前已保留 /lib/modules 中的旧版本模块，可随时回滚。"
if [ "$FW_OK" -eq 0 ]; then
    echo "注意: 有部分固件文件未找到，请确认 /lib/firmware 内容。"
fi
echo ""
echo "下一步 (在电脑上执行):"
echo "  1. 重启手机进入 fastboot 模式:"
echo "       reboot bootloader"
echo "  2. 先临时启动测试 (不覆盖现有 boot 分区):"
echo "       fastboot boot boot-${KVER}.img"
echo "  3. 确认 uname -a / Wi-Fi / 触摸 / 音频 / Docker 全部正常后，再永久刷入:"
echo "       fastboot flash boot boot-${KVER}.img"
echo "  如需回滚旧内核:"
echo "       fastboot flash boot boot.img"
echo "============================================================"

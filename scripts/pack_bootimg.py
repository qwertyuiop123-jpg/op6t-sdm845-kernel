#!/usr/bin/env python3
"""Pack and verify an Android Boot Image v0 for OnePlus 6T (fajita / sdm845)."""

import argparse
import gzip
import hashlib
import os
import struct
import sys
import zlib

BOOT_MAGIC = b"ANDROID!"
PAGE_SIZE = 4096
KERNEL_ADDR = 0x00008000
RAMDISK_ADDR = 0x01000000
SECOND_ADDR = 0x00000000
TAGS_ADDR = 0x00000100
HEADER_VERSION = 0
OS_VERSION = 0
DEFAULT_CMDLINE = (
    "earlycon=tty0 earlyprintk root=/dev/sda17 rootfstype=ext4 "
    "rootwait=10 loglevel=3 debug rw splash"
)
MAX_BOOTIMG_SIZE = 64 * 1024 * 1024
HEADER_FMT = "<8s10I16s512s32s1024s"
FDT_MAGIC = b"\xd0\x0d\xfe\xed"


def pad_to_page(data: bytes, page_size: int = PAGE_SIZE) -> bytes:
    rem = len(data) % page_size
    if rem == 0:
        return data
    return data + b"\x00" * (page_size - rem)


def compute_boot_id(kernel: bytes, ramdisk: bytes) -> bytes:
    h = hashlib.sha1()
    h.update(kernel)
    h.update(struct.pack("<I", len(kernel)))
    h.update(ramdisk)
    h.update(struct.pack("<I", len(ramdisk)))
    h.update(struct.pack("<I", 0))
    return h.digest().ljust(32, b"\x00")


def pack_bootimg(kernel_path: str, ramdisk_path: str, output_path: str, cmdline: str) -> None:
    with open(kernel_path, "rb") as f:
        kernel = f.read()
    with open(ramdisk_path, "rb") as f:
        ramdisk = f.read()

    cmdline_bytes = cmdline.encode("ascii")
    if len(cmdline_bytes) >= 512:
        raise ValueError(f"cmdline too long: {len(cmdline_bytes)} bytes")

    boot_id = compute_boot_id(kernel, ramdisk)
    header = struct.pack(
        HEADER_FMT,
        BOOT_MAGIC,
        len(kernel),
        KERNEL_ADDR,
        len(ramdisk),
        RAMDISK_ADDR,
        0,  # second_size
        SECOND_ADDR,
        TAGS_ADDR,
        PAGE_SIZE,
        HEADER_VERSION,
        OS_VERSION,
        b"",  # product name
        cmdline_bytes,
        boot_id,
        b"",  # extra_cmdline
    )

    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(output_path, "wb") as f:
        f.write(pad_to_page(header))
        f.write(pad_to_page(kernel))
        f.write(pad_to_page(ramdisk))

    total_size = os.path.getsize(output_path)
    print(
        f"Packed {output_path}: total={total_size} bytes "
        f"(kernel={len(kernel)}, ramdisk={len(ramdisk)}, id={boot_id[:20].hex()})"
    )


def verify_bootimg(image_path: str, expected_cmdline: str) -> None:
    with open(image_path, "rb") as f:
        data = f.read()

    total_size = len(data)
    if total_size >= MAX_BOOTIMG_SIZE:
        raise AssertionError(f"boot image exceeds 64 MiB limit: {total_size} bytes")

    header_size = struct.calcsize(HEADER_FMT)
    (
        magic,
        kernel_size,
        kernel_addr,
        ramdisk_size,
        ramdisk_addr,
        second_size,
        second_addr,
        tags_addr,
        page_size,
        header_ver,
        os_ver,
        name_raw,
        cmdline_raw,
        boot_id,
        extra_cmdline_raw,
    ) = struct.unpack(HEADER_FMT, data[:header_size])

    assert magic == BOOT_MAGIC, f"Invalid magic: {magic!r}"
    assert page_size == PAGE_SIZE, f"Unexpected page_size: {page_size}"
    assert header_ver == HEADER_VERSION, f"Unexpected header_version: {header_ver}"
    assert os_ver == OS_VERSION, f"Unexpected os_version: {os_ver}"
    assert kernel_addr == KERNEL_ADDR, f"Unexpected kernel_addr: {hex(kernel_addr)}"
    assert ramdisk_addr == RAMDISK_ADDR, f"Unexpected ramdisk_addr: {hex(ramdisk_addr)}"
    assert second_size == 0, f"Unexpected second_size: {second_size}"
    assert second_addr == SECOND_ADDR, f"Unexpected second_addr: {hex(second_addr)}"
    assert tags_addr == TAGS_ADDR, f"Unexpected tags_addr: {hex(tags_addr)}"

    cmdline = cmdline_raw.split(b"\x00", 1)[0].decode("ascii")
    assert cmdline == expected_cmdline, f"cmdline mismatch: {cmdline!r} != {expected_cmdline!r}"

    kernel_off = page_size
    kernel = data[kernel_off : kernel_off + kernel_size]
    assert len(kernel) == kernel_size, "Truncated kernel payload"

    ramdisk_pages = (kernel_size + page_size - 1) // page_size
    ramdisk_off = page_size + ramdisk_pages * page_size
    ramdisk = data[ramdisk_off : ramdisk_off + ramdisk_size]
    assert len(ramdisk) == ramdisk_size, "Truncated ramdisk payload"

    expected_id = compute_boot_id(kernel, ramdisk)
    assert boot_id == expected_id, f"Boot ID mismatch: {boot_id.hex()} != {expected_id.hex()}"

    # Verify kernel is Image.gz followed immediately by a valid fajita DTB
    assert kernel[:2] == b"\x1f\x8b", f"Kernel does not start with gzip magic: {kernel[:4].hex()}"
    decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
    kernel_image = decomp.decompress(kernel)
    kernel_image += decomp.flush()
    assert decomp.eof, "Kernel gzip stream did not reach EOF"
    assert b"Linux version " in kernel_image, "Decompressed kernel missing 'Linux version '"
    assert b"IKCFG_ST" in kernel_image, "Decompressed kernel missing embedded IKCONFIG"

    dtb = decomp.unused_data
    assert len(dtb) > 40, f"No appended DTB found after Image.gz (trailing={len(dtb)} bytes)"
    assert dtb[:4] == FDT_MAGIC, f"Appended DTB missing FDT magic: {dtb[:4].hex()}"
    fdt_totalsize = struct.unpack(">I", dtb[4:8])[0]
    assert fdt_totalsize == len(dtb), (
        f"DTB totalsize mismatch: header={fdt_totalsize} trailing={len(dtb)}"
    )
    assert b"oneplus,fajita" in dtb, "Appended DTB does not contain 'oneplus,fajita'"

    # Verify ramdisk is gzipped newc cpio
    assert ramdisk[:2] == b"\x1f\x8b", f"Ramdisk does not start with gzip magic: {ramdisk[:4].hex()}"
    ramdisk_cpio = gzip.decompress(ramdisk)
    assert ramdisk_cpio[:6] in (b"070701", b"070702"), (
        f"Ramdisk does not decompress to newc cpio: {ramdisk_cpio[:6]!r}"
    )

    ver_idx = kernel_image.find(b"Linux version ")
    ver_line = kernel_image[ver_idx : ver_idx + 180].split(b"\x00", 1)[0].split(b"\n", 1)[0]
    print(f"Verified OK: {image_path}")
    print(f"  Total size : {total_size} bytes ({total_size / (1024 * 1024):.2f} MiB)")
    print(f"  Kernel     : {ver_line.decode('ascii', errors='replace')}")
    print(f"  DTB size   : {len(dtb)} bytes (oneplus,fajita confirmed)")
    print(f"  Ramdisk    : {len(ramdisk)} bytes (gzip cpio confirmed)")
    print(f"  Cmdline    : {cmdline}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Pack Android Boot Image v0 for OnePlus 6T")
    parser.add_argument("--kernel", required=True, help="Path to Image.gz-dtb")
    parser.add_argument("--ramdisk", required=True, help="Path to initrd.cpio.gz")
    parser.add_argument("--output", required=True, help="Output boot.img path")
    parser.add_argument("--cmdline", default=DEFAULT_CMDLINE, help="Kernel command line")
    parser.add_argument("--verify", action="store_true", help="Verify output image after packing")
    args = parser.parse_args()

    pack_bootimg(args.kernel, args.ramdisk, args.output, args.cmdline)
    if args.verify:
        verify_bootimg(args.output, args.cmdline)
    return 0


if __name__ == "__main__":
    sys.exit(main())

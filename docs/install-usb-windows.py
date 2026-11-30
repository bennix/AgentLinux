#!/usr/bin/env python3
"""在 Windows 上制作可用 Rufus 写入 U 盘的 AgentLinux 完整安装镜像。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import urlopen

RELEASE = "https://github.com/bennix/AgentLinux/releases/latest/download/release-manifest.json"
IMAGE_SIZE = 32 << 30
IMAGE = "AgentLinux-USB-UEFI.img"
ISO = "installer.iso"


def published_hash():
    with urlopen(RELEASE, timeout=30) as response:
        return json.load(response)["sha256"]


def prepare_iso(source, work, expected):
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise ValueError("请填写发布页提供的 SHA-256 校验值。")
    size = source.stat().st_size
    if size == 0:
        raise ValueError("ISO 文件为空。")
    value = hashlib.sha256()
    done = 0
    last = -1
    # Let QEMU use an ASCII relative filename, including on systems with a legacy code page.
    with source.open("rb") as reader, (work / ISO).open("xb") as target:
        for block in iter(lambda: reader.read(8 << 20), b""):
            target.write(block)
            value.update(block)
            done += len(block)
            percent = min(100, done * 100 // size)
            if percent != last:
                print(f"\r正在暂存并校验 ISO {percent:3d}%", end="", flush=True)
                last = percent
    print()
    if done != size or value.hexdigest() != expected:
        raise ValueError("ISO 校验失败，请使用完整镜像和对应的校验值。")


def vm_command(qemu, vars_file, install=False, snapshot=False):
    args = [
        str(qemu), "-machine", "q35,accel=tcg", "-smp", "4", "-m", "6144",
        "-nic", "none",
        "-drive", "if=pflash,format=raw,readonly=on,file=uefi-code.fd",
        "-drive", f"if=pflash,format=raw,file={vars_file}",
        "-device", "qemu-xhci,id=usb",
        "-drive", f"if=none,id=target,format=raw,file={IMAGE}" + (",snapshot=on" if snapshot else ""),
        "-device", "usb-storage,bus=usb.0,drive=target,bootindex=2",
    ]
    if install:
        args += ["-drive", f"if=none,id=installer,format=raw,media=cdrom,readonly=on,file={ISO}",
                 "-device", "ide-cd,drive=installer,bootindex=1"]
    return args


def confirm(prompt):
    if input(prompt).strip().lower() != "y":
        raise ValueError("用户取消。")


def create_image(args):
    source = args.iso.resolve(strict=True)
    qemu = args.qemu.resolve(strict=True)
    firmware = args.firmware.resolve(strict=True) if args.firmware else None
    if firmware is None:
        for folder in (qemu.parent / "share", qemu.parent / "share" / "qemu", qemu.parent):
            if (folder / "edk2-x86_64-code.fd").is_file():
                firmware = folder
                break
    if firmware is None:
        raise ValueError("找不到 QEMU UEFI 固件，请用 --firmware 指定固件目录。")
    code, vars_template = (firmware / name for name in
                           ("edk2-x86_64-code.fd", "edk2-i386-vars.fd"))
    if not code.is_file() or not vars_template.is_file():
        raise ValueError("固件目录必须含 edk2-x86_64-code.fd 和 edk2-i386-vars.fd。")
    output = args.output.resolve()
    if output.exists():
        raise ValueError(f"为避免覆盖，请指定不存在的工作目录：{output}")
    if shutil.disk_usage(output.parent).free < IMAGE_SIZE + source.stat().st_size + (2 << 30):
        raise ValueError("工作磁盘空间不足。请预留约 45 GB。")
    output.mkdir()
    try:
        prepare_iso(source, output, (args.sha256 or published_hash()).strip().lower())
    except (ValueError, OSError, KeyboardInterrupt):
        (output / ISO).unlink(missing_ok=True)
        raise
    shutil.copyfile(code, output / "uefi-code.fd")
    shutil.copyfile(vars_template, output / "install-vars.fd")
    shutil.copyfile(vars_template, output / "check-vars.fd")
    with (output / IMAGE).open("xb") as stream:
        stream.truncate(IMAGE_SIZE)
    print("1/3 在虚拟机中选择安装到磁盘，擦除唯一的虚拟磁盘，并创建 Linux 登录账户。")
    print("安装完成时选择重启。关机提示要求移除安装介质时，请直接关闭虚拟机窗口。", flush=True)
    subprocess.run(vm_command(qemu, "install-vars.fd", True) + ["-no-reboot"], cwd=output, check=True)
    confirm("图形安装是否已成功完成？[y/N] ")
    print("2/3 正在从已安装的系统启动。登录 Linux 后打开系统终端，执行安装指南中的 EFI 命令，再关机。", flush=True)
    # Retain the installer NVRAM to reach the installed Linux before provisioning the removable path.
    subprocess.run(vm_command(qemu, "install-vars.fd"), cwd=output, check=True)
    confirm("通用 EFI 启动文件是否已创建？[y/N] ")
    print("3/3 正在用全新 UEFI 固件设置启动，验证不会改写磁盘镜像。", flush=True)
    subprocess.run(vm_command(qemu, "check-vars.fd", snapshot=True), cwd=output, check=True)
    confirm("是否看到已安装系统的登录画面？[y/N] ")
    (output / ISO).unlink()
    print(f"已验证镜像：{output / IMAGE}")
    print("使用 Rufus 将此 .img 写入至少 64 GB 的专用 U 盘。写入会清空目标 U 盘。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", type=Path, help="AgentLinux 完整 ISO 路径")
    parser.add_argument("--qemu", type=Path, default=Path(r"C:\Program Files\qemu\qemu-system-x86_64.exe"))
    parser.add_argument("--firmware", type=Path, help="QEMU 固件目录")
    parser.add_argument("--output", type=Path, default=Path("AgentLinux U盘工作目录"))
    parser.add_argument("--sha256", help="旧版 ISO 的发布校验值")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("该脚本在 Windows 上运行。")
    if getattr(sys.stdout, "reconfigure", None) and not sys.stdout.isatty():
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        create_image(args)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, KeyboardInterrupt, EOFError) as error:
        sys.exit(f"已停止：{error}")


if __name__ == "__main__":
    main()

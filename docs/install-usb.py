#!/usr/bin/env python3
"""Install AgentLinux on a dedicated USB drive for x86-64 UEFI boot (macOS)."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen

RELEASE = "https://github.com/bennix/AgentLinux/releases/latest/download/release-manifest.json"
MIN_BYTES = 32_000_000_000


def run(*args):
    subprocess.run(args, check=True)


def plist(*args):
    return plistlib.loads(subprocess.check_output(args))


def usb_disks():
    return plist("diskutil", "list", "-plist", "external", "physical").get("WholeDisks", [])


def info(device):
    return plist("diskutil", "info", "-plist", device)


def usb_identity(device):
    disk = info(device)
    if (device not in usb_disks() or disk["DeviceIdentifier"] != device
            or not disk.get("WholeDisk") or not disk.get("Writable")
            or disk.get("Internal") is not False or disk.get("BusProtocol") != "USB"):
        raise ValueError(f"{device} is not a writable external physical USB disk.")
    return tuple(disk.get(key) for key in (
        "MediaName", "TotalSize", "DeviceTreePath", "DiskUUID", "MediaUUID"
    ))


def verify_iso(path, expected):
    if not path.is_file():
        raise ValueError(f"ISO file not found: {path}")
    if expected is None:
        with urlopen(RELEASE, timeout=30) as response:
            expected = json.load(response)["sha256"]
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
        raise ValueError("Provide a valid SHA-256 from the published release.")
    size = path.stat().st_size
    if size == 0:
        raise ValueError("The ISO is empty.")
    value = hashlib.sha256()
    done = 0
    last = -1
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            value.update(block)
            done += len(block)
            percent = min(100, done * 100 // size)
            if percent != last:
                print(f"\rISO SHA-256 / 校验 ISO {percent:3d}%", end="", flush=True)
                last = percent
    print()
    if done != size or value.hexdigest() != expected.lower():
        raise ValueError("ISO checksum mismatch. Use the full ISO and its release checksum.")


def firmware(qemu):
    share = Path(qemu).resolve().parent.parent / "share" / "qemu"
    code = share / "edk2-x86_64-code.fd"
    variables = share / "edk2-i386-vars.fd"
    if not code.is_file() or not variables.is_file():
        raise ValueError("QEMU x86-64 UEFI firmware was not found. Install QEMU with Homebrew.")
    return code, variables


def vm_command(qemu, code, variables, disk, iso=None):
    command = [
        qemu, "-machine", "q35,accel=tcg", "-smp", "4", "-m", "6144",
        "-display", "cocoa", "-nic", "none", "-no-reboot", "-monitor", "none",
        "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
        "-drive", f"if=pflash,format=raw,file={variables}",
        "-device", "qemu-xhci,id=portable",
    ]
    escaped_disk = str(disk).replace(",", ",,")
    snapshot = ",snapshot=on" if iso is None else ""
    command += ["-drive", f"if=none,id=target,format=raw,file={escaped_disk}{snapshot}",
                "-device", "usb-storage,bus=portable.0,drive=target,bootindex=2"]
    if iso is not None:
        escaped_iso = str(iso).replace(",", ",,")
        command += ["-drive", f"if=none,id=installer,format=raw,media=cdrom,readonly=on,file={escaped_iso}",
                    "-device", "ide-cd,drive=installer,bootindex=1"]
    return command


def partitions_for(device):
    layout = plist("diskutil", "list", "-plist", f"/dev/{device}")["AllDisksAndPartitions"]
    return layout[0].get("Partitions", []) if len(layout) == 1 else []


def ensure_fallback(device, original, old_esp_uuids):
    current = usb_identity(device)
    # Partitioning may change disk UUIDs. The media name, capacity and hardware path must match.
    if current[:3] != original[:3]:
        raise ValueError("USB identity changed; stopping before editing the EFI partition.")
    partitions = partitions_for(device)
    esp = [p["DeviceIdentifier"] for p in partitions if p.get("Content") == "EFI"]
    if (len(esp) != 1 or not re.fullmatch(rf"{device}s[0-9]+", esp[0])
            or not any(p.get("Content") == "Linux Filesystem" for p in partitions)):
        raise ValueError("Expected a GPT USB with an EFI partition and Linux filesystem.")
    partition = f"/dev/{esp[0]}"
    esp_uuid = info(partition).get("DiskUUID")
    if not esp_uuid or esp_uuid in old_esp_uuids:
        raise ValueError("A new EFI partition was not detected. Finish the erase-and-install step in the VM.")
    run("sudo", "diskutil", "mount", partition)
    try:
        mount = info(partition).get("MountPoint")
        if not mount:
            raise ValueError("Could not locate the mounted EFI partition.")
        efi = Path(mount) / "EFI"
        vendor, fallback = efi / "ubuntu", efi / "BOOT"
        files = {"shimx64.efi": "BOOTX64.EFI", "grubx64.efi": "grubx64.efi", "grub.cfg": "grub.cfg"}
        for name in files:
            if not (vendor / name).is_file() or (vendor / name).stat().st_size == 0:
                raise ValueError(f"Installed EFI file missing: EFI/ubuntu/{name}")
        if (vendor / "mmx64.efi").is_file():
            files["mmx64.efi"] = "mmx64.efi"
        run("sudo", "mkdir", "-p", str(fallback))
        for source, target in files.items():
            src, dst = vendor / source, fallback / target
            run("sudo", "cp", "-f", str(src), str(dst))
            if src.read_bytes() != dst.read_bytes():
                raise ValueError(f"EFI verification failed: {target}")
    finally:
        run("sudo", "diskutil", "unmount", partition)


def install(iso, device, checksum):
    qemu = shutil.which("qemu-system-x86_64")
    if not qemu:
        raise ValueError("Install Homebrew QEMU first: brew install qemu")
    code, template = firmware(qemu)
    original = usb_identity(device)
    if original[1] is None or original[1] < MIN_BYTES:
        raise ValueError("Select a USB drive with at least 32 GB.")
    verify_iso(iso, checksum)
    print(f"USB target / 目标 U 盘: /dev/{device}, {original[0]}, {original[1]/1e9:.1f} GB")
    print("Installation erases this USB. / 安装会清空这个 U 盘。")
    if input(f"Type ERASE {device} to continue / 输入 ERASE {device} 继续: ") != f"ERASE {device}":
        raise ValueError("Cancelled before writing to the USB.")
    target = f"/dev/{device}"
    old_esp_uuids = {info(part["DeviceIdentifier"]).get("DiskUUID")
                     for part in partitions_for(device) if part.get("Content") == "EFI"}
    run("sudo", "-v")
    if usb_identity(device) != original:
        raise ValueError("USB identity changed after confirmation.")
    run("diskutil", "unmountDisk", target)
    if usb_identity(device) != original:
        raise ValueError("USB identity changed before launching QEMU.")
    with tempfile.TemporaryDirectory(prefix="agentlinux-usb-") as temp:
        variables = Path(temp) / "install-vars.fd"
        shutil.copyfile(template, variables)
        print("1/3  In the VM, choose Install and erase the only writable disk.")
        print("     在虚拟机中选择安装，清空唯一可写磁盘。安装进度以安装器窗口为准。")
        run("sudo", *vm_command(qemu, code, variables, f"/dev/r{device}", iso))
        run("sync")
        run("diskutil", "eject", target)
        print("2/3  Reconnect the same USB to the same port to refresh the partition table.")
        print("     请将同一个 U 盘拔下后插回原来的接口，让 macOS 重新识别分区。")
        input("Press Enter after reconnecting / 接回后按 Enter: ")
        matches = []
        for candidate in usb_disks():
            try:
                identity = usb_identity(candidate)
            except ValueError:
                continue
            if identity[:3] == original[:3]:
                matches.append(candidate)
        if len(matches) != 1:
            raise ValueError("Could not uniquely identify the reconnected USB drive.")
        device = matches[0]
        target = f"/dev/{device}"
        print("Writing the portable UEFI fallback / 写入通用 UEFI 启动入口")
        ensure_fallback(device, original, old_esp_uuids)
        run("diskutil", "unmountDisk", target)
        if usb_identity(device)[:3] != original[:3]:
            raise ValueError("USB identity changed before the boot check.")
        check = Path(temp) / "check-vars.fd"
        shutil.copyfile(template, check)
        print("3/3  Verification VM: close its window after the USB reaches the installed login screen.")
        print("     验证虚拟机使用全新固件设置和临时写入层。看到已安装系统的登录界面后关闭窗口。")
        run("sudo", *vm_command(qemu, code, check, f"/dev/r{device}"))
        if input("Did the USB boot to the installed login screen? [y/N] / 是否启动成功？ ") != "y":
            raise ValueError("UEFI boot has not been confirmed. The USB has been left connected.")
    if usb_identity(device)[:3] != original[:3]:
        raise ValueError("USB identity changed before ejecting.")
    run("diskutil", "eject", target)
    print("USB ejected. / U 盘已安全弹出。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", nargs="?", type=Path, help="Path to the complete ISO")
    parser.add_argument("disk", nargs="?", help="External USB whole disk, such as disk4")
    parser.add_argument("--sha256", help="Published checksum, required when using an older ISO")
    parser.add_argument("--list", action="store_true", help="List eligible external USB disks")
    args = parser.parse_args()
    if not args.list and (not args.iso or not re.fullmatch(r"disk[0-9]+", args.disk or "")):
        parser.error("specify the ISO and a whole disk (diskN), or use --list")
    if sys.platform != "darwin":
        parser.error("this installer runs on macOS")
    try:
        if args.list:
            found = False
            for disk in usb_disks():
                try:
                    name, size, *_ = usb_identity(disk)
                except ValueError:
                    continue
                print(f"{disk}\t{size / 1e9:.1f} GB\t{name}")
                found = True
            if not found:
                print("No writable external USB disk found. / 未发现可写的外接 U 盘。")
        else:
            install(args.iso.resolve(), args.disk, args.sha256)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"Stopped / 已停止: {error}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped / 已停止")


if __name__ == "__main__":
    main()

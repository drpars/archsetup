"""Cloudflare WARP(+) as a plain WireGuard profile: wgcf + wg-quick.

Why wgcf and not Cloudflare's own client: the official Linux client is only
in the AUR (cloudflare-warp-bin), a closed-source daemon running as root.
wgcf is in [extra], registers a device through the same (undocumented) API
and writes an ordinary wg-quick profile, so the tunnel is the kernel's
WireGuard and nothing of Cloudflare's runs on the machine. The cost is that
the API is not a published one and can change under wgcf.

Four things shape the task:

**Registering opens a device on Cloudflare's side.** WARP+ licences carry a
device quota, and every `wgcf register` takes one more slot. So an existing
account file is always reused, and a new registration is only made after
saying so and asking. A reinstall that did not keep
/etc/wireguard/wgcf-account.toml registers again; whether the old device
keeps holding its slot was not measured, which is why the warning tells the
user to keep the file.

**The licence key is a secret.** It is read with getpass (tasks run with the
TUI suspended, on a real terminal), never echoed, and never passed through
pacman.run -- that helper prints every command it runs, which would put the
key on the screen and in any scrollback. wgcf documents no other input than
`--license-key`, so the key is visible in the process arguments while that
one call runs.

**`wg-quick` needs `resolvconf` for the profile's DNS= line**, and the
provider that fits archsetup's network stack is systemd-resolvconf
(resolvectl underneath). That only works where systemd-resolved runs, which
is what the installer sets up together with systemd-networkd. On a
NetworkManager machine the resolvconf provider can collide with how NM
handles DNS; that was not measured, so the task refuses there and says why,
the same line net_static draws.

**The tunnel is not started, and not enabled unless asked.** Bringing it up
reroutes all traffic, and starting at boot is a choice the user makes.
"""

from __future__ import annotations

import getpass
import socket
import subprocess
from pathlib import Path

from . import i18n, pacman, services
from .pacman import run
from .prompt import ask_yes

t = i18n.t

PACKAGES = ["wgcf", "wireguard-tools", "systemd-resolvconf"]
WG_DIR = Path("/etc/wireguard")
ACCOUNT = WG_DIR / "wgcf-account.toml"
PROFILE = WG_DIR / "wgcf.conf"
UNIT = "wg-quick@wgcf"
NM_UNIT = "NetworkManager"
NETWORKD_UNIT = "systemd-networkd"
RESOLVED_UNIT = "systemd-resolved"


def _stack_ok() -> bool:
    if services.is_active(NM_UNIT):
        print(t("warp.owner_nm"))
        return False
    for unit in (NETWORKD_UNIT, RESOLVED_UNIT):
        if not services.is_active(unit):
            print(t("warp.unit_inactive", unit=unit))
            return False
    return True


def _root_file_exists(path: Path) -> bool:
    # /etc/wireguard is 700 root: an unprivileged stat cannot tell "absent"
    # from "not allowed to look", and False there would register a device.
    return subprocess.call(["sudo", "test", "-f", str(path)]) == 0


def _wgcf(*args: str) -> list[str]:
    # env -C: wgcf runs inside the 700 directory, so anything it drops next
    # to the files stays there. A cwd= on our side cannot enter it.
    return ["sudo", "env", "-C", str(WG_DIR), "wgcf", "--config", str(ACCOUNT), *args]


def _set_license(key: str) -> int:
    cmd = _wgcf("update", "--license-key", key)
    shown = _wgcf("update", "--license-key", "********")
    print(f"\033[1;36m$ {' '.join(shown)}\033[0m")
    return subprocess.call(cmd, stdout=subprocess.DEVNULL)


def setup() -> int:
    if not _stack_ok():
        return 1

    rc = pacman.install(PACKAGES, [])
    if rc != 0:
        return rc

    rc = run(["sudo", "install", "-d", "-m", "700", str(WG_DIR)])
    if rc != 0:
        return rc

    if _root_file_exists(ACCOUNT):
        print(t("warp.account_reused", path=ACCOUNT))
    else:
        print(t("warp.register_warning", path=ACCOUNT))
        if not ask_yes(t("warp.register_q")):
            print(t("msg.cancelled"))
            return 0
        name = f"{socket.gethostname()}-linux"
        rc = run(_wgcf("register", "--accept-tos", "--name", name))
        if rc != 0:
            return rc

    try:
        key = getpass.getpass(t("warp.key_q") + " ")
    except EOFError:
        key = ""
    key = key.strip()
    if key:
        rc = _set_license(key)
        del key
        if rc != 0:
            print(t("warp.license_failed"))
            return rc
        print(t("warp.license_set"))
    else:
        print(t("warp.license_skipped"))

    if _root_file_exists(PROFILE) and not ask_yes(t("warp.profile_overwrite_q", path=PROFILE)):
        print(t("warp.profile_kept", path=PROFILE))
    else:
        rc = run(_wgcf("generate", "--profile", str(PROFILE)))
        if rc != 0:
            return rc

    rc = run(["sudo", "chmod", "600", str(ACCOUNT), str(PROFILE)])
    if rc != 0:
        return rc

    if ask_yes(t("warp.enable_q", unit=UNIT)):
        rc = services.enable(UNIT)
        if rc != 0:
            return rc

    print(t("warp.done", unit=UNIT))
    return 0

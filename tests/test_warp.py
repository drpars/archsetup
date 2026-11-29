"""Cloudflare WARP gorevi: cihaz kotasi, gizli anahtar, ag yigini kapisi."""

from __future__ import annotations

import pytest

from archsetup.core import warp

KEY = "fake-licence-for-tests"  # gitleaks'e takilmayacak kadar dusuk entropili


@pytest.fixture
def env(monkeypatch, runlog):
    """networkd + resolved calisiyor, paketler kuruluyor, hicbir dosya yok."""
    state = {
        "active": {"systemd-networkd", "systemd-resolved"},
        "files": set(),  # sudo test -f'in "var" dedigi yollar
        "answers": {},  # ceviri anahtari -> ask_yes cevabi
        "key": "",
        "calls": [],  # subprocess.call'a giden komutlar
        "installed": [],
    }
    monkeypatch.setattr(warp.services, "is_active", lambda u: u in state["active"])
    monkeypatch.setattr(warp.services, "enable",
                        lambda u: runlog(["sudo", "systemctl", "enable", u]))
    monkeypatch.setattr(warp.pacman, "install",
                        lambda repo, aur: state["installed"].append(repo) or 0)
    monkeypatch.setattr(warp, "run", runlog)

    def fake_call(cmd, **kwargs):
        state["calls"].append(cmd)
        if cmd[:3] == ["sudo", "test", "-f"]:
            return 0 if cmd[3] in state["files"] else 1
        return 0

    monkeypatch.setattr(warp.subprocess, "call", fake_call)
    monkeypatch.setattr(warp.getpass, "getpass", lambda prompt: state["key"])
    monkeypatch.setattr(warp.socket, "gethostname", lambda: "kutu")

    def fake_ask(question):
        for key, answer in state["answers"].items():
            if warp.t(key, path=warp.PROFILE, unit=warp.UNIT) == question:
                return answer
        return False

    monkeypatch.setattr(warp, "ask_yes", fake_ask)
    state["runlog"] = runlog
    return state


def _wgcf_verbs(runlog):
    return [c[c.index("wgcf") + 3] for c in runlog.calls if "wgcf" in c]


def test_networkmanager_machine_is_refused_before_anything_runs(env, capsys):
    """NM yaninda resolvconf saglayicisinin davranisi olculmedi: dur, nedenini soyle."""
    env["active"].add("NetworkManager")

    assert warp.setup() != 0
    assert env["installed"] == []
    assert env["runlog"].calls == []
    assert "NetworkManager" in capsys.readouterr().out


def test_without_resolved_the_dns_line_has_nowhere_to_go(env):
    env["active"].discard("systemd-resolved")

    assert warp.setup() != 0
    assert env["installed"] == []


def test_existing_account_is_reused_and_no_device_is_registered(env):
    """Her kayit Cloudflare'de yeni cihaz acar ve WARP+ kotasindan yer."""
    env["files"].add(str(warp.ACCOUNT))

    assert warp.setup() == 0

    assert env["installed"] == [warp.PACKAGES]
    assert _wgcf_verbs(env["runlog"]) == ["generate"]


def test_declining_registration_stops_without_touching_the_account(env):
    assert warp.setup() == 0  # ask_yes varsayilan: hayir
    assert "register" not in _wgcf_verbs(env["runlog"])
    assert "generate" not in _wgcf_verbs(env["runlog"])


def test_registration_runs_inside_the_root_only_directory(env):
    env["answers"]["warp.register_q"] = True

    assert warp.setup() == 0

    register = next(c for c in env["runlog"].calls if "register" in c)
    assert register[:4] == ["sudo", "env", "-C", str(warp.WG_DIR)]
    assert register[register.index("--name") + 1] == "kutu-linux"
    assert ["sudo", "install", "-d", "-m", "700", str(warp.WG_DIR)] in env["runlog"].calls


def test_licence_key_never_reaches_the_printing_runner(env, capsys):
    """pacman.run her komutu ekrana basar; anahtar oradan gecmemeli."""
    env["files"].add(str(warp.ACCOUNT))
    env["key"] = f"  {KEY}\n"

    assert warp.setup() == 0

    assert all(KEY not in " ".join(c) for c in env["runlog"].calls)
    assert KEY not in capsys.readouterr().out
    update = next(c for c in env["calls"] if "update" in c)
    assert update[-2:] == ["--license-key", KEY]


def test_empty_key_leaves_the_licence_alone(env):
    env["files"].add(str(warp.ACCOUNT))

    assert warp.setup() == 0
    assert not any("update" in c for c in env["calls"])


def test_existing_profile_is_kept_unless_the_user_says_regenerate(env):
    env["files"] |= {str(warp.ACCOUNT), str(warp.PROFILE)}

    assert warp.setup() == 0
    assert "generate" not in _wgcf_verbs(env["runlog"])


def test_tunnel_is_never_started_and_enabled_only_when_asked(env):
    env["files"].add(str(warp.ACCOUNT))

    assert warp.setup() == 0
    assert not any("systemctl" in c for c in env["runlog"].calls)

    env["runlog"].calls.clear()
    env["answers"]["warp.enable_q"] = True
    assert warp.setup() == 0
    systemctl = [c for c in env["runlog"].calls if "systemctl" in c]
    assert systemctl == [["sudo", "systemctl", "enable", warp.UNIT]]  # --now yok

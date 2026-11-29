"""Post-install tasks: dotfiles, sddm, kmscon, network, asus, virt, waydroid."""

import json
import os
import shutil
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from archsetup.core import (
    asus,
    audio_dsp,
    blockdev,
    coding_agents,
    coredump,
    diskwipe,
    dkms,
    dotfiles,
    ethernet_pm,
    greetd,
    i18n,
    iwd,
    hardware,
    gpuconfig,
    kmscon,
    network,
    nvidia_laptop,
    nvme,
    repos,
    sddm,
    sysedit,
    tasks,
    trim,
    virt,
    waydroid,
    wifi_power_save,
    writeback,)


@pytest.fixture
def dot_env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".config").mkdir(parents=True)
    repo = tmp_path / "repo"
    (repo / "config" / "kitty").mkdir(parents=True)
    (repo / "config" / "kitty" / "kitty.conf").write_text("font_size 12\n")
    (repo / "home").mkdir()
    (repo / "home" / ".zshrc").write_text("alias ll='ls -la'\n")
    (repo / "local" / "share" / "applications").mkdir(parents=True)
    (repo / "local" / "share" / "applications" / "nvim.desktop").write_text("[Desktop Entry]\n")
    (repo / "local" / "share" / "color-schemes").mkdir()
    backup = tmp_path / "backup"
    backup.mkdir()

    monkeypatch.setattr(dotfiles, "DOTFILES_DIR", repo)
    monkeypatch.setattr(
        dotfiles,
        "SECTIONS",
        {
            "config": ("config", home / ".config"),
            "home": ("home", home),
            "local": ("local/share", home / ".local" / "share"),
        },
    )
    monkeypatch.setattr(dotfiles, "_backup_dir", lambda: backup)
    return tmp_path


def test_list_items(dot_env):
    assert dotfiles.list_items("config") == ["kitty"]
    assert dotfiles.list_items("home") == [".zshrc"]


def test_local_section_starts_below_share(dot_env):
    """Ogeler share/ degil, onun icindekiler olmali.

    Tek oge "share" olsaydi onu baglamak ~/.local/share'in tamamini --
    her uygulamanin verisini -- depodaki iki klasorle degistirirdi.
    """
    assert dotfiles.list_items("local") == ["applications", "color-schemes"]
    assert dotfiles.section_target("local").name == "share"


def test_local_items_are_linked_into_local_share(dot_env):
    assert dotfiles.symlink_items("local", ["applications"]) == 0

    linked = dot_env / "home" / ".local" / "share" / "applications"
    assert linked.is_symlink()
    assert (linked / "nvim.desktop").is_file()


def test_symlink_backs_up_and_validates(dot_env):
    target = dot_env / "home" / ".config" / "kitty"
    target.mkdir()
    (target / "old.conf").write_text("old\n")

    assert dotfiles.symlink_items("config", ["kitty"]) == 0
    assert target.is_symlink()
    assert (target / "kitty.conf").read_text() == "font_size 12\n"
    assert (dot_env / "backup" / "kitty" / "old.conf").exists()


def test_validate_detects_broken_link(dot_env):
    dotfiles.symlink_items("config", ["kitty"])
    shutil.rmtree(dot_env / "repo" / "config" / "kitty")
    assert dotfiles.validate_items("config", ["kitty"]) == 1


@pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync required")
def test_copy_via_rsync(dot_env, monkeypatch):
    monkeypatch.setattr(dotfiles, "ask_yes", lambda prompt: True)
    assert dotfiles.copy_items("home", [".zshrc"]) == 0
    copied = dot_env / "home" / ".zshrc"
    assert copied.read_text() == "alias ll='ls -la'\n" and not copied.is_symlink()


@pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync required")
def test_wallpapers_land_flat_and_spare_local_only_folders(dot_env, monkeypatch):
    """Depo, Resimler dizininin aynasi: kokunde klasorlerin kendisi var.

    Repo kokunu Pictures/Wallpaper'a kopyalamak bu yuzden
    Pictures/Wallpaper/Wallpaper uretiyordu. Ayrica --delete, depoda
    olmayan yerel bir klasoru (ScreenShot) silmemeli.
    """
    wall = dot_env / "wall"
    (wall / ".git").mkdir(parents=True)
    (wall / "Wallpaper").mkdir()
    (wall / "Wallpaper" / "sunset.jpg").write_text("img")
    (wall / "Icons").mkdir()
    (wall / "Icons" / "folder.png").write_text("icon")

    pics = dot_env / "Pictures"
    (pics / "ScreenShot").mkdir(parents=True)
    (pics / "ScreenShot" / "shot.png").write_text("mine")

    monkeypatch.setattr(dotfiles, "WALLPAPER_REPO_DIR", wall)
    monkeypatch.setattr(dotfiles, "ensure_repo", lambda name, target: 0)
    monkeypatch.setattr(dotfiles, "_xdg_dir", lambda name, fb: pics)
    monkeypatch.setattr(dotfiles, "ask_yes", lambda prompt: True)

    assert dotfiles.install_wallpapers() == 0
    assert (pics / "Wallpaper" / "sunset.jpg").exists()
    assert (pics / "Icons" / "folder.png").exists()
    assert not (pics / "Wallpaper" / "Wallpaper").exists()  # ic ice gecmemeli
    assert (pics / "ScreenShot" / "shot.png").exists()  # --delete buraya ulasmamali
    assert not (pics / "Wallpaper" / ".git").exists()


def test_wallpaper_link_is_created_when_missing(dot_env, monkeypatch):
    wall_dir = dot_env / "Pictures" / "Wallpaper"
    wall_dir.mkdir(parents=True)
    (wall_dir / "b.jpg").write_text("img")
    (wall_dir / "a.png").write_text("img")
    link = dot_env / "state" / "wallpaper"
    monkeypatch.setattr(dotfiles, "WALLPAPER_LINK", link)

    assert dotfiles._ensure_wallpaper_link(wall_dir) == 0
    assert link.is_symlink()
    assert Path(os.readlink(link)).name == "a.png"


def test_existing_wallpaper_choice_is_left_alone(dot_env, monkeypatch):
    """Calisan baglanti kullanicinin secimi; wallselect onu yaziyor."""
    wall_dir = dot_env / "Pictures" / "Wallpaper"
    wall_dir.mkdir(parents=True)
    (wall_dir / "a.png").write_text("img")
    (wall_dir / "secilen.jpg").write_text("img")
    link = dot_env / "state" / "wallpaper"
    link.parent.mkdir()
    os.symlink(wall_dir / "secilen.jpg", link)
    monkeypatch.setattr(dotfiles, "WALLPAPER_LINK", link)

    assert dotfiles._ensure_wallpaper_link(wall_dir) == 0
    assert Path(os.readlink(link)).name == "secilen.jpg"


def test_broken_wallpaper_link_is_replaced(dot_env, monkeypatch):
    wall_dir = dot_env / "Pictures" / "Wallpaper"
    wall_dir.mkdir(parents=True)
    (wall_dir / "a.png").write_text("img")
    link = dot_env / "state" / "wallpaper"
    link.parent.mkdir()
    os.symlink(wall_dir / "silinmis.jpg", link)
    monkeypatch.setattr(dotfiles, "WALLPAPER_LINK", link)

    assert dotfiles._ensure_wallpaper_link(wall_dir) == 0
    assert Path(os.readlink(link)).name == "a.png"


def test_wallpapers_refuses_an_unexpected_repo_layout(dot_env, monkeypatch):
    """Kokunde klasor yoksa duz dosyalari Resimler'e sacmak yerine dur."""
    wall = dot_env / "wall"
    wall.mkdir()
    (wall / "sunset.jpg").write_text("img")
    monkeypatch.setattr(dotfiles, "WALLPAPER_REPO_DIR", wall)
    monkeypatch.setattr(dotfiles, "ensure_repo", lambda name, target: 0)
    monkeypatch.setattr(dotfiles, "_xdg_dir", lambda name, fb: dot_env / "Pictures")
    monkeypatch.setattr(dotfiles, "ask_yes", lambda prompt: pytest.fail("sorulmamaliydi"))

    assert dotfiles.install_wallpapers() != 0


def test_sddm_silent(tmp_path, monkeypatch, fake_write):
    installed = []
    cap = []
    monkeypatch.setattr(sddm, "sudo_write", fake_write)
    monkeypatch.setattr(sddm, "_sddm_installed", lambda: True)
    monkeypatch.setattr(
        sddm.pacman, "install", lambda repo, aur: installed.append((repo, aur)) or 0
    )
    monkeypatch.setattr(sddm, "SDDM_CONF", tmp_path / "sddm.conf")
    monkeypatch.setattr(sddm, "install_avatar", lambda: 0)
    monkeypatch.setattr(sddm, "install_cursor_cap", lambda: cap.append(True) or 0)

    assert sddm.install_silent() == 0
    assert "Current=silent" in (tmp_path / "sddm.conf").read_text()
    # The cursor theme line carries an undeclared dependency; see install_silent.
    assert installed == [(["xorg-xsetroot"], ["sddm-silent-theme"])]
    assert cap == [True]

    # Declining the config declines the cursor file with it: it names the same
    # theme, and half of it applied is a greeter with two different cursors.
    (tmp_path / "sddm.conf").write_text("[Theme]\nCurrent=elsewhere\n")
    monkeypatch.setattr(sddm, "ask_yes", lambda prompt: False)
    cap.clear()
    assert sddm.install_silent() == 0
    assert cap == []

    monkeypatch.setattr(sddm, "_sddm_installed", lambda: False)
    assert sddm.install_silent() == 1


def _greetd_env(tmp_path, monkeypatch, fake_write, runlog, current: str):
    """A fake /etc/greetd/config.toml holding `current` as its greeter command."""
    conf = tmp_path / "config.toml"
    conf.write_text(f'[terminal]\nvt = 1\n\n[default_session]\ncommand = "{current}"\n')
    monkeypatch.setattr(greetd, "CONFIG", conf)
    monkeypatch.setattr(greetd, "TUIGREET_CONFIG", tmp_path / "tuigreet.toml")
    monkeypatch.setattr(sysedit, "run", runlog)
    monkeypatch.setattr(sysedit, "sudo_write", fake_write)
    return conf


def test_greetd_rewrites_the_shipped_agreety_config_without_asking(
    tmp_path, monkeypatch, fake_write, runlog
):
    """The package's own config is not a choice anyone made.

    greetd ships /etc/greetd/config.toml, so the file always exists and a
    plain "overwrite?" prompt would fire on every single fresh install. An
    always-yes question is one people stop reading, so the shipped agreety
    command is treated as "nobody has been here yet".
    """
    conf = _greetd_env(
        tmp_path, monkeypatch, fake_write, runlog, "agreety --cmd /bin/sh"
    )
    monkeypatch.setattr(
        greetd, "ask_yes", lambda prompt: pytest.fail("sorulmamaliydi")
    )

    assert greetd.configure() == 0
    assert f'command = "{greetd.GREETER_CMD}"' in conf.read_text()
    # Backed up rather than replaced outright, like every other config here.
    assert ["sudo", "cp", str(conf), f"{conf}.bak"] in runlog.calls


def test_greetd_asks_before_taking_a_greeter_someone_else_chose(
    tmp_path, monkeypatch, fake_write, runlog
):
    """Declining has to leave the file byte-identical, not merely unenabled.

    The case this protects is real and lives one repo over: dotfiles' greetd
    section writes `tuigreet --config /etc/tuigreet/config.toml`, which is
    where that machine's palette, session and clock come from. Overwriting it
    with this module's flag line would look like an upgrade and quietly drop
    all of it.
    """
    dotfiles_cmd = "tuigreet --config /etc/tuigreet/config.toml"
    conf = _greetd_env(tmp_path, monkeypatch, fake_write, runlog, dotfiles_cmd)
    before = conf.read_text()
    asked = []
    monkeypatch.setattr(greetd, "ask_yes", lambda prompt: asked.append(prompt) or False)

    assert greetd.configure() == 0
    assert conf.read_text() == before
    assert len(asked) == 1
    # The prompt names what is being replaced; "a file exists" would not let
    # anyone tell this case from the shipped default.
    assert dotfiles_cmd in asked[0]

    # Saying yes is the other half, and it does write.
    monkeypatch.setattr(greetd, "ask_yes", lambda prompt: True)
    assert greetd.configure() == 0
    assert f'command = "{greetd.GREETER_CMD}"' in conf.read_text()


def test_greetd_never_writes_the_flag_that_would_void_its_own_flags(tmp_path):
    """--config is the one tuigreet flag this module must not write.

    Measured 2026-09-07, greetd-tuigreet 0.11.1-2, `--dump-config` both ways:
    with `--config <file>` the file wins outright (`--width 42` reported the
    file's 80, `--title` reported false, both exit 0); without it the same
    file is still read -- it is tuigreet's default path -- but only fills in
    what the command line leaves alone (42 and true, while window_padding
    still came from the file).

    So writing --config here would silently demote every flag beside it to
    decoration. The greeter would still come up, which is what makes it worth
    a test rather than a comment.
    """
    # Parsed rather than grepped: the template's own comment explains why
    # --config is absent, so a substring search over the file finds it and
    # passes for the wrong reason. Parsing also proves the file greetd is
    # handed is valid TOML, which nothing else here checks.
    written = tomllib.loads(greetd.CONFIG_TEMPLATE)
    assert "--config" not in written["default_session"]["command"]
    assert written["default_session"]["command"] == greetd.GREETER_CMD
    assert written["default_session"]["user"] == "greeter"
    assert written["terminal"]["vt"] == 1


def test_greetd_names_the_second_config_file_when_there_is_one(
    tmp_path, monkeypatch, fake_write, runlog, capsys
):
    """Two files decide how the greeter looks; the run has to say so.

    Everything the flags do not name -- colours, session command, layout --
    comes from /etc/tuigreet/config.toml when it exists. Printing nothing
    would leave whoever next wants to change a colour editing the file this
    module just wrote, where no colour is.
    """
    _greetd_env(tmp_path, monkeypatch, fake_write, runlog, "agreety --cmd /bin/sh")
    (tmp_path / "tuigreet.toml").write_text("[display]\nshow_time = true\n")

    assert greetd.configure() == 0
    assert "tuigreet.toml" in capsys.readouterr().out


def test_greetd_says_the_appearance_step_is_missing_on_a_fresh_machine(
    tmp_path, monkeypatch, fake_write, runlog, capsys
):
    """The run that most needs telling is the one that used to say nothing.

    The message above fires only when /etc/tuigreet/config.toml already
    exists, which on a fresh machine it does not -- so the first install, the
    one that leaves no colours, no session command and no console palette,
    was the silent one. It did not look silent: greetd enabled, a greeter on
    the next boot, exit 0.

    The concrete script is named only when it is actually here. An
    unconditional path would be a claim about another repo's layout, and that
    is the failure this branch was handed over for.
    """
    _greetd_env(tmp_path, monkeypatch, fake_write, runlog, "agreety --cmd /bin/sh")
    monkeypatch.setattr(greetd.dotfiles, "DOTFILES_DIR", tmp_path / "dotfiles")

    assert greetd.configure() == 0
    without_repo = capsys.readouterr().out
    assert i18n.t("greetd.appearance_pending") in without_repo
    assert "install.sh" not in without_repo

    script = tmp_path / "dotfiles" / "greetd" / "install.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\n")
    assert greetd.configure() == 0
    assert str(script) in capsys.readouterr().out


def test_sddm_cursor_theme_is_one_name():
    """Both greeter cursor paths must be told the same theme.

    sddm.conf feeds the root arrow (libXcursor, via XCURSOR_THEME) and the cap
    file feeds the theme's own cursorShapes (libxcb-cursor, which never reads
    that variable). Hardcoding either one is invisible until you look at the
    login screen, so the two names come from one constant.
    """
    assert f"CursorTheme={sddm.CURSOR_THEME}\n" in sddm.SILENT_CONF
    assert f"Inherits={sddm.CURSOR_THEME}\n" in sddm.CURSOR_CAP


def _passwd_stub(line):
    def run(cmd, **kwargs):
        assert cmd == ["getent", "passwd", sddm.GREETER_USER]
        return SimpleNamespace(returncode=0 if line else 2, stdout=line)

    return run


def test_sddm_cursor_cap(tmp_path, monkeypatch):
    home = tmp_path / "var" / "lib" / "sddm"
    home.mkdir(parents=True)
    dirs, placed = [], []
    # GECOS holds spaces ("SDDM Greeter Account") -- a whitespace split would
    # fold three fields into one and hand back the wrong home.
    monkeypatch.setattr(
        sddm.subprocess,
        "run",
        _passwd_stub(f"sddm:x:959:959:SDDM Greeter Account:{home}:/usr/bin/nologin\n"),
    )
    monkeypatch.setattr(
        sddm, "sudo_mkdir", lambda p, o, m: dirs.append((p, o, m)) or 0
    )
    monkeypatch.setattr(
        sddm, "sudo_install", lambda p, c, o, m: placed.append((p, c, o, m)) or 0
    )

    assert sddm.install_cursor_cap() == 0
    assert dirs == [
        (home / ".local", "sddm", "700"),
        (home / ".local" / "share", "sddm", "700"),
        (home / ".local" / "share" / "icons", "sddm", "700"),
        (home / ".local" / "share" / "icons" / "default", "sddm", "700"),
    ]
    target, content, owner, mode = placed[0]
    assert target == home / sddm.CURSOR_CAP_RELATIVE
    assert f"Inherits={sddm.CURSOR_THEME}" in content
    assert (owner, mode) == ("sddm", "644")


@pytest.mark.parametrize(
    "line",
    [
        "",                                        # no such account
        "sddm:x:959:959::/var/lib/absent:/bin/nologin\n",  # home not on disk
        "sddm:x:959:959::\n",                      # passwd entry without a home
    ],
)
def test_sddm_cursor_cap_without_a_home(monkeypatch, line):
    """No home, no file -- and no failure: the theme itself still installed."""
    monkeypatch.setattr(sddm.subprocess, "run", _passwd_stub(line))
    monkeypatch.setattr(
        sddm, "sudo_mkdir", lambda p, o, m: pytest.fail("yazilmamaliydi")
    )
    monkeypatch.setattr(
        sddm, "sudo_install", lambda p, c, o, m: pytest.fail("yazilmamaliydi")
    )

    assert sddm.install_cursor_cap() == 0


@pytest.fixture
def avatar_env(tmp_path, monkeypatch, runlog):
    pictures = tmp_path / "Resimler"
    (pictures / "Icons").mkdir(parents=True)
    theme = tmp_path / "themes" / "silent"
    theme.mkdir(parents=True)

    monkeypatch.setattr(sddm.dotfiles, "_xdg_dir", lambda name, fb: pictures)
    monkeypatch.setattr(sddm, "CHANGE_AVATAR", theme / "change_avatar.sh")
    monkeypatch.setattr(sddm, "FACES_DIR", tmp_path / "faces")
    monkeypatch.setattr(sddm, "run", runlog)
    monkeypatch.setattr(sddm.shutil, "which", lambda name: "/usr/bin/mogrify")
    monkeypatch.setattr(sddm, "ask_yes", lambda prompt: True)
    return SimpleNamespace(pictures=pictures, theme=theme, runlog=runlog)


def test_avatar_calls_the_theme_script(avatar_env):
    (avatar_env.pictures / sddm.AVATAR_RELATIVE).write_bytes(b"png")
    (avatar_env.theme / "change_avatar.sh").write_text("#!/bin/bash\n")

    assert sddm.install_avatar() == 0

    called = avatar_env.runlog.calls[-1]
    assert called[0] == "bash"
    assert called[1].endswith("change_avatar.sh")


def test_avatar_without_a_source_is_not_an_error(avatar_env):
    """Kaynak resim kisiye ozel; yoksa kurulum durmaz, avatar kurulmaz."""
    (avatar_env.theme / "change_avatar.sh").write_text("#!/bin/bash\n")

    assert sddm.install_avatar() == 0
    assert avatar_env.runlog.calls == []


def test_avatar_without_the_theme_script_is_not_an_error(avatar_env):
    (avatar_env.pictures / sddm.AVATAR_RELATIVE).write_bytes(b"png")

    assert sddm.install_avatar() == 0
    assert avatar_env.runlog.calls == []


def test_kmscon(tmp_path, monkeypatch, fake_write, runlog):
    services_log = []
    installed = []
    monkeypatch.setattr(kmscon, "sudo_write", fake_write)
    monkeypatch.setattr(kmscon, "run", runlog)
    monkeypatch.setattr(kmscon, "_ask_tty", lambda: 4)
    monkeypatch.setattr(kmscon, "_ask_size", lambda: 18)
    monkeypatch.setattr(kmscon, "_ask_layout", lambda default: default)
    monkeypatch.setattr(kmscon, "_font", lambda: kmscon.FONT)
    monkeypatch.setattr(
        kmscon.pacman, "install", lambda repo, aur: installed.append((repo, aur)) or 0
    )
    monkeypatch.setattr(kmscon.services, "disable", lambda n: services_log.append(("d", n)) or 0)
    monkeypatch.setattr(kmscon.services, "enable", lambda n: services_log.append(("e", n)) or 0)
    monkeypatch.setattr(kmscon, "CONFIG", tmp_path / "kmscon" / "kmscon.conf")

    assert kmscon.install() == 0
    assert ("d", "getty@tty4.service") in services_log
    assert ("e", "kmsconvt@tty4.service") in services_log
    # Depodan, AUR'dan değil: extra/kmscon 10.0.1 aynı upstream'i paketliyor
    # (ölçüldü 2026-08-21, dosya listeleri birebir). AUR listesinin boş
    # kalması testin yarısı -- kmscon-git'e dönen bir değişiklik burada durur.
    assert installed == [(["kmscon"], [])]


def test_kmscon_takes_the_keyboard_from_vconsole(tmp_path, monkeypatch):
    vconsole = tmp_path / "vconsole.conf"
    vconsole.write_text('KEYMAP=trq\nFONT=ter-v22b\nXKBLAYOUT="tr"\nXKBMODEL=pc105\n')
    monkeypatch.setattr(kmscon, "VCONSOLE", vconsole)

    keys = kmscon.keyboard()
    assert keys["xkb-layout"] == "tr"
    assert keys["xkb-model"] == "pc105"

    conf = kmscon.build_config(16, kmscon.FONT, keys)
    # kmscon sistem klavyesini okumaz: xkb-layout yazılmazsa libxkbcommon
    # "us" düzenine düşer ve Türkçe VT'li makinede konsol İngilizce olur.
    assert "xkb-layout=tr" in conf
    # Bilinmeyen anahtar ölümcül değil ama her açılışta hata kaydı düşer.
    assert "font-dpi" not in conf


def test_kmscon_keyboard_falls_back_without_vconsole(tmp_path, monkeypatch):
    monkeypatch.setattr(kmscon, "VCONSOLE", tmp_path / "yok.conf")
    assert kmscon.keyboard()["xkb-layout"] == kmscon.DEFAULT_LAYOUT


@pytest.fixture
def samba_env(tmp_path, monkeypatch, fake_write, runlog):
    """network.configure() with everything privileged stubbed out."""
    enables, disables = [], []
    monkeypatch.setattr(network, "run", runlog)
    monkeypatch.setattr(network, "sudo_write", fake_write)
    monkeypatch.setattr(network.pacman, "install", lambda repo, aur: 0)
    monkeypatch.setattr(network.pacman, "is_installed", lambda p: True)
    monkeypatch.setattr(network.services, "enable", lambda n: enables.append(n) or 0)
    monkeypatch.setattr(network.services, "disable", lambda n: disables.append(n) or 0)
    monkeypatch.setattr(network, "_group_exists", lambda n: False)
    monkeypatch.setattr(network.getpass, "getuser", lambda: "drpars")
    monkeypatch.setattr(network.shutil, "which", lambda n: None)
    monkeypatch.setattr(network, "SMB_CONF", tmp_path / "smb.conf")
    # Drop-in ve unit varligi gercek makineden okunmamali; yoksa test
    # calistigi makineye gore farkli dala girer.
    monkeypatch.setattr(network, "WAIT_ONLINE_DROPIN", tmp_path / "any.conf")
    monkeypatch.setattr(network.services, "unit_exists", lambda n: False)
    return SimpleNamespace(enables=enables, disables=disables, runlog=runlog)


def test_network_group_before_chown(tmp_path, monkeypatch, samba_env):
    monkeypatch.setattr(network.prompt, "ask_yes", lambda q: True)

    assert network.configure() == 0
    conf = (tmp_path / "smb.conf").read_text()
    assert "log file = /var/log/samba/%m.log" in conf
    calls = samba_env.runlog.calls
    assert calls.index(["sudo", "groupadd", "-r", "sambashare"]) < calls.index(
        ["sudo", "chown", "root:sambashare", network.USERSHARES]
    )
    assert samba_env.enables == ["smb", "nmb", "avahi-daemon.service"]
    assert samba_env.disables == []


def test_samba_boot_answer_decides_enable_or_disable(monkeypatch, samba_env):
    """Saying no keeps smb/nmb off network-online.target's critical path."""
    monkeypatch.setattr(network.prompt, "ask_yes", lambda q: False)

    assert network.configure() == 0
    assert samba_env.disables == ["smb", "nmb"]
    assert samba_env.enables == ["avahi-daemon.service"]
    # Still restarted, so the shares work right now without a reboot.
    assert ["sudo", "systemctl", "restart", "smb.service", "nmb.service"] in (
        samba_env.runlog.calls
    )


def test_wait_online_dropin(tmp_path, monkeypatch, fake_write, runlog):
    dropin = tmp_path / "wait-online.d" / "any.conf"
    monkeypatch.setattr(network, "run", runlog)
    monkeypatch.setattr(network, "sudo_write", fake_write)
    monkeypatch.setattr(network.services, "unit_exists", lambda n: True)
    monkeypatch.setattr(network, "WAIT_ONLINE_DROPIN", dropin)

    assert network.wait_online_timeout() == 0
    text = dropin.read_text()
    # ExecStart must be cleared first; systemd appends otherwise.
    assert "ExecStart=\nExecStart=/usr/lib/systemd/systemd-networkd-wait-online" in text
    assert "--any --timeout=3" in text
    assert ["sudo", "systemctl", "daemon-reload"] in runlog.calls
    # The unit is throttled, never disabled: smb/nmb and the keyring sync are
    # ordered after network-online.target.
    assert not any("disable" in call for call in runlog.calls)


def test_wait_online_skipped_without_networkd(tmp_path, monkeypatch, runlog):
    written = []
    monkeypatch.setattr(network, "run", runlog)
    monkeypatch.setattr(network, "sudo_write", lambda p, c: written.append(p) or 0)
    monkeypatch.setattr(network.services, "unit_exists", lambda n: False)

    assert network.wait_online_timeout() == 0
    assert written == []
    assert runlog.calls == []


def test_asus_tools_come_from_the_repositories_with_no_aur_half(monkeypatch):
    """Tek yol kaldı: iki paket de [extra]'da (ölçüldü 2026-09-06).

    AUR yarısı **boş** olmalı, sadece "asusctl repo yarısında" değil: eski kod
    bu ikisini bir if/else'in öbür kolunda AUR'a yolluyordu ve o kol artık
    yanlış cevap -- resmi depodaki adı AUR'dan derlemek demek.
    """
    installs, enables = [], []
    monkeypatch.setattr(asus.pacman, "install",
                        lambda r, a: installs.append((tuple(r), tuple(a))) or 0)
    monkeypatch.setattr(asus.pacman, "is_installed", lambda p: p == "power-profiles-daemon")
    monkeypatch.setattr(asus.services, "enable", lambda n: enables.append(n) or 0)

    assert asus.install() == 0
    repo_pkgs, aur_pkgs = installs[0]
    assert {"asusctl", "rog-control-center"} <= set(repo_pkgs)
    assert aur_pkgs == ()
    assert enables == ["power-profiles-daemon"]  # yalnız kurulu paketin servisi
    # supergfxctl artık varsayılan kümede değil (upstream arşivledi)
    assert "supergfxctl" not in repo_pkgs + aur_pkgs


def test_asus_task_writes_no_repository_at_all():
    """Depo aygıtı 2026-09-06'da kalktı; geri gelmesi burada durur.

    Ölçüm: `pacman -Sl` extra/asusctl 6.4.0-2 ve extra/rog-control-center
    6.4.0-2 veriyor. Sıra kuralı ölmedi, sahibi değişti -- [ogc]'yi hâlâ
    yazan tek yer installer.base, ve orada gerekçesi linux-ogc. Bu görevin
    kendi anahtarını güvenip kendi stanza'sını yazması ise artık kullanıcıya
    gereksiz bir üçüncü taraf depo sormak demek.
    """
    for gone in ("setup_repo", "repo_usable", "has_repo", "REPO", "OUTRANKS",
                 "PACMAN_CONF", "sudo_write"):
        assert not hasattr(asus, gone), gone
    # Kural gerçekten kalkmadı, yalnız burada kullanılmıyor.
    assert repos.OGC.name == "ogc"
    assert repos.OUTRANKED == "g14"


def test_supergfxctl_is_gone_from_the_tool(tmp_path):
    """Kaldırıldı 2026-08-21: üstkaynak arşivli, hiçbir depoda yok, yalnız AUR.

    Görev de sabit de kalktı. Adı geri getiren bir değişiklik burada durur --
    yoksa "yeniden ekleyelim" sessizce kabul edilebilir bir öneri olur.
    """
    assert not hasattr(asus, "install_supergfx")
    assert not hasattr(asus, "SUPERGFX_PACKAGES")
    assert "asus-supergfx" not in {task.id for task in tasks.TASKS}


def test_nvidia_laptop_configure(tmp_path, monkeypatch, fake_write, runlog):
    enabled = []
    modprobe = tmp_path / "nvidia.conf"
    rules = tmp_path / "80-nvidia-pm.rules"
    monkeypatch.setattr(nvidia_laptop, "MODPROBE_CONF", modprobe)
    monkeypatch.setattr(nvidia_laptop, "UDEV_RULES", rules)
    monkeypatch.setattr(nvidia_laptop, "run", runlog)
    monkeypatch.setattr(sysedit, "run", runlog)
    monkeypatch.setattr(sysedit, "sudo_write", fake_write)
    monkeypatch.setattr(nvidia_laptop.hardware, "gpu_matches", lambda q: True)
    # Sasi gercek makineden okunmamali: CI konteynerinde hostnamectl yok,
    # orada gorev "bilinmiyor" dalina dusup soru sorardi.
    monkeypatch.setattr(nvidia_laptop.hardware, "is_laptop", lambda: True)
    monkeypatch.setattr(nvidia_laptop.pacman, "is_installed", lambda p: True)
    monkeypatch.setattr(nvidia_laptop.services, "unit_exists", lambda n: True)
    monkeypatch.setattr(nvidia_laptop.services, "enable", lambda n: enabled.append(n) or 0)
    monkeypatch.setattr(nvidia_laptop.services, "enable_now", lambda n: enabled.append(n) or 0)
    monkeypatch.setattr(
        nvidia_laptop.hardware,
        "nvidia_gpu_lines",
        lambda: ["01:00.0 VGA compatible controller: NVIDIA Corporation GA106M [RTX 3060]"],
    )

    assert nvidia_laptop.configure() == 0
    conf = modprobe.read_text()
    assert "NVreg_EnableS0ixPowerManagement=1" in conf
    assert "NVreg_DynamicPowerManagement=0x02" in conf
    # Ampere: hibrit dizüstüde fbdev dGPU'yu uyandırdığı için kapalı olmalı
    assert "fbdev=0" in conf
    assert "NVreg_EnableGpuFirmware" not in conf
    assert 'ATTR{power/control}="auto"' in rules.read_text()
    assert enabled == [
        *nvidia_laptop.SLEEP_SERVICES,
        nvidia_laptop.S2H_SERVICE,
        nvidia_laptop.POWERD_SERVICE,
    ]
    assert ["sudo", "mkinitcpio", "-P"] in runlog.calls
    assert ["sudo", "udevadm", "control", "--reload-rules"] in runlog.calls


def test_nvidia_laptop_turing_adds_firmware_option(monkeypatch):
    monkeypatch.setattr(
        nvidia_laptop.hardware,
        "nvidia_gpu_lines",
        lambda: ["01:00.0 VGA compatible controller: NVIDIA Corporation TU106M [RTX 2060]"],
    )
    assert "NVreg_EnableGpuFirmware=0" in nvidia_laptop.modprobe_content()


def test_write_with_backup_backs_up_differing_file(tmp_path, monkeypatch, fake_write, runlog):
    modprobe = tmp_path / "nvidia.conf"
    modprobe.write_text("options nvidia_drm modeset=1 fbdev=1\n")
    monkeypatch.setattr(sysedit, "run", runlog)
    monkeypatch.setattr(sysedit, "sudo_write", fake_write)

    rc, changed = sysedit.write_with_backup(modprobe, "new content\n")
    assert (rc, changed) == (0, True)
    assert ["sudo", "cp", str(modprobe), f"{modprobe}.bak"] in runlog.calls

    # İkinci çağrı: içerik aynı, yazma da yedekleme de yok
    runlog.calls.clear()
    assert sysedit.write_with_backup(modprobe, "new content\n") == (0, False)
    assert runlog.calls == []


def test_sudo_install_hands_install_a_readable_source(tmp_path, monkeypatch):
    """The temp file has to still exist, and be flushed, when install(1) runs."""
    target = tmp_path / "index.theme"
    seen = []

    def runner(cmd, **kwargs):
        seen.append(cmd)
        assert cmd[:2] == ["sudo", "install"]
        # Read it the way install(1) would: from the path, at call time.
        assert Path(cmd[-2]).read_text(encoding="utf-8") == "Inherits=X\n"
        return 0

    monkeypatch.setattr(sysedit, "run", runner)
    assert sysedit.sudo_install(target, "Inherits=X\n", "sddm", "644") == 0
    assert seen[0][2:-2] == ["-o", "sddm", "-g", "sddm", "-m", "644"]
    assert seen[0][-1] == str(target)


def test_sudo_mkdir_makes_one_directory(tmp_path, monkeypatch, runlog):
    monkeypatch.setattr(sysedit, "run", runlog)
    assert sysedit.sudo_mkdir(tmp_path / "icons", "sddm", "700") == 0
    assert runlog.calls == [
        ["sudo", "install", "-d", "-o", "sddm", "-g", "sddm", "-m", "700",
         str(tmp_path / "icons")]
    ]


def test_nvidia_laptop_requires_driver(monkeypatch):
    monkeypatch.setattr(nvidia_laptop.hardware, "gpu_matches", lambda q: True)
    monkeypatch.setattr(nvidia_laptop.pacman, "is_installed", lambda p: False)
    assert nvidia_laptop.configure() == 1


@pytest.fixture
def fake_nic(tmp_path, monkeypatch):
    """A sysfs tree with the measured NIC plus a device that must not match.

    The shape matters as much as the contents: /sys/bus/pci/devices/<addr> is a
    symlink into /sys/devices, and the lever's second half reaches the NIC's
    PARENT through that link. A flat directory of devices would make
    bridge_for() answer None for every test and quietly retire half the task.
    """
    tree = tmp_path / "devices" / "pci0000:00"
    devices = tmp_path / "pci-devices"
    devices.mkdir(parents=True)

    bridge = tree / "0000:00:02.3"
    (bridge / "power").mkdir(parents=True)
    (bridge / "power" / "control").write_text("auto\n")
    (bridge / "power" / "runtime_status").write_text("suspended\n")

    nic = bridge / "0000:03:00.0"
    (nic / "power").mkdir(parents=True)
    (nic / "vendor").write_text("0x10ec\n")
    (nic / "device").write_text("0x8125\n")
    (nic / "power" / "control").write_text("on\n")
    (nic / "power" / "runtime_status").write_text("active\n")
    (devices / "0000:03:00.0").symlink_to(nic)

    wifi_bridge = tree / "0000:00:02.1"
    wifi = wifi_bridge / "0000:02:00.0"
    (wifi / "power").mkdir(parents=True)
    (wifi / "vendor").write_text("0x8086\n")
    (wifi / "device").write_text("0x2725\n")
    (wifi / "power" / "control").write_text("auto\n")
    (devices / "0000:02:00.0").symlink_to(wifi)

    monkeypatch.setattr(ethernet_pm, "PCI_DEVICES", devices)
    # Sasi gercek makineden okunmamali: CI konteynerinde hostnamectl yok ve
    # gorev orada "bilinmiyor" dalina dusup soru sorardi.
    monkeypatch.setattr(ethernet_pm.hardware, "is_laptop", lambda: True)
    return devices / "0000:03:00.0"


def _udev_runner(nic, applies: bool, bridge_applies: bool = True):
    """Stand-in for udev: the trigger is what moves the attributes, or does not.

    Both halves are modelled, because the rule has two and they fail
    separately: ATTR{} parks the NIC at auto, RUN+= pins the parent at on. A
    stand-in that only did the first would let a task pass while the half that
    keeps the port alive never ran -- which is the exact failure this lever
    exists to prevent.
    """
    calls = []
    bridge = ethernet_pm.bridge_for(nic)

    def run(cmd, **kwargs):
        calls.append(cmd)
        if applies and cmd[:3] == ["sudo", "udevadm", "trigger"]:
            (nic / "power" / "control").write_text("auto\n")
            if bridge_applies and bridge is not None:
                (bridge / "power" / "control").write_text("on\n")
        return 0

    run.calls = calls
    return run


def test_ethernet_pm_writes_the_rule_and_triggers_it(
    tmp_path, monkeypatch, fake_nic, fake_write
):
    rules = tmp_path / "81-ethernet-pm.rules"
    runner = _udev_runner(fake_nic, applies=True)
    monkeypatch.setattr(ethernet_pm, "UDEV_RULES", rules)
    monkeypatch.setattr(ethernet_pm, "run", runner)
    monkeypatch.setattr(sysedit, "run", runner)
    monkeypatch.setattr(sysedit, "sudo_write", fake_write)

    assert ethernet_pm.configure() == 0
    assert 'ATTR{power/control}="auto"' in rules.read_text()
    assert "RUN+=" in rules.read_text()
    assert ["sudo", "udevadm", "control", "--reload-rules"] in runner.calls
    trigger = [cmd for cmd in runner.calls if cmd[:3] == ["sudo", "udevadm", "trigger"]]
    assert trigger == [["sudo", "udevadm", "trigger", "--action=add", str(fake_nic)]]
    bridge = ethernet_pm.bridge_for(fake_nic)
    assert bridge is not None
    assert (bridge / "power" / "control").read_text().strip() == "on"


def test_ethernet_pm_fails_when_the_rule_did_not_take(
    tmp_path, monkeypatch, fake_nic, fake_write, capsys
):
    """Yazmak yurulukte olmak degil: kural yazilip ayar degismezse gorev duser."""
    monkeypatch.setattr(ethernet_pm, "UDEV_RULES", tmp_path / "81-ethernet-pm.rules")
    monkeypatch.setattr(ethernet_pm, "run", _udev_runner(fake_nic, applies=False))
    monkeypatch.setattr(sysedit, "run", lambda cmd, **kw: 0)
    monkeypatch.setattr(sysedit, "sudo_write", fake_write)

    assert ethernet_pm.configure() != 0
    assert "power/control" in capsys.readouterr().out


def test_ethernet_pm_without_the_device_writes_nothing(tmp_path, monkeypatch):
    rules = tmp_path / "81-ethernet-pm.rules"
    monkeypatch.setattr(ethernet_pm, "PCI_DEVICES", tmp_path / "empty")
    monkeypatch.setattr(ethernet_pm, "UDEV_RULES", rules)

    assert ethernet_pm.configure() == 1
    assert not rules.exists()


def test_ethernet_pm_on_a_desktop_asks_and_takes_no_for_an_answer(
    tmp_path, monkeypatch, fake_nic
):
    rules = tmp_path / "81-ethernet-pm.rules"
    monkeypatch.setattr(ethernet_pm, "UDEV_RULES", rules)
    monkeypatch.setattr(ethernet_pm.hardware, "is_laptop", lambda: False)
    monkeypatch.setattr(ethernet_pm.hardware, "chassis", lambda: "desktop")
    monkeypatch.setattr(ethernet_pm, "ask_yes", lambda prompt: False)

    assert ethernet_pm.configure() == 0
    assert not rules.exists()


def test_ethernet_pm_rule_matches_only_what_was_measured():
    """Kural, olculen tek kimlige ve attr'i olan cihaza baglidir."""
    assert f'ATTR{{vendor}}=="{ethernet_pm.VENDOR}"' in ethernet_pm.UDEV_CONTENT
    assert f'ATTR{{device}}=="{ethernet_pm.DEVICE}"' in ethernet_pm.UDEV_CONTENT
    assert 'TEST=="power/control"' in ethernet_pm.UDEV_CONTENT
    # The parent is reached through $devpath, never through a written-down
    # address: this NIC's own address moved once already.
    assert "RUN+=" in ethernet_pm.UDEV_CONTENT
    assert "/sys$devpath/../power/control" in ethernet_pm.UDEV_CONTENT
    assert "0000:00:02.3" not in ethernet_pm.UDEV_CONTENT
    # udev bu dizinde yalnizca .rules ile bitenleri okur; baska bir uzanti
    # kurali sessizce yok sayar ve disaridan "kural ise yaramadi" gibi gorunur.
    assert ethernet_pm.UDEV_RULES.suffix == ".rules"
    assert ethernet_pm.UDEV_RULES.parent == Path("/etc/udev/rules.d")


def _off_recorder(nic, applies: bool):
    """disable()'in iki mekanizmasini tek diziye yazar.

    Dosya run() ile gidiyor, cihaz sudo_write() ile yaziliyor; aralarindaki
    sira gorevin dogru olmasinin kosulu, o yuzden ikisi ayni listeye dusuyor.
    """
    events = []

    def run(cmd, **kwargs):
        events.append(tuple(cmd))
        return 0

    def write(path, content):
        events.append(("write", str(path), content.strip()))
        if applies:
            Path(path).write_text(content)
        return 0

    return events, run, write


def _arm_off(monkeypatch, rules, runner, write, answer=True):
    monkeypatch.setattr(ethernet_pm, "UDEV_RULES", rules)
    monkeypatch.setattr(ethernet_pm, "run", runner)
    monkeypatch.setattr(ethernet_pm, "ask_yes", lambda prompt: answer)
    monkeypatch.setattr(sysedit, "sudo_write", write)


def test_ethernet_pm_off_removes_the_rule_before_it_writes_the_attribute(
    tmp_path, monkeypatch, fake_nic
):
    """Sira: kural yururlukteyken yazilan "on"u eslesen herhangi bir olay geri alir."""
    rules = tmp_path / "81-ethernet-pm.rules"
    rules.write_text(ethernet_pm.UDEV_CONTENT)
    (fake_nic / "power" / "control").write_text("auto\n")
    events, runner, write = _off_recorder(fake_nic, applies=True)
    _arm_off(monkeypatch, rules, runner, write)

    assert ethernet_pm.disable() == 0
    assert (fake_nic / "power" / "control").read_text().strip() == "on"
    assert ("sudo", "udevadm", "control", "--reload-rules") in events
    removed = events.index(("sudo", "rm", "-f", str(rules)))
    written = [i for i, event in enumerate(events) if event[0] == "write"]
    assert written and removed < written[0]


def test_ethernet_pm_off_still_wakes_a_device_no_rule_is_holding_at_auto(
    tmp_path, monkeypatch, fake_nic
):
    """Dosyayi silmek yururlukte olmak degildir.

    Kural yoksa bile cihaz "auto"da kalmis olabilir -- udev kurallari olayla
    calisir, silinen kural park etmis bir denetleyiciye hicbir sey soylemez.
    Gorev bu dalda hicbir dosyaya dokunmadan yalniz attribute'u yaziyor.
    """
    rules = tmp_path / "hic-yazilmadi.rules"
    (fake_nic / "power" / "control").write_text("auto\n")
    events, runner, write = _off_recorder(fake_nic, applies=True)
    _arm_off(monkeypatch, rules, runner, write)

    assert ethernet_pm.disable() == 0
    assert (fake_nic / "power" / "control").read_text().strip() == "on"
    assert [event for event in events if event[0] == "write"]
    assert not [event for event in events if event[:2] == ("sudo", "rm")]


def test_ethernet_pm_off_fails_when_the_attribute_did_not_change(
    tmp_path, monkeypatch, fake_nic, capsys
):
    """configure() ile ayni disiplin: yazilan sey ile cihazin tasidigi sey iki ayri iddia."""
    rules = tmp_path / "81-ethernet-pm.rules"
    rules.write_text(ethernet_pm.UDEV_CONTENT)
    (fake_nic / "power" / "control").write_text("auto\n")
    _events, runner, write = _off_recorder(fake_nic, applies=False)
    _arm_off(monkeypatch, rules, runner, write)

    assert ethernet_pm.disable() != 0
    assert "power/control" in capsys.readouterr().out


def test_ethernet_pm_off_does_nothing_when_it_is_already_off(
    tmp_path, monkeypatch, fake_nic
):
    """Kural yok, cihaz zaten "on": ne soru sorulur ne komut kosar."""
    events, runner, write = _off_recorder(fake_nic, applies=True)
    _arm_off(monkeypatch, tmp_path / "hic-yazilmadi.rules", runner, write)
    monkeypatch.setattr(
        ethernet_pm, "ask_yes", lambda prompt: pytest.fail("soru sorulmamaliydi")
    )

    assert ethernet_pm.disable() == 0
    assert events == []


def test_ethernet_pm_off_takes_no_for_an_answer(tmp_path, monkeypatch, fake_nic):
    """Bedeli olculu (0,88 W), o yuzden sorar -- ve hayir cevabi hicbir sey degistirmez."""
    rules = tmp_path / "81-ethernet-pm.rules"
    rules.write_text(ethernet_pm.UDEV_CONTENT)
    _set_state(fake_nic, "auto", "on")
    events, runner, write = _off_recorder(fake_nic, applies=True)
    _arm_off(monkeypatch, rules, runner, write, answer=False)

    assert ethernet_pm.disable() == 0
    assert events == []
    assert rules.exists()
    assert (fake_nic / "power" / "control").read_text().strip() == "auto"
    assert (
        ethernet_pm.bridge_for(fake_nic) / "power" / "control"
    ).read_text().strip() == "on"


def test_ethernet_pm_off_unpins_the_bridge_too(tmp_path, monkeypatch, fake_nic):
    """Arch varsayilanina donmek iki yazi ister, biri degil.

    NIC'i uyandirip kopruyu sabitlenmis birakmak, menude "kapali" yazarken
    0,64 W'i kosturmaya devam etmek demek -- ve o hal disaridan Arch
    varsayilanina birebir benziyor.
    """
    rules = tmp_path / "81-ethernet-pm.rules"
    rules.write_text(ethernet_pm.UDEV_CONTENT)
    _set_state(fake_nic, "auto", "on")
    events, runner, write = _off_recorder(fake_nic, applies=True)
    _arm_off(monkeypatch, rules, runner, write)

    assert ethernet_pm.disable() == 0
    bridge = ethernet_pm.bridge_for(fake_nic)
    assert (fake_nic / "power" / "control").read_text().strip() == "on"
    assert (bridge / "power" / "control").read_text().strip() == "auto"
    # Kural once gitmeli: yururlukteyken yazilan iki degeri de eslesen
    # herhangi bir olay geri alir.
    removed = events.index(("sudo", "rm", "-f", str(rules)))
    written = [i for i, event in enumerate(events) if event[0] == "write"]
    assert len(written) == 2 and removed < written[0]


def test_ethernet_pm_off_does_not_call_a_pinned_bridge_already_off(
    tmp_path, monkeypatch, fake_nic
):
    """NIC "on" ama kopru hala sabit: bu Arch varsayilani DEGIL.

    Yalniz NIC'e bakan bir denetim burada "zaten kapali" der ve cikar, gorevi
    olcum boyunca 0,64 W'i acik birakarak bitirir.
    """
    _set_state(fake_nic, "on", "on")
    events, runner, write = _off_recorder(fake_nic, applies=True)
    _arm_off(monkeypatch, tmp_path / "hic-yazilmadi.rules", runner, write)

    assert ethernet_pm.disable() == 0
    assert events, "kopru sabitken gorev hicbir sey yapmadan cikti"
    assert (
        ethernet_pm.bridge_for(fake_nic) / "power" / "control"
    ).read_text().strip() == "auto"


def _block_device(block, name: str, limit: str, hardware: bool = True):
    (block / name / "queue").mkdir(parents=True)
    (block / name / "queue" / "discard_max_bytes").write_text(f"{limit}\n")
    if hardware:
        (block / name / "device").mkdir()


@pytest.fixture
def fake_block(tmp_path, monkeypatch):
    """/sys/block as this machine reports it: an SSD, an HDD, a loop device.

    The loop device is the point. Measured here, loop0 reports
    discard_max_bytes=131072, so counting queues alone would call an
    HDD-only machine trimmable as soon as anything mounts an AppImage.
    """
    block = tmp_path / "block"
    _block_device(block, "nvme0n1", "2199023255040")
    _block_device(block, "sda", "0")
    _block_device(block, "loop0", "131072", hardware=False)

    monkeypatch.setattr(trim, "BLOCK", block)
    return block


def test_trim_enables_the_timer_and_runs_the_first_pass(
    monkeypatch, fake_block, capsys
):
    """`enable --now` arms the timer; it does not trim anything.

    Measured: a freshly enabled fstrim.timer put its first elapse 6 days
    out, so a task that only enabled it would report success over a disk
    that stays untrimmed for a week.
    """
    calls = []
    monkeypatch.setattr(trim, "enable_now", lambda unit: calls.append(unit) or 0)
    monkeypatch.setattr(trim, "run", lambda cmd, **kw: calls.append(cmd) or 0)
    monkeypatch.setattr(trim, "_state", lambda unit: "enabled")
    monkeypatch.setattr(trim, "_result", lambda unit: "success")

    assert trim.configure() == 0
    assert calls == [
        "fstrim.timer",
        ["sudo", "systemctl", "start", "fstrim.service"],
    ]
    assert "nvme0n1" in capsys.readouterr().out


def test_trim_fails_when_the_unit_did_not_end_up_enabled(
    monkeypatch, fake_block, capsys
):
    monkeypatch.setattr(trim, "enable_now", lambda unit: 0)
    monkeypatch.setattr(trim, "_state", lambda unit: "masked")
    monkeypatch.setattr(trim, "run", lambda cmd, **kw: pytest.fail("kirpma kosmamali"))

    assert trim.configure() != 0
    assert "masked" in capsys.readouterr().out


def test_trim_without_a_capable_disk_enables_nothing(tmp_path, monkeypatch):
    """An HDD plus a loop mount is not a machine that needs TRIM.

    Both halves matter: the spinning disk cannot discard, and the loop
    device says it can. Only the queue attribute would enable the timer here.
    """
    block = tmp_path / "block"
    _block_device(block, "sda", "0")
    _block_device(block, "loop0", "131072", hardware=False)
    monkeypatch.setattr(trim, "BLOCK", block)
    monkeypatch.setattr(
        trim, "enable_now", lambda unit: pytest.fail("hicbir sey etkinlestirilmemeli")
    )

    assert trim.configure() == 1


def test_trim_lists_hardware_disks_only(fake_block):
    assert trim.capable_disks() == ["nvme0n1"]


@pytest.fixture
def audio_home(tmp_path, monkeypatch):
    """Redirect every install target of audio_dsp into tmp_path."""
    home = tmp_path / "home"
    monkeypatch.setattr(audio_dsp, "PRESET_DIR", home / "presets")
    monkeypatch.setattr(audio_dsp, "BIN_DIR", home / "bin")
    monkeypatch.setattr(audio_dsp, "UNIT_DIR", home / "units")
    monkeypatch.setattr(audio_dsp, "AUTOSTART_DIR", home / "autostart")
    return home


def test_audio_dsp_installs_assets_and_user_service(audio_home, monkeypatch, runlog):
    monkeypatch.setattr(audio_dsp.hardware, "board_matches", lambda q: True)
    monkeypatch.setattr(audio_dsp.pacman, "install", lambda r, a: 0)
    monkeypatch.setattr(audio_dsp.pacman, "is_installed", lambda p: True)
    monkeypatch.setattr(audio_dsp.services, "run", runlog)

    assert audio_dsp.configure() == 0

    preset = audio_home / "presets" / "ROG-G513RM.json"
    assert json.loads(preset.read_text())["output"]["plugins_order"][0] == "bass_enhancer#0"
    assert json.loads((audio_home / "presets" / "Flat.json").read_text()) == {
        "output": {"blocklist": [], "plugins_order": []}
    }

    watcher = audio_home / "bin" / "ee-port-watch"
    assert watcher.stat().st_mode & 0o111  # çalıştırılabilir olmalı
    assert (audio_home / "units" / "ee-port-watch.service").exists()
    assert (audio_home / "autostart" / "easyeffects-service.desktop").exists()

    # kullanıcı servisi: sudo yok, önce daemon-reload; try-restart ise unit
    # dosyası değiştiyse çalışan eski süreci yenisiyle değiştirir
    assert runlog.calls == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", "ee-port-watch.service"],
        ["systemctl", "--user", "try-restart", "ee-port-watch.service"],
    ]


def test_audio_dsp_asks_before_installing_on_another_board(audio_home, monkeypatch):
    installs = []
    monkeypatch.setattr(audio_dsp.hardware, "board_matches", lambda q: False)
    monkeypatch.setattr(audio_dsp.prompt, "ask_yes", lambda q: False)
    monkeypatch.setattr(audio_dsp.pacman, "install", lambda r, a: installs.append(r) or 0)

    assert audio_dsp.configure() == 0
    assert installs == []
    assert not (audio_home / "presets").exists()


def test_audio_dsp_stops_when_easyeffects_missing(audio_home, monkeypatch):
    monkeypatch.setattr(audio_dsp.hardware, "board_matches", lambda q: True)
    monkeypatch.setattr(audio_dsp.pacman, "install", lambda r, a: 1)
    monkeypatch.setattr(audio_dsp.pacman, "is_installed", lambda p: False)

    assert audio_dsp.configure() == 1
    assert not (audio_home / "presets").exists()


@pytest.fixture
def coredump_conf(tmp_path, monkeypatch):
    conf_dir = tmp_path / "coredump.conf.d"
    monkeypatch.setattr(coredump, "CONF_DIR", conf_dir)
    monkeypatch.setattr(coredump, "CONF", conf_dir / "99-maxuse.conf")
    return conf_dir


def test_coredump_cap_writes_dropin(coredump_conf, monkeypatch, fake_write, runlog):
    monkeypatch.setattr(coredump, "sudo_write", fake_write)
    monkeypatch.setattr(coredump, "run", runlog)

    assert coredump.configure() == 0

    # sudo tee dizin yaratmaz, önce mkdir -p gerekir
    assert runlog.calls == [["sudo", "mkdir", "-p", str(coredump_conf)]]
    assert (coredump_conf / "99-maxuse.conf").read_text() == "[Coredump]\nMaxUse=1G\n"


def test_coredump_cap_does_not_write_when_mkdir_fails(coredump_conf, monkeypatch):
    written = []
    monkeypatch.setattr(coredump, "sudo_write", lambda p, c: written.append(p) or 0)
    monkeypatch.setattr(coredump, "run", lambda cmd, **kwargs: 1)

    assert coredump.configure() == 1
    assert written == []


def test_iwd_set_option_replaces_existing_key():
    text = (
        "[General]\n"
        "EnableNetworkConfiguration=true\n"
        "\n"
        "[Network]\n"
        "NameResolvingService=systemd\n"
    )
    out = iwd.set_option(text, "General", "EnableNetworkConfiguration", "false")

    assert "EnableNetworkConfiguration = false" in out
    assert "true" not in out
    # dokunulmayan her şey yerinde kalmalı
    assert "NameResolvingService=systemd" in out


def test_iwd_set_option_inserts_under_existing_section():
    text = "# elle yazilmis\n[General]\nUseDefaultInterface=true\n"
    out = iwd.set_option(text, "General", "EnableNetworkConfiguration", "false")

    lines = out.splitlines()
    assert lines[0] == "# elle yazilmis"  # yorum korunur
    assert lines[1] == "[General]"
    assert lines[2] == "EnableNetworkConfiguration = false"
    assert "UseDefaultInterface=true" in out


def test_iwd_set_option_ignores_the_key_in_another_section():
    """iwd bu seçeneği [General] altından okur.

    Bölümden bağımsız arama, [Network] içindeki aynı isimli satırı
    değiştirir ve [General]'a hiç eklemez: ayar hiçbir şey yapmaz ama
    görev başarılı raporlar.
    """
    text = (
        "[Network]\n"
        "EnableNetworkConfiguration=true\n"
        "\n"
        "[General]\n"
        "AddressRandomization=once\n"
    )
    out = iwd.set_option(text, "General", "EnableNetworkConfiguration", "false")

    lines = out.splitlines()
    assert lines[1] == "EnableNetworkConfiguration=true"  # [Network] dokunulmaz
    assert lines[3] == "[General]"
    assert lines[4] == "EnableNetworkConfiguration = false"


def test_iwd_set_option_appends_missing_section():
    out = iwd.set_option("", "General", "EnableNetworkConfiguration", "false")
    assert out == "[General]\nEnableNetworkConfiguration = false\n"


@pytest.fixture
def iwd_conf(tmp_path, monkeypatch):
    conf = tmp_path / "main.conf"
    monkeypatch.setattr(iwd, "MAIN_CONF", conf)
    return conf


def test_iwd_netconfig_backs_up_and_rewrites(iwd_conf, monkeypatch, fake_write, runlog):
    iwd_conf.write_text("[General]\nEnableNetworkConfiguration=true\n", encoding="utf-8")
    monkeypatch.setattr(iwd.services, "is_active", lambda n: n == "systemd-networkd")
    monkeypatch.setattr(iwd, "sudo_write", fake_write)
    monkeypatch.setattr(iwd, "run", runlog)

    assert iwd.configure() == 0

    assert ["sudo", "cp", str(iwd_conf), f"{iwd_conf}.bak"] in runlog.calls
    assert "EnableNetworkConfiguration = false" in iwd_conf.read_text()


def test_iwd_netconfig_is_a_noop_when_already_disabled(iwd_conf, monkeypatch):
    iwd_conf.write_text(
        "[General]\nEnableNetworkConfiguration = false\n", encoding="utf-8"
    )
    written = []
    monkeypatch.setattr(iwd.services, "is_active", lambda n: True)
    monkeypatch.setattr(iwd, "sudo_write", lambda p, c: written.append(p) or 0)

    assert iwd.configure() == 0
    assert written == []


def test_iwd_netconfig_asks_when_no_manager_runs(iwd_conf, monkeypatch):
    iwd_conf.write_text("[General]\nEnableNetworkConfiguration=true\n", encoding="utf-8")
    written = []
    monkeypatch.setattr(iwd.services, "is_active", lambda n: False)
    monkeypatch.setattr(iwd.prompt, "ask_yes", lambda q: False)
    monkeypatch.setattr(iwd, "sudo_write", lambda p, c: written.append(p) or 0)

    assert iwd.configure() == 0
    assert written == []
    assert "true" in iwd_conf.read_text()  # dosyaya dokunulmadi


def test_board_condition(tmp_path, monkeypatch):
    board = tmp_path / "board_name"
    board.write_text("G513RM\n")
    monkeypatch.setattr(hardware, "BOARD_NAME", board)

    assert hardware.condition_ok("board:g513rm") is True
    assert hardware.condition_ok("board:X13") is False


def test_virt_configure(tmp_path, monkeypatch, fake_write, runlog):
    etc = tmp_path / "etc"
    etc.mkdir()
    for name in ("libvirtd.conf", "qemu.conf", "network.conf"):
        (etc / name).write_text("# stock\n")
    mk = etc / "mkinitcpio.conf"
    mk.write_text("MODULES=()\n")
    disables = []

    monkeypatch.setattr(virt, "run", runlog)
    monkeypatch.setattr(virt, "sudo_write", fake_write)
    monkeypatch.setattr(virt.pacman, "is_installed", lambda p: True)
    monkeypatch.setattr(virt.services, "disable", lambda n: disables.append(n) or 0)
    monkeypatch.setattr(virt, "_group_exists", lambda g: g == "kvm")
    monkeypatch.setattr(virt.getpass, "getuser", lambda: "drpars")
    monkeypatch.setattr(virt, "LIBVIRTD_CONF", etc / "libvirtd.conf")
    monkeypatch.setattr(virt, "QEMU_CONF", etc / "qemu.conf")
    monkeypatch.setattr(virt, "NETWORK_CONF", etc / "network.conf")
    monkeypatch.setattr(gpuconfig, "sudo_write", fake_write)
    monkeypatch.setattr(gpuconfig, "MKINITCPIO", mk)

    assert virt.configure() == 0
    assert "unix_sock_group = 'libvirt'" in (etc / "libvirtd.conf").read_text()

    # virtio_* are guest drivers: the host must not pull them into the initramfs
    # (linux-g14 does not even build them).
    assert mk.read_text() == "MODULES=()\n"
    assert ["sudo", "mkinitcpio", "-P"] not in runlog.calls

    # Socket activation, not a boot-time service.
    sockets = ["sudo", "systemctl", "enable", "--now", *virt.LIBVIRT_SOCKETS]
    assert sockets in runlog.calls
    assert ["sudo", "systemctl", "start", "libvirtd.service"] not in runlog.calls
    assert disables == ["libvirtd.service"]
    # virsh talks to the socket, so it has to be up first.
    assert runlog.calls.index(sockets) < runlog.calls.index(
        ["sudo", "virsh", "net-autostart", "default"]
    )

    # idempotent
    runlog.calls.clear()
    assert virt.configure() == 0
    assert "unix_sock_group = 'libvirt'" in (etc / "libvirtd.conf").read_text()


def test_libvirt_sockets_enabled_after_service_disable(monkeypatch, tmp_path,
                                                       fake_write, runlog):
    """Order matters: libvirtd.service's Also= lines take the sockets with it.

    Enabling the sockets first and disabling the service afterwards would undo
    the enable and leave the machine with no way to reach libvirtd at all.
    """
    order = []
    monkeypatch.setattr(virt, "run", lambda cmd, **kw: order.append(cmd) or 0)
    monkeypatch.setattr(
        virt.services, "disable", lambda n: order.append(["disable", n]) or 0
    )

    assert virt._enable_libvirt_sockets() == 0
    assert order[0] == ["disable", "libvirtd.service"]
    assert order[1] == ["sudo", "systemctl", "enable", "--now", *virt.LIBVIRT_SOCKETS]


def test_vfioctl_clones_and_builds(monkeypatch):
    """The install goes through the same clone+makepkg call yay-bin uses.

    vfioctl is not in any repository, so there is no package name to hand to
    pacman -- and putting one in the catalogue would be a name nothing
    resolves, which drops the whole category transaction.
    """
    urls = []
    monkeypatch.setattr(virt.pacman, "is_installed", lambda p: True)
    monkeypatch.setattr(
        virt.pacman, "install_from_aur_git", lambda url: urls.append(url) or 0
    )

    assert virt.install_vfioctl() == 0
    assert urls == [virt.VFIOCTL_URL]
    # Anonymous HTTPS, not SSH: whoever runs archsetup is not the author and
    # has no key on the forge.
    assert virt.VFIOCTL_URL.startswith("https://")


def test_vfioctl_stops_without_base_devel(monkeypatch):
    """makepkg needs base-devel and a DKMS-style silent failure is worse.

    base-devel has been a meta package rather than a group since 2022, so
    pacman -Qq answers it; makepkg itself ships in `pacman` and would always
    be found, which is why the gate does not look for the binary.
    """
    called = []
    monkeypatch.setattr(virt.pacman, "is_installed", lambda p: p != "base-devel")
    monkeypatch.setattr(
        virt.pacman, "install_from_aur_git", lambda url: called.append(url) or 0
    )

    assert virt.install_vfioctl() == 1
    assert called == []


def _pin_kernel_tree(tmp_path, monkeypatch, *, headers: bool, pkgbase: str | None):
    """Pin what the DKMS branch reads off /usr/lib/modules.

    Unpinned it answers from the machine under the test -- which today has
    the headers installed, so the branch that matters would silently never
    run. Same leak the chassis check, the Samba tests and the ASUS task's
    old repo probe each shipped once (that probe went with the repository
    apparatus on 2026-09-06).

    The constant lives in core/dkms.py since the ddcci task started needing the
    same check; waydroid reads it from there, so this pins it there.
    """
    release = os.uname().release
    tree = tmp_path / "modules" / release
    tree.mkdir(parents=True)
    if headers:
        (tree / "build").mkdir()
    if pkgbase is not None:
        (tree / "pkgbase").write_text(f"{pkgbase}\n")
    monkeypatch.setattr(dkms, "KERNEL_MODULES", tmp_path / "modules")


def test_waydroid_builtin_vs_dkms(tmp_path, monkeypatch, fake_write):
    """Built-in binder must skip the DKMS module, whatever the kernel is called.

    Installing binder_linux-dkms next to a built-in binder fails with EBUSY and
    drags systemd-modules-load.service down with it.
    """
    procfs = tmp_path / "filesystems"
    procfs.write_text("nodev\tsysfs\nnodev\tbinder\n\text4\n")
    enables, installs = [], []
    monkeypatch.setattr(waydroid, "sudo_write", fake_write)
    monkeypatch.setattr(waydroid, "FILESYSTEMS", procfs)
    monkeypatch.setattr(waydroid.pacman, "is_installed", lambda p: p == "waydroid")
    monkeypatch.setattr(
        waydroid.pacman, "install",
        lambda r, a: installs.append((tuple(r), tuple(a))) or 0,
    )
    monkeypatch.setattr(waydroid.services, "enable", lambda n: enables.append(n) or 0)
    monkeypatch.setattr(waydroid, "MODULES_LOAD", tmp_path / "ml.conf")
    monkeypatch.setattr(waydroid, "MODPROBE", tmp_path / "mp.conf")
    _pin_kernel_tree(tmp_path, monkeypatch, headers=True, pkgbase="linux-hardened")

    assert waydroid.setup() == 0
    assert installs == []
    assert not (tmp_path / "mp.conf").exists()
    assert enables == ["waydroid-container"]

    procfs.write_text("nodev\tsysfs\n\text4\n")
    assert waydroid.setup() == 0
    # python-pyclip is extra/python-pyclip and has no AUR record left at
    # all; only binder_linux-dkms belongs in the AUR transaction.
    assert installs == [(("python-pyclip",), ("binder_linux-dkms",))]
    assert (
        (tmp_path / "mp.conf").read_text()
        == "options binder_linux devices=binder,hwbinder,vndbinder\n"
    )


@pytest.fixture
def dkms_env(tmp_path, monkeypatch, fake_write):
    """setup() on the branch only linux-hardened reaches, everything pinned."""
    procfs = tmp_path / "filesystems"
    procfs.write_text("nodev\tsysfs\n\text4\n")   # no binder -> DKMS path
    state = SimpleNamespace(installs=[], enables=[])
    monkeypatch.setattr(waydroid, "sudo_write", fake_write)
    monkeypatch.setattr(waydroid, "FILESYSTEMS", procfs)
    monkeypatch.setattr(waydroid.pacman, "is_installed", lambda p: p == "waydroid")
    monkeypatch.setattr(
        waydroid.pacman, "install",
        lambda r, a: state.installs.append((tuple(r), tuple(a))) or 0,
    )
    monkeypatch.setattr(
        waydroid.services, "enable", lambda n: state.enables.append(n) or 0
    )
    monkeypatch.setattr(waydroid, "MODULES_LOAD", tmp_path / "ml.conf")
    monkeypatch.setattr(waydroid, "MODPROBE", tmp_path / "mp.conf")
    return state


def test_waydroid_pulls_the_headers_the_dkms_build_needs(
        tmp_path, monkeypatch, dkms_env):
    """A DKMS package with no headers installs fine and builds nothing.

    pacman reports success, the module never appears, and the symptom shows
    up much later as a device that was never created. The name is derived
    from the kernel's own pkgbase rather than a table -- no table here ever
    knew linux-ogc-headers.
    """
    _pin_kernel_tree(tmp_path, monkeypatch, headers=False, pkgbase="linux-hardened")

    assert waydroid.setup() == 0
    assert dkms_env.installs == [
        (("python-pyclip", "linux-hardened-headers"), ("binder_linux-dkms",))
    ]


def test_waydroid_leaves_the_headers_alone_when_they_are_there(
        tmp_path, monkeypatch, dkms_env):
    """The question asked is whether modules/<release>/build exists, not
    whether some package name is installed."""
    _pin_kernel_tree(tmp_path, monkeypatch, headers=True, pkgbase="linux-hardened")

    assert waydroid.setup() == 0
    assert dkms_env.installs == [(("python-pyclip",), ("binder_linux-dkms",))]


def test_waydroid_stops_when_it_cannot_name_the_headers(
        tmp_path, monkeypatch, dkms_env, capsys):
    """Headers missing and pkgbase unreadable: stopping beats installing.

    Going ahead has a known outcome -- a success message and no module --
    which is harder to diagnose than a task that says what it needs.
    """
    _pin_kernel_tree(tmp_path, monkeypatch, headers=False, pkgbase=None)

    assert waydroid.setup() == 1
    assert dkms_env.installs == []
    assert not (tmp_path / "mp.conf").exists()
    assert dkms_env.enables == []
    assert "pkgbase" in capsys.readouterr().out


def test_binderfs_is_not_binder(tmp_path, monkeypatch):
    """binderfs is the control filesystem, not the driver a substring match
    would happily confuse it with."""
    procfs = tmp_path / "filesystems"
    monkeypatch.setattr(waydroid, "FILESYSTEMS", procfs)

    procfs.write_text("nodev\tbinderfs\n")
    assert waydroid.has_builtin_binder() is False

    procfs.write_text("nodev\tbinder\n")
    assert waydroid.has_builtin_binder() is True


def test_binder_check_survives_missing_procfs(tmp_path, monkeypatch):
    monkeypatch.setattr(waydroid, "FILESYSTEMS", tmp_path / "nope")
    assert waydroid.has_builtin_binder() is False


# --- XDG user directories ---


def test_xdg_dir_creates_the_folders_when_they_are_missing(tmp_path, monkeypatch, runlog):
    """xdg-user-dir yapilandirilmamis klasor icin $HOME cevaplar.

    Bu cevabi oldugu gibi kabul etmek duvar kagitlarini ~/Pictures/Wallpaper
    yerine ~/Wallpaper icine koyuyordu -- hata yok, yanlis yer.
    """
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(dotfiles.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(dotfiles, "run", runlog)
    monkeypatch.setattr(dotfiles.shutil, "which", lambda name: "/usr/bin/" + name)

    answers = iter([home, home / "Pictures"])  # once $HOME, guncelleme sonrasi dogru
    monkeypatch.setattr(dotfiles, "_query_xdg", lambda name: next(answers))

    assert dotfiles._xdg_dir("PICTURES", "Pictures") == home / "Pictures"
    assert ["xdg-user-dirs-update"] in runlog.calls
    assert (home / "Pictures").is_dir()


def test_xdg_dir_falls_back_to_the_english_name(tmp_path, monkeypatch, runlog):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(dotfiles.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(dotfiles, "run", runlog)
    monkeypatch.setattr(dotfiles, "_create_xdg_dirs", lambda: False)
    monkeypatch.setattr(dotfiles, "_query_xdg", lambda name: None)

    assert dotfiles._xdg_dir("PICTURES", "Pictures") == home / "Pictures"
    assert (home / "Pictures").is_dir()


# --- reflector ---


def test_reflector_backs_up_the_working_mirrorlist(tmp_path, monkeypatch, runlog):
    mirrorlist = tmp_path / "mirrorlist"
    mirrorlist.write_text("Server = https://example.invalid/$repo/os/$arch\n")
    monkeypatch.setattr(tasks, "MIRRORLIST", mirrorlist)
    monkeypatch.setattr(tasks, "run", runlog)
    monkeypatch.setattr(tasks.shutil, "which", lambda name: "/usr/bin/reflector")
    monkeypatch.setattr(tasks, "input", lambda prompt="": "Turkey", raising=False)

    assert tasks.reflector_mirrors() == 0
    # Kotu bir yansi listesi her pacman cagrisini durdurur, reflector'u
    # yeniden kuracak olani dahil; calisan kopya saklanmali.
    assert ["sudo", "cp", str(mirrorlist), f"{mirrorlist}.bak"] in runlog.calls
    save = next(c for c in runlog.calls if c[:2] == ["sudo", "reflector"])
    assert save[-2:] == ["--save", str(mirrorlist)]
    assert "--country" in save and "Turkey" in save


def test_kmscon_layout_choice_drops_a_foreign_variant(tmp_path, monkeypatch, fake_write, runlog):
    """Duzen degistirilirse varyant tasinmamali.

    Varyant yazildigi duzene aittir; "tr" icin gecerli bir varyanti "us"
    ile birlestirmek keymap derlemesini dusurur ve kmscon sessizce
    varsayilan sistem klavyesine doner.
    """
    vconsole = tmp_path / "vconsole.conf"
    vconsole.write_text("XKBLAYOUT=tr\nXKBMODEL=pc105\nXKBVARIANT=f\n")
    conf = tmp_path / "kmscon" / "kmscon.conf"
    monkeypatch.setattr(kmscon, "VCONSOLE", vconsole)
    monkeypatch.setattr(kmscon, "CONFIG", conf)
    monkeypatch.setattr(kmscon, "sudo_write", fake_write)
    monkeypatch.setattr(kmscon, "run", runlog)
    monkeypatch.setattr(kmscon, "_ask_tty", lambda: 5)
    monkeypatch.setattr(kmscon, "_ask_size", lambda: 16)
    monkeypatch.setattr(kmscon, "_font", lambda: kmscon.FONT)
    monkeypatch.setattr(kmscon, "_ask_layout", lambda default: "us")
    monkeypatch.setattr(kmscon.pacman, "install", lambda repo, aur: 0)
    monkeypatch.setattr(kmscon.services, "disable", lambda n: 0)
    monkeypatch.setattr(kmscon.services, "enable", lambda n: 0)

    assert kmscon.install() == 0
    text = conf.read_text()
    assert "xkb-layout=us" in text
    assert "xkb-variant" not in text


def test_aur_install_bootstraps_a_helper(monkeypatch, runlog):
    """AUR paketi isteyen ilk gorev, yardimci yokken cuvallamamali.

    yay'in kendisi de AUR'da oldugu icin "once Sistem Guncelleme'den
    kurun" demek sorunu bir adim oteye tasiyordu.
    """
    from archsetup.core import pacman

    helpers = iter([None, "yay"])  # once yok, yay-bin kurulduktan sonra var
    monkeypatch.setattr(pacman, "detect_aur_helper", lambda: next(helpers))
    monkeypatch.setattr(pacman, "run", runlog)
    monkeypatch.setattr(pacman, "install_from_aur_git", lambda url: runlog(["makepkg", url]))
    # ensure_aur_helper() ask_yes'i cagri aninda ice aktariyor, modulu yamalamak yeter.
    import archsetup.core.prompt as prompt_mod
    monkeypatch.setattr(prompt_mod, "ask_yes", lambda q: True)

    assert pacman.install([], ["kmscon-git"]) == 0
    assert ["makepkg", pacman.YAY_BIN] in runlog.calls
    assert ["yay", "-S", "--needed", "kmscon-git"] in runlog.calls


def test_aur_install_fails_cleanly_when_declined(monkeypatch, runlog):
    from archsetup.core import pacman
    import archsetup.core.prompt as prompt_mod

    monkeypatch.setattr(pacman, "detect_aur_helper", lambda: None)
    monkeypatch.setattr(pacman, "run", runlog)
    monkeypatch.setattr(prompt_mod, "ask_yes", lambda q: False)

    assert pacman.install([], ["kmscon-git"]) != 0
    assert runlog.calls == []


# --- coding agents ---


@pytest.fixture
def agent_env(tmp_path, monkeypatch, runlog):
    """Kurucu betigi indirilmis gibi davranan sahte curl + sh."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    monkeypatch.setattr(coding_agents, "LOCAL_BIN", bindir)
    monkeypatch.setattr(coding_agents.shutil, "which",
                        lambda name: "/usr/bin/curl" if name == "curl" else None)

    def fake_run(cmd, **kwargs):
        runlog(cmd)
        if cmd[0] == "curl":
            Path(cmd[-1]).write_text("#!/bin/sh\ntrue\n")
        else:  # kurucu betik calisti; ikiliyi birakmis olmali
            (bindir / "claude").write_text("")
            (bindir / "codewhale").write_text("")
        return 0

    monkeypatch.setattr(coding_agents, "run", fake_run)
    monkeypatch.setenv("PATH", str(bindir))
    return runlog


def test_installer_is_downloaded_then_run_not_piped(agent_env):
    """curl | bash yerine once dosyaya, sonra calistir.

    Boruya baglanan kabuk baytlari geldikce calistirir; yarida kopan bir
    baglanti yarim kurucuyu calistirir. Once dosyaya yazmak bunu "indirme
    basarisiz, hicbir sey calismadi" haline getirir.
    """
    assert coding_agents.install_claude_code() == 0

    curl, shell = agent_env.calls
    assert curl[:3] == ["curl", "-fsSL", "https://claude.ai/install.sh"]
    assert curl[3] == "-o"  # boruya degil, dosyaya
    script = curl[4]
    assert shell == ["bash", script]  # her proje kendi belgeledigi yorumlayici


def test_codewhale_uses_its_own_documented_shell(agent_env):
    assert coding_agents.install_codewhale() == 0
    curl, shell = agent_env.calls
    assert curl[2] == "https://codewhale.net/install.sh"
    assert shell[0] == "sh"


def test_empty_download_does_not_reach_the_shell(tmp_path, monkeypatch, runlog):
    """curl -f cogu hatayi yakalar ama bos govdeli 200 de bir basaridir."""
    monkeypatch.setattr(coding_agents, "LOCAL_BIN", tmp_path / "bin")
    monkeypatch.setattr(coding_agents.shutil, "which",
                        lambda name: "/usr/bin/curl" if name == "curl" else None)

    def fake_run(cmd, **kwargs):
        runlog(cmd)
        if cmd[0] == "curl":
            Path(cmd[-1]).write_text("")  # bos
        return 0

    monkeypatch.setattr(coding_agents, "run", fake_run)
    assert coding_agents.install_claude_code() != 0
    assert [c[0] for c in runlog.calls] == ["curl"]  # kabuk hic cagrilmadi


def test_an_older_copy_earlier_on_path_is_reported(tmp_path, monkeypatch, capsys, runlog):
    """npm -g ile kurulmus eski kopya PATH'te ondeyse yeni surum golgede kalir."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    npm_copy = tmp_path / "npm-global" / "bin" / "claude"
    npm_copy.parent.mkdir(parents=True)
    npm_copy.write_text("")

    monkeypatch.setattr(coding_agents, "LOCAL_BIN", bindir)
    monkeypatch.setattr(
        coding_agents.shutil, "which",
        lambda name: {"curl": "/usr/bin/curl", "claude": str(npm_copy)}.get(name),
    )
    monkeypatch.setattr(coding_agents, "ask_yes", lambda q: True)

    def fake_run(cmd, **kwargs):
        runlog(cmd)
        if cmd[0] == "curl":
            Path(cmd[-1]).write_text("#!/bin/sh\ntrue\n")
        else:
            (bindir / "claude").write_text("")
        return 0

    monkeypatch.setattr(coding_agents, "run", fake_run)
    monkeypatch.setenv("PATH", str(bindir))

    assert coding_agents.install_claude_code() == 0
    assert str(npm_copy) in capsys.readouterr().out


# Antigravity'nin kurucu betiginin son adimi, birebir (2026-11-29'da indirildi).
AGY_SCRIPT_TAIL = '''\
if [ -n "$CUSTOM_DIR" ]; then
    # Run with custom directory and absorb non-fatal soft warning exits
    "$BINARY_PATH" install --dir "$CUSTOM_DIR" || true
else
    # Run standard configuration and absorb non-fatal soft warning exits
    "$BINARY_PATH" install || true
fi
'''


def _agy_env(tmp_path, monkeypatch, runlog, body):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    monkeypatch.setattr(coding_agents, "LOCAL_BIN", bindir)
    monkeypatch.setattr(coding_agents.shutil, "which",
                        lambda name: "/usr/bin/curl" if name == "curl" else None)
    seen = {}

    def fake_run(cmd, **kwargs):
        runlog(cmd)
        if cmd[0] == "curl":
            Path(cmd[-1]).write_text(body)
        else:
            seen["script"] = Path(cmd[-1]).read_text()
            (bindir / "agy").write_text("")
        return 0

    monkeypatch.setattr(coding_agents, "run", fake_run)
    monkeypatch.setenv("PATH", str(bindir))
    return seen


def test_antigravity_script_runs_with_skip_path(tmp_path, monkeypatch, runlog):
    """`agy install` kabuk dosyalarina PATH satiri yaziyor, symlink'i izleyerek.

    ~/.zshrc dotfiles'a bagliysa yazilan dosya deponun surumlenen dosyasidir.
    Betik bayrak gecirmiyor; --skip-path calistirmadan once eklenmeli.
    """
    seen = _agy_env(tmp_path, monkeypatch, runlog, "#!/bin/bash\n" + AGY_SCRIPT_TAIL)

    assert coding_agents.install_antigravity() == 0

    assert runlog.calls[1][0] == "bash"
    assert '"$BINARY_PATH" install --skip-path || true' in seen["script"]
    assert '"$BINARY_PATH" install || true' not in seen["script"]
    # --dir kolu dokunulmadan kalir (archsetup onu kullanmiyor)
    assert '"$BINARY_PATH" install --dir "$CUSTOM_DIR" || true' in seen["script"]


@pytest.mark.parametrize("body", [
    "#!/bin/bash\n\"$BINARY_PATH\" setup\n",  # satir yeniden yazilmis
    "#!/bin/bash\n" + AGY_SCRIPT_TAIL * 2,     # iki kez -- hangisi?
])
def test_antigravity_changed_script_is_not_run(tmp_path, monkeypatch, runlog, body):
    """Yama tutmazsa betik yamasiz calismaz: dotfiles'i kirletmek yerine dur."""
    _agy_env(tmp_path, monkeypatch, runlog, body)

    assert coding_agents.install_antigravity() != 0
    assert [c[0] for c in runlog.calls] == ["curl"]


def test_antigravity_existing_binary_skips_the_script(tmp_path, monkeypatch, capsys, runlog):
    """Betik ikili varken hicbir sey yapmadan cikiyor; ikili kendini guncelliyor.

    "Guncellensin mi?" sorusu evet cevabiyla bile bir sey yapmazdi.
    """
    monkeypatch.setattr(
        coding_agents.shutil, "which",
        lambda name: {"curl": "/usr/bin/curl", "agy": "/home/u/.local/bin/agy"}.get(name),
    )
    monkeypatch.setattr(coding_agents, "ask_yes",
                        lambda q: pytest.fail("soru sorulmamali"))
    monkeypatch.setattr(coding_agents, "run", runlog)

    assert coding_agents.install_antigravity() == 0
    assert runlog.calls == []


def test_sleep_services_task_leaves_out_the_laptop_only_bits(monkeypatch, tmp_path):
    """Masaustu de bu gorevi calistirabilmeli.

    Dizustu ayarlari (S0ix, DynamicPowerManagement) ve Dynamic Boost
    (nvidia-powerd) buraya girmemeli; yoksa askiya alinan bir masaustunde
    VRAM korumasi ancak anlamsiz ayarlari kabul ederek acilabilirdi.
    """
    enabled = []
    monkeypatch.setattr(nvidia_laptop.hardware, "gpu_matches", lambda name: True)
    monkeypatch.setattr(nvidia_laptop.pacman, "is_installed", lambda name: True)
    monkeypatch.setattr(nvidia_laptop.services, "unit_exists", lambda unit: True)
    monkeypatch.setattr(
        nvidia_laptop.services, "enable", lambda unit: enabled.append(unit) or 0
    )
    monkeypatch.setattr(nvidia_laptop, "MODPROBE_CONF", tmp_path / "nvidia.conf")
    monkeypatch.setattr(nvidia_laptop, "ask_yes", lambda prompt: False)

    assert nvidia_laptop.enable_sleep_services() == 0

    assert enabled == list(nvidia_laptop.SLEEP_SERVICES)
    assert nvidia_laptop.POWERD_SERVICE not in enabled
    assert not (tmp_path / "nvidia.conf").exists()


def test_sleep_services_add_suspend_then_hibernate_when_asked(monkeypatch):
    enabled = []
    monkeypatch.setattr(nvidia_laptop.hardware, "gpu_matches", lambda name: True)
    monkeypatch.setattr(nvidia_laptop.pacman, "is_installed", lambda name: True)
    monkeypatch.setattr(nvidia_laptop.services, "unit_exists", lambda unit: True)
    monkeypatch.setattr(
        nvidia_laptop.services, "enable", lambda unit: enabled.append(unit) or 0
    )
    monkeypatch.setattr(nvidia_laptop, "ask_yes", lambda prompt: True)

    assert nvidia_laptop.enable_sleep_services() == 0
    assert nvidia_laptop.S2H_SERVICE in enabled


def test_laptop_task_warns_on_a_desktop_and_can_be_declined(monkeypatch, tmp_path, capsys):
    """Onceden gorevi masaustunde engelleyen tek sey menu basligiydi."""
    monkeypatch.setattr(nvidia_laptop.hardware, "gpu_matches", lambda q: True)
    monkeypatch.setattr(nvidia_laptop.hardware, "is_laptop", lambda: False)
    monkeypatch.setattr(nvidia_laptop.hardware, "chassis", lambda: "desktop")
    monkeypatch.setattr(nvidia_laptop.pacman, "is_installed", lambda p: True)
    monkeypatch.setattr(nvidia_laptop, "MODPROBE_CONF", tmp_path / "nvidia.conf")
    monkeypatch.setattr(nvidia_laptop, "ask_yes", lambda prompt: False)

    assert nvidia_laptop.configure() == 0
    assert not (tmp_path / "nvidia.conf").exists()
    # Dogru gorev soylenmeli, yoksa kullanici uyariyi asip bunu calistirir.
    assert "nvidia-sleep" in capsys.readouterr().out


def test_unknown_chassis_is_not_treated_as_a_desktop(monkeypatch, tmp_path, capsys):
    """Canli ISO'da hostnamectl cevap vermeyebilir; sessizce reddetme."""
    monkeypatch.setattr(nvidia_laptop.hardware, "gpu_matches", lambda q: True)
    monkeypatch.setattr(nvidia_laptop.hardware, "is_laptop", lambda: None)
    monkeypatch.setattr(nvidia_laptop.hardware, "chassis", lambda: "")
    monkeypatch.setattr(nvidia_laptop.pacman, "is_installed", lambda p: True)
    monkeypatch.setattr(nvidia_laptop, "ask_yes", lambda prompt: False)

    assert nvidia_laptop.configure() == 0
    out = capsys.readouterr().out
    assert "desktop" not in out.lower()


def test_chassis_falls_back_to_dmi_when_hostnamectl_is_absent(monkeypatch, tmp_path):
    dmi = tmp_path / "chassis_type"
    dmi.write_text("10\n")  # Notebook
    monkeypatch.setattr(hardware, "CHASSIS_TYPE", dmi)
    monkeypatch.setattr(
        hardware.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError())
    )
    hardware.chassis.cache_clear()

    assert hardware.chassis() == "laptop"
    assert hardware.is_laptop() is True
    hardware.chassis.cache_clear()


def test_password_is_asked_before_the_services_are_started(tmp_path, monkeypatch, samba_env):
    """Baslatmak 2 dakika surebiliyor; kullanici o beklemeyi sebepsiz gormemeli.

    smb.service `Wants=/After=network-online.target` tasidigi icin onu
    baslatmak systemd-networkd-wait-online'i de cekiyor. Drop-in yokken o birim
    tum arayuzlerin routable olmasini bekliyor ve bos ethernet portu varken
    120 saniyede timeout'a dusuyor. smbpasswd calisan bir smbd istemedigi icin
    once sorulabilir.
    """
    monkeypatch.setattr(network.prompt, "ask_yes", lambda q: True)

    assert network.configure() == 0
    calls = samba_env.runlog.calls
    assert calls.index(["sudo", "smbpasswd", "-a", "drpars"]) < calls.index(
        ["sudo", "systemctl", "restart", "smb.service", "nmb.service"]
    )


def test_missing_wait_online_dropin_is_offered_before_starting(tmp_path, monkeypatch, samba_env):
    """Ayni bekleme her onyuklemede yasaniyor; burada duzeltmek daha degerli."""
    monkeypatch.setattr(network.prompt, "ask_yes", lambda q: True)
    monkeypatch.setattr(network.services, "unit_exists", lambda n: True)
    applied = []
    monkeypatch.setattr(
        network, "wait_online_timeout", lambda: applied.append(True) or 0
    )

    assert network.configure() == 0
    assert applied == [True]


def test_existing_wait_online_dropin_is_not_offered_again(tmp_path, monkeypatch, samba_env):
    (tmp_path / "any.conf").write_text("[Service]\n")
    monkeypatch.setattr(network.prompt, "ask_yes", lambda q: True)
    monkeypatch.setattr(network.services, "unit_exists", lambda n: True)
    monkeypatch.setattr(
        network, "wait_online_timeout", lambda: pytest.fail("tekrar uygulanmamaliydi")
    )

    assert network.configure() == 0


@pytest.fixture
def writeback_env(tmp_path, monkeypatch):
    """A fake /proc/sys/vm and /sys/block: one USB disk plus two that must not match."""
    vm = tmp_path / "vm"
    vm.mkdir()
    (vm / "dirty_ratio").write_text("20\n")
    (vm / "dirty_background_ratio").write_text("10\n")
    (vm / "dirty_bytes").write_text("0\n")

    block = tmp_path / "block"
    for name in ("sda", "sdb", "nvme0n1"):
        (block / name / "bdi").mkdir(parents=True)
        (block / name / "bdi" / "strict_limit").write_text("0\n")
        (block / name / "bdi" / "max_bytes").write_text("5206450176\n")

    monkeypatch.setattr(writeback, "PROC_VM", vm)
    monkeypatch.setattr(writeback, "BLOCK", block)
    monkeypatch.setattr(writeback, "SYSCTL_CONF", tmp_path / "99-dirty-writeback.conf")
    monkeypatch.setattr(writeback, "UDEV_RULES", tmp_path / "82-usb-dirty-pages.rules")
    monkeypatch.setattr(writeback.hardware, "ram_bytes", lambda: 29 * 1024**3)
    # sdb is the internal SATA disk: same KERNEL glob, no ID_USB_TYPE, so the
    # rule must not reach it. nvme0n1 fails the glob and carries the root fs.
    usb = {"sda": "disk"}
    monkeypatch.setattr(
        writeback,
        "udev_property",
        lambda device, name: usb.get(device, "") if name == "ID_USB_TYPE" else "",
    )
    monkeypatch.setattr(writeback, "backing_disk", lambda mountpoint: "nvme0n1")
    return SimpleNamespace(
        vm=vm,
        block=block,
        sysctl=tmp_path / "99-dirty-writeback.conf",
        rules=tmp_path / "82-usb-dirty-pages.rules",
    )


def _writeback_runner(env, *, sysctl_takes=True, rule_takes=True):
    """Stand-in for sysctl and udev: the two things that decide whether it took."""
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if sysctl_takes and cmd[:2] == ["sudo", "sysctl"]:
            (env.vm / "dirty_ratio").write_text("3\n")
            (env.vm / "dirty_background_ratio").write_text("2\n")
        if rule_takes and cmd[:3] == ["sudo", "udevadm", "trigger"]:
            (env.block / "sda" / "bdi" / "strict_limit").write_text("1\n")
            # Not the number written: the kernel keeps it as a ratio and
            # recomputes it, measured 67108864 -> 67083717.
            (env.block / "sda" / "bdi" / "max_bytes").write_text("67083717\n")
        return 0

    run.calls = calls
    return run


def _wire_writeback(monkeypatch, runner, fake_write):
    monkeypatch.setattr(writeback, "run", runner)
    monkeypatch.setattr(sysedit, "run", runner)
    monkeypatch.setattr(sysedit, "sudo_write", fake_write)


def test_writeback_files_carry_the_measured_values():
    """Kurala giren olcut ve deger olculmus olanlardir."""
    assert "vm.dirty_ratio = 3" in writeback.SYSCTL_CONTENT
    assert "vm.dirty_background_ratio = 2" in writeback.SYSCTL_CONTENT
    # Wiki'nin freeze recetesi: olculdu, ic diski 4,5 kat yavaslatiyor.
    assert "dirty_bytes" not in writeback.SYSCTL_CONTENT

    # Yorumlar disinda kalan satir: aciklama metni "removable" kelimesini
    # gecirdigi icin olcut orada degil, kuralin kendisinde aranir.
    rule = "\n".join(
        line for line in writeback.UDEV_CONTENT.splitlines()
        if line and not line.startswith("#")
    )
    # Olculen SATA SSD removable=0 bildiriyor ve ID_BUS'i `ata` okuyor; kural
    # o cihazi ancak ID_USB_TYPE ile yakaliyor.
    assert 'ENV{ID_USB_TYPE}=="disk"' in rule
    assert "removable" not in rule
    assert "ID_BUS" not in rule
    assert 'ATTR{bdi/strict_limit}="1"' in rule
    assert f'ATTR{{bdi/max_bytes}}="{writeback.MAX_BYTES}"' in rule
    assert 'TEST=="bdi/strict_limit"' in rule
    assert f'KERNEL=="{writeback.KERNEL_GLOB}"' in rule

    # udev bu dizinde yalnizca .rules okur; baska uzanti sessizce yok sayilir.
    assert writeback.UDEV_RULES.suffix == ".rules"
    assert writeback.UDEV_RULES.parent == Path("/etc/udev/rules.d")
    assert writeback.SYSCTL_CONF.parent == Path("/etc/sysctl.d")


def test_writeback_applies_both_halves_and_reads_them_back(
    monkeypatch, writeback_env, fake_write
):
    runner = _writeback_runner(writeback_env)
    _wire_writeback(monkeypatch, runner, fake_write)

    assert writeback.configure() == 0
    assert "vm.dirty_ratio = 3" in writeback_env.sysctl.read_text()
    assert 'ENV{ID_USB_TYPE}=="disk"' in writeback_env.rules.read_text()
    assert ["sudo", "sysctl", "--system"] in runner.calls
    assert ["sudo", "udevadm", "control", "--reload-rules"] in runner.calls
    # Yalnizca USB diske dokunulur: sdb ayni KERNEL desenine uyuyor ama
    # ID_USB_TYPE tasimiyor, nvme0n1 zaten desene uymuyor.
    trigger = [c for c in runner.calls if c[:3] == ["sudo", "udevadm", "trigger"]]
    assert trigger == [
        ["sudo", "udevadm", "trigger", "--action=add", str(writeback_env.block / "sda")]
    ]


def test_writeback_fails_when_a_later_sysctl_file_wins(
    monkeypatch, writeback_env, fake_write, capsys
):
    """Yazmak yururlukte olmak degil: sysctl.d ad sirasina gore uygulanir."""
    _wire_writeback(monkeypatch, _writeback_runner(writeback_env, sysctl_takes=False), fake_write)

    assert writeback.apply_sysctl() != 0
    assert "dirty_ratio" in capsys.readouterr().out


def test_writeback_fails_when_the_rule_did_not_take(
    monkeypatch, writeback_env, fake_write, capsys
):
    _wire_writeback(monkeypatch, _writeback_runner(writeback_env, rule_takes=False), fake_write)

    assert writeback.apply_udev() != 0
    assert "strict_limit" in capsys.readouterr().out


def test_writeback_skips_the_rule_when_root_is_on_a_usb_disk(
    monkeypatch, writeback_env, fake_write
):
    """Kural kok diski de sinirlardi ve o hic olculmedi -- gerekceyle reddedilir."""
    monkeypatch.setattr(writeback, "backing_disk", lambda mountpoint: "sda")
    _wire_writeback(monkeypatch, _writeback_runner(writeback_env), fake_write)

    assert writeback.apply_udev() == 0
    assert not writeback_env.rules.exists()


def test_writeback_writes_the_rule_with_no_disk_attached(
    monkeypatch, writeback_env, fake_write
):
    """Kural gelecekteki cihaz icin: takili disk yokken de yazilir, denenemez."""
    monkeypatch.setattr(writeback, "usb_disks", lambda: [])
    runner = _writeback_runner(writeback_env)
    _wire_writeback(monkeypatch, runner, fake_write)

    assert writeback.apply_udev() == 0
    assert 'ATTR{bdi/strict_limit}="1"' in writeback_env.rules.read_text()
    assert not [c for c in runner.calls if c[:3] == ["sudo", "udevadm", "trigger"]]


def test_writeback_names_a_byte_valued_setting_before_replacing_it(
    monkeypatch, writeback_env, fake_write, capsys
):
    """vm.dirty_bytes ile oran birbirini disliyor: oran yazmak digerini sifirlar."""
    (writeback_env.vm / "dirty_bytes").write_text("268435456\n")
    _wire_writeback(monkeypatch, _writeback_runner(writeback_env), fake_write)

    assert writeback.apply_sysctl() == 0
    assert "268435456" in capsys.readouterr().out


def test_writeback_lowers_the_global_ceiling_before_the_rule_fires(
    monkeypatch, writeback_env, fake_write
):
    """max_bytes genel tavanin yuzdesi olarak saklaniyor, o yuzden sira tasiyici.

    Olculdu: ayni 67108864, cekirdek varsayilaninda (5561 MiB tavan)
    max_ratio=1, %3'te (834 MiB) 8. Kural once atesleseydi cihaz yanlis orani
    saklardi ve tavan ~8 MiB'a inerdi.
    """
    runner = _writeback_runner(writeback_env)
    _wire_writeback(monkeypatch, runner, fake_write)

    assert writeback.configure() == 0
    order = [c for c in runner.calls if c[:2] == ["sudo", "sysctl"] or c[:3] == ["sudo", "udevadm", "trigger"]]
    assert order[0][:2] == ["sudo", "sysctl"]
    assert order[-1][:3] == ["sudo", "udevadm", "trigger"]


# ---------------------------------------------------------- wifi power save
@pytest.fixture
def fake_wifi(tmp_path, monkeypatch):
    """iwlwifi arayuzu + bir yabanci: kural surucuyle esliyor, adla degil."""
    net = tmp_path / "net"
    for name, drv in (("wlan0", "iwlwifi"), ("enp4s0", "r8169")):
        driver = tmp_path / "drivers" / drv
        driver.mkdir(parents=True, exist_ok=True)
        dev = net / name / "device"
        dev.mkdir(parents=True)
        (dev / "driver").symlink_to(driver)
    monkeypatch.setattr(wifi_power_save, "NET_DEVICES", net)
    return net


def _ps_state(monkeypatch, initial, follow_set=True):
    """current() icin sahte iw; set komutu durumu tasirsa follow_set=True."""
    state = {"v": initial}

    def current(iface):
        return state["v"]

    calls = []

    def run(cmd, **kwargs):
        calls.append(tuple(cmd))
        if follow_set and cmd[:2] == ["sudo", "iw"] and "set" in cmd:
            state["v"] = cmd[-1]
        return 0

    monkeypatch.setattr(wifi_power_save, "current", current)
    monkeypatch.setattr(wifi_power_save, "run", run)
    run.calls = calls
    return state, calls


def test_wifi_power_save_finds_the_card_by_driver_not_by_name(fake_wifi):
    assert wifi_power_save.interfaces() == ["wlan0"]


def test_wifi_power_save_off_sets_the_state_and_leaves_a_rule(
    tmp_path, monkeypatch, fake_wifi, fake_write
):
    """Iki yari da gerekli: ayar simdi, kural sonraki acilis icin."""
    rules = tmp_path / "83-wifi-power-save.rules"
    state, calls = _ps_state(monkeypatch, "on")
    monkeypatch.setattr(wifi_power_save, "UDEV_RULES", rules)
    monkeypatch.setattr(wifi_power_save, "ask_yes", lambda prompt: True)
    monkeypatch.setattr(wifi_power_save.pacman, "is_installed", lambda pkg: True)
    monkeypatch.setattr(sysedit, "sudo_write", fake_write)
    monkeypatch.setattr(sysedit, "run", lambda cmd, **kw: 0)

    assert wifi_power_save.turn_off() == 0
    assert state["v"] == "off"
    assert ("sudo", "iw", "dev", "wlan0", "set", "power_save", "off") in calls
    text = rules.read_text()
    assert 'RUN+=' in text and "set power_save off" in text
    assert 'DRIVERS=="iwlwifi"' in text


def test_wifi_power_save_off_fails_when_the_state_did_not_change(
    tmp_path, monkeypatch, fake_wifi, fake_write, capsys
):
    """Kurali yazmak yururlukte olmak degil; olcut geri okunan durumdur."""
    state, _calls = _ps_state(monkeypatch, "on", follow_set=False)
    monkeypatch.setattr(
        wifi_power_save, "UDEV_RULES", tmp_path / "83-wifi-power-save.rules"
    )
    monkeypatch.setattr(wifi_power_save, "ask_yes", lambda prompt: True)
    monkeypatch.setattr(wifi_power_save.pacman, "is_installed", lambda pkg: True)
    monkeypatch.setattr(sysedit, "sudo_write", fake_write)
    monkeypatch.setattr(sysedit, "run", lambda cmd, **kw: 0)

    assert wifi_power_save.turn_off() != 0
    assert "power save" in capsys.readouterr().out


def test_wifi_power_save_off_asks_and_takes_no_for_an_answer(
    tmp_path, monkeypatch, fake_wifi
):
    """Bedeli olculu (0,50 W), o yuzden sorar; hayir hicbir sey degistirmez."""
    rules = tmp_path / "83-wifi-power-save.rules"
    state, calls = _ps_state(monkeypatch, "on")
    monkeypatch.setattr(wifi_power_save, "UDEV_RULES", rules)
    monkeypatch.setattr(wifi_power_save, "ask_yes", lambda prompt: False)

    assert wifi_power_save.turn_off() == 0
    assert state["v"] == "on"
    assert calls == []
    assert not rules.exists()


def test_wifi_power_save_on_removes_the_rule_and_restores_the_default(
    tmp_path, monkeypatch, fake_wifi
):
    rules = tmp_path / "83-wifi-power-save.rules"
    rules.write_text(wifi_power_save.UDEV_CONTENT)
    state, calls = _ps_state(monkeypatch, "off")
    monkeypatch.setattr(wifi_power_save, "UDEV_RULES", rules)

    assert wifi_power_save.turn_on() == 0
    assert state["v"] == "on"
    assert ("sudo", "rm", "-f", str(rules)) in calls
    assert ("sudo", "iw", "dev", "wlan0", "set", "power_save", "on") in calls


def test_wifi_power_save_on_is_a_no_op_at_the_kernel_default(
    tmp_path, monkeypatch, fake_wifi
):
    """Kural yok, zaten "on": hicbir komut kosmaz."""
    state, calls = _ps_state(monkeypatch, "on")
    monkeypatch.setattr(
        wifi_power_save, "UDEV_RULES", tmp_path / "hic-yazilmadi.rules"
    )

    assert wifi_power_save.turn_on() == 0
    assert calls == []


def test_wifi_power_save_without_the_card_writes_nothing(tmp_path, monkeypatch):
    rules = tmp_path / "83-wifi-power-save.rules"
    monkeypatch.setattr(wifi_power_save, "NET_DEVICES", tmp_path / "empty")
    monkeypatch.setattr(wifi_power_save, "UDEV_RULES", rules)

    assert wifi_power_save.turn_off() == 1
    assert wifi_power_save.turn_on() == 1
    assert not rules.exists()


def test_wifi_power_save_rule_uses_an_absolute_iw_path():
    """udev PATH tasimaz: goreli ad sessizce hicbir sey yapmaz."""
    assert wifi_power_save.IW.startswith("/")
    assert f'RUN+="{wifi_power_save.IW}' in wifi_power_save.UDEV_CONTENT
    assert wifi_power_save.UDEV_RULES.suffix == ".rules"
    assert wifi_power_save.UDEV_RULES.parent == Path("/etc/udev/rules.d")


# ------------------------------------------------- network menu state readers

def _set_state(nic, control, bridge_control):
    (nic / "power" / "control").write_text(f"{control}\n")
    bridge = ethernet_pm.bridge_for(nic)
    assert bridge is not None
    (bridge / "power" / "control").write_text(f"{bridge_control}\n")


@pytest.mark.parametrize(
    "control,bridge_control,rule,verdict",
    [
        ("auto", "on", True, "status_on"),
        ("on", "auto", False, "status_off"),
        # The states the tasks themselves pass through, and the reason the line
        # reports every bit: a rule left behind puts the pair back on the next
        # add|bind, and the pair with no rule does not survive one.
        ("on", "auto", True, "status_split"),
        ("auto", "on", False, "status_split"),
        # The half-applied states, which are the ones this lever can actually
        # land in: a NIC parked at auto whose bridge went back to sleep is the
        # measured dead port, and it must not read as "on".
        ("auto", "auto", True, "status_split"),
        ("on", "on", False, "status_split"),
    ],
)
def test_ethernet_status_keeps_the_rule_and_the_attributes_apart(
    fake_nic, tmp_path, monkeypatch, control, bridge_control, rule, verdict
):
    """Kural, NIC ve kopru uc ayri olgu; tek kelimeye indirilemez.

    Ayristiklari hallerde "acik" ya da "kapali" demek, bir sonraki aciliata ne
    olacagini soyleyen yariyi gizler -- ve satiri okuyan kullanici tam olarak
    onu sormaktadir. Koprunun kendi biti bunun ucuncu yarisi: NIC auto'da ama
    kopru uyuyorsa port oludur, ve o hal "acik" diye okunamaz.
    """
    from archsetup.core import i18n

    _set_state(fake_nic, control, bridge_control)
    rules = tmp_path / "81-ethernet-pm.rules"
    if rule:
        rules.write_text("# rule\n")
    monkeypatch.setattr(ethernet_pm, "UDEV_RULES", rules)

    line = ethernet_pm.status()
    assert i18n.t(f"ethernet_pm.{verdict}") in line
    assert f"{control}/{bridge_control}" in line


def test_ethernet_status_says_something_different_in_every_state(
    fake_nic, tmp_path, monkeypatch
):
    """Sekiz halin sekizi ayri okunmali, ve detay sus degil tasiyici olmali.

    Ikinci yari ilkini kanitliyor: tek basina verdict kelimesi sekiz hali
    UCE dusuruyor, cunku ayrisik hallerin hepsi ayni kelimeyi aliyor. Yani
    "Su an: acik" ile yetinen bir satir bilgi kaybeder, ve kaybettigi sey
    tam olarak bir sonraki aciliata ne olacagi.
    """
    seen = set()
    for control in ("auto", "on"):
        for bridge_control in ("auto", "on"):
            for rule in (True, False):
                _set_state(fake_nic, control, bridge_control)
                rules = tmp_path / f"rules-{control}-{bridge_control}-{rule}"
                if rule:
                    rules.write_text("# rule\n")
                monkeypatch.setattr(ethernet_pm, "UDEV_RULES", rules)
                seen.add(ethernet_pm.status())
    assert len(seen) == 8, seen

    verdicts = {line.split("—")[0].strip() for line in seen}
    assert len(verdicts) == 3, verdicts


def test_ethernet_status_without_the_card_says_so(tmp_path, monkeypatch):
    from archsetup.core import i18n

    monkeypatch.setattr(ethernet_pm, "PCI_DEVICES", tmp_path / "empty")
    assert ethernet_pm.status() == i18n.t("ethernet_pm.status_no_device")


@pytest.mark.parametrize(
    "state,rule,verdict",
    [
        ("off", True, "status_off"),
        ("on", False, "status_on"),
        ("off", False, "status_split"),
        ("on", True, "status_split"),
    ],
)
def test_wifi_status_reads_the_mirror_image_correctly(
    fake_wifi, tmp_path, monkeypatch, state, rule, verdict
):
    """Yon ethernet'in tersi: power save cekirdek varsayilaniyla ACIK.

    Yani "kural yok ve her sey on" dokunulmamis makinedir, ariza degil --
    ve bu iki tabloyu ayni koda yazan biri tam burada yanilir.
    """
    from archsetup.core import i18n

    monkeypatch.setattr(wifi_power_save, "current", lambda iface: state)
    rules = tmp_path / "83-wifi-power-save.rules"
    if rule:
        rules.write_text("# rule\n")
    monkeypatch.setattr(wifi_power_save, "UDEV_RULES", rules)

    line = wifi_power_save.status()
    assert i18n.t(f"wifi_power_save.{verdict}") in line
    assert f"wlan0={state}" in line


def test_wifi_status_does_not_run_iw_when_there_is_no_interface(
    tmp_path, monkeypatch
):
    """Arayuz yoksa alt surec de yok: menu cizerken bedava olmali."""
    from archsetup.core import i18n

    def explode(*args, **kwargs):
        raise AssertionError("iw calistirildi")

    monkeypatch.setattr(wifi_power_save, "NET_DEVICES", tmp_path / "empty")
    monkeypatch.setattr(wifi_power_save.subprocess, "run", explode)
    assert wifi_power_save.status() == i18n.t("wifi_power_save.status_no_device")


# ------------------------------------------- whole-disk surfaces, installed


def _wipe_disk(path="/dev/sdb", *, tran="usb", size_bytes=1024, discard=0):
    return blockdev.Disk(
        path=path, size="1T", tran=tran, model="SSD",
        discard=discard, size_bytes=size_bytes,
    )


@pytest.fixture
def wipe_env(monkeypatch, runlog, tmp_path):
    """The installed-system caller: no archiso, no root, one disk to offer.

    `in_use_disks` is stubbed empty on purpose -- it shells out to lsblk,
    and left real every test here would ask the machine running the suite
    about its own disks. The tests that are *about* that gate put it back.
    """
    monkeypatch.setattr(diskwipe, "run", runlog)
    monkeypatch.setattr(diskwipe, "ask_yes", lambda q: True)
    monkeypatch.setattr(blockdev, "list_disks", lambda: [_wipe_disk()])
    monkeypatch.setattr(blockdev, "live_medium", lambda: "")
    monkeypatch.setattr(blockdev, "in_use_disks", dict)
    monkeypatch.setattr(blockdev, "BLOCK", tmp_path / "block")
    return runlog


def _answers(monkeypatch, values):
    it = iter(values)
    monkeypatch.setattr(diskwipe, "input", lambda prompt="": next(it), raising=False)


def test_prepare_runs_every_destructive_command_through_sudo(wipe_env, monkeypatch):
    """The installed system refuses to run archsetup as root, so the tool
    has to raise its own privilege for the two commands that need it."""
    _answers(monkeypatch, ["1"])
    assert tasks.disk_prepare() == 0
    assert ["sudo", "wipefs", "-a", "/dev/sdb"] in wipe_env.calls


def test_prepare_on_the_live_iso_does_not_prefix_sudo(wipe_env, monkeypatch):
    """Same body, other caller: installer mode is already root, and a sudo
    that is not installed on the ISO would turn a working step into a
    command-not-found."""
    from archsetup.installer import erase

    monkeypatch.setattr(erase, "guard", lambda: True)
    _answers(monkeypatch, ["1"])
    assert erase.prepare_disk() == 0
    assert ["wipefs", "-a", "/dev/sdb"] in wipe_env.calls


def test_erase_overwrite_goes_through_sudo(wipe_env, monkeypatch):
    _answers(monkeypatch, ["1", "/dev/sdb"])
    assert tasks.disk_erase() == 0
    assert any(c[:2] == ["sudo", "dd"] for c in wipe_env.calls)


def test_erase_asks_the_nvme_controller_with_the_same_privilege(
    wipe_env, monkeypatch
):
    """A probe that cannot reach the device answers "no crypto" otherwise.

    Measured 2026-09-01 (nvme-cli 2.16): `nvme id-ctrl` unprivileged exits
    1, so a two-valued reader files "permission denied" as a fact about
    the drive.
    """
    seen = {}
    monkeypatch.setattr(blockdev, "list_disks", lambda: [_wipe_disk("/dev/nvme0n1", tran="nvme")])
    monkeypatch.setattr(nvme, "ensure_tool", lambda sudo=False: True)
    monkeypatch.setattr(
        nvme, "crypto_supported",
        lambda dev, sudo=False: seen.setdefault("sudo", sudo) and False,
    )
    monkeypatch.setattr(nvme, "run", wipe_env)
    _answers(monkeypatch, ["1", "1", "/dev/nvme0n1"])

    assert tasks.disk_erase() == 0
    assert seen["sudo"] is True
    assert any(c[:2] == ["sudo", "nvme"] for c in wipe_env.calls)


def test_erase_makes_the_kernel_drop_the_partition_table(wipe_env, monkeypatch):
    """`nvme format` talks to the controller; the block layer hears nothing.

    Measured 2026-09-01 on a real Crucial P3 Plus through this very row:
    the disk came back provably blank (no signature, first 100 MiB hashing
    to the sha256 of 100 MiB of zeros) while /sys/block still listed four
    partitions and lsblk still answered "BitLocker" for one of them.
    """
    _answers(monkeypatch, ["1", "/dev/sdb"])
    assert tasks.disk_erase() == 0
    assert ["sudo", "blockdev", "--rereadpt", "/dev/sdb"] in wipe_env.calls
    # After the erase, never before it: re-reading a table that is still
    # there would only put the partitions back.
    order = [i for i, c in enumerate(wipe_env.calls) if c[:2] == ["sudo", "dd"]]
    reread = wipe_env.calls.index(["sudo", "blockdev", "--rereadpt", "/dev/sdb"])
    assert order and reread > order[0]


def test_a_failed_reread_does_not_turn_a_finished_erase_into_a_failure(
    wipe_env, monkeypatch, capsys
):
    """The data is already gone; a warm cache must not be reported as loss."""
    def failing(cmd, **kwargs):
        wipe_env.calls.append(cmd)
        return 0 if cmd[:2] != ["sudo", "blockdev"] else 1

    monkeypatch.setattr(diskwipe, "run", failing)
    _answers(monkeypatch, ["1", "/dev/sdb"])

    assert tasks.disk_erase() == 0
    out = capsys.readouterr().out
    assert i18n.t("erase.reread_failed", dev="/dev/sdb") in out


def test_prepare_does_not_reread_because_wipefs_already_did(wipe_env, monkeypatch):
    """Measured the same session, same drive: wipefs prints "calling ioctl
    to re-read partition table: Success" itself. A second call here would
    be noise pretending to be care."""
    _answers(monkeypatch, ["1"])
    assert tasks.disk_prepare() == 0
    assert not any(c[:2] == ["sudo", "blockdev"] for c in wipe_env.calls)


def test_the_disk_the_system_runs_on_is_refused(wipe_env, monkeypatch, capsys):
    """The gate the installed-system mode needed and the ISO never did.

    `live_medium()` answers "" here -- unanswered, not safe -- so without
    a third reason `refuse()` would hand back the running root disk.
    """
    monkeypatch.setattr(blockdev, "in_use_disks", lambda: {"/dev/sdb": "/"})
    _answers(monkeypatch, ["1"])

    assert tasks.disk_prepare() == 1
    assert wipe_env.calls == []
    assert "/dev/sdb" in capsys.readouterr().out


def test_the_running_disk_is_found_through_a_device_mapper_name(monkeypatch):
    """What busy() cannot do: /dev/mapper/root shares no prefix with /dev/sda.

    Until this signal existed, the only thing standing between a LUKS or
    LVM root and its own disk in the erase list was the ESP happening to
    be mounted from a bare partition of it.
    """
    mounts = ["/dev/mapper/root / ext4 rw 0 0"]
    monkeypatch.setattr(
        blockdev, "_in_use_entries", lambda: [("/dev/mapper/root", "/")]
    )
    monkeypatch.setattr(
        blockdev, "depends_on",
        lambda source: ["/dev/sda"] if source == "/dev/mapper/root" else [],
    )
    assert blockdev.in_use_disks() == {"/dev/sda": "/"}
    # busy() is the older signal and answers the older question; it is kept
    # because it needs no subprocess, not because it covers this.
    assert mounts and blockdev.busy("/dev/sda") is None


def test_depends_on_reads_only_the_disk_rows(monkeypatch):
    """lsblk -s walks upward and prints every layer; only `disk` is a target.

    Shape measured 2026-09-01 on this machine: /dev/nvme0n1p2 answers
    `nvme0n1p2 part` then `nvme0n1 disk`.
    """
    payload = "cryptroot crypt\nsda2 part\nsda disk\n"
    monkeypatch.setattr(
        blockdev.subprocess, "run",
        lambda *a, **k: type("P", (), {"returncode": 0, "stdout": payload})(),
    )
    assert blockdev.depends_on("/dev/mapper/cryptroot") == ["/dev/sda"]
    # A source that is not a device path is not worth a subprocess.
    monkeypatch.setattr(
        blockdev.subprocess, "run",
        lambda *a, **k: pytest.fail("lsblk calistirildi"),
    )
    assert blockdev.depends_on("tmpfs") == []


def test_an_unanswerable_crypto_probe_is_not_reported_as_a_no(monkeypatch, capsys):
    monkeypatch.setattr(
        nvme.subprocess, "run",
        lambda *a, **k: type("P", (), {"returncode": 1, "stdout": ""})(),
    )
    assert nvme.crypto_supported("/dev/nvme0n1") is None

    modes = nvme.modes("/dev/nvme0n1")
    out = capsys.readouterr().out
    assert i18n.t("nvme.crypto_unknown", dev="/dev/nvme0n1") in out
    assert i18n.t("nvme.no_crypto") not in out
    assert [ses for ses, _ in modes] == [nvme.SES_USER, nvme.SES_NONE]


def test_the_installed_system_does_not_partially_upgrade_for_nvme_cli(
    monkeypatch, runlog
):
    """`pacman -Sy` without -u is the one call Arch tells you never to make,
    and it would be made here to fetch a tool for a task the user can still
    cancel at the confirmation prompt."""
    monkeypatch.setattr(nvme, "run", runlog)
    monkeypatch.setattr(nvme.Path, "exists", lambda self: False)

    assert nvme.ensure_tool(sudo=True) is True
    assert runlog.calls == [["sudo", "pacman", "-S", "--needed", "nvme-cli"]]

    runlog.calls.clear()
    assert nvme.ensure_tool() is True
    assert runlog.calls == [["pacman", "-Sy", "--needed", "--noconfirm", "nvme-cli"]]


def test_the_installer_shell_still_gates_and_forgets(monkeypatch, wipe_env):
    """The two things that stayed behind in installer/erase.py."""
    from archsetup.installer import erase
    from archsetup.installer.state import state

    monkeypatch.setattr(erase, "guard", lambda: False)
    assert erase.prepare_disk() == 1
    assert wipe_env.calls == []

    monkeypatch.setattr(erase, "guard", lambda: True)
    state.rootdev = "/dev/sdb2"
    _answers(monkeypatch, ["1"])
    assert erase.prepare_disk() == 0
    assert state.rootdev is None


def test_the_installed_system_tasks_do_not_touch_installer_state(
    wipe_env, monkeypatch
):
    """A selection made in an installer session is not this mode's business,
    and reaching for it would put core/ back on top of installer/."""
    from archsetup.installer.state import state

    state.rootdev = "/dev/sdb2"
    _answers(monkeypatch, ["1"])
    assert tasks.disk_prepare() == 0
    assert state.rootdev == "/dev/sdb2"
    state.rootdev = None

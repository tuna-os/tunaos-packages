"""io.elementary.greeter shows one card per account (tunaos-packages#1598).

Upstream's MainWindow.load_users adds a card for every user and never checks
for a duplicate. It runs at startup and again on every Act.UserManager
user_added signal, so a user_added that arrives after startup doubled every
card (tuna-os/tunaos#5977: two Tester cards for the single uid 1000 account).

The recipe carries a guard in add_card for both outputs: the openSUSE RPM
applies the source patch in %build, and the deb applies it from debian/rules,
because a native debian/ tree has no quilt and a recipe patch may only touch
debian/.

The greeter needs accountsservice, granite and lightdm to build, so this test
works on the patch and on the recipe. The package-factory cells build the
patched source.
"""

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

PACKAGE = ROOT / "packages" / "io.elementary.greeter"
SOURCE_PATCH = PACKAGE / "patches" / "0001-skip-users-that-already-have-a-card.patch"
DEBIAN_PATCH = PACKAGE / "patches" / "0002-apply-the-user-card-guard-in-debian-rules.patch"

pytestmark = pytest.mark.skipif(shutil.which("patch") is None, reason="patch is not installed")

# src/MainWindow.vala of elementary/greeter 824e755, from the end of
# load_users to the start of add_card. The patch hunk says line 361, so the
# fixture also checks that it applies with an offset.
MAIN_WINDOW_VALA = """\
                    error_dialog.present ();
                    error_dialog.response.connect (error_dialog.destroy);
                }

                return Source.REMOVE;
            });
        }
    }

    private void add_card (Act.User user) {
        var user_card = new Greeter.UserCard (user);

        var click_gesture = new Gtk.GestureClick ();
        click_gesture.pressed.connect ((gesture, n_press, x, y) => carousel.scroll_to (gesture.widget, true));
        user_card.add_controller (click_gesture);

        carousel.append (user_card);

        card_size_group.add_widget (user_card);
        user_cards.push_tail (user_card);
    }
"""

# debian/rules and the Build-Depends of debian/control at a920937 (the pinned
# packaging), as far as the debian patch touches them.
DEBIAN_RULES = (
    "#!/usr/bin/make -f\n"
    "\n"
    "# Enable additional explot mitigation\n"
    "# (PIE and *full* RELRO at the time of this writing)\n"
    "export DEB_BUILD_MAINT_OPTIONS=hardening=+all\n"
    "\n"
    "%:\n"
    "\tdh $@ --buildsystem=meson\n"
    "\n"
    "override_dh_auto_configure:\n"
    "\tdh_auto_configure -- \\\n"
    "\t\t--libexecdir=/usr/libexec \\\n"
)
DEBIAN_CONTROL = (
    "Source: io.elementary.greeter\n"
    "Build-Depends: debhelper (>= 10.5.1),\n"
    "               libwayland-client0,\n"
    "               lightdm-vala,\n"
    "               meson,\n"
    "               valac (>= 0.26)\n"
    "Standards-Version: 4.1.1\n"
)


def _recipe():
    return yaml.safe_load((PACKAGE / "package.yaml").read_text(encoding="utf-8"))


def _apply(patch, root, *extra):
    return subprocess.run(
        ["patch", "-p1", "--batch", "--no-backup-if-mismatch", *extra, "-d", str(root)],
        input=patch,
        capture_output=True,
        text=True,
        check=False,
    )


def _source_tree(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "MainWindow.vala").write_text(MAIN_WINDOW_VALA, encoding="utf-8")
    return tmp_path


def _diff_body(patch_text):
    """The diff of a patch file, without the description above it."""
    return patch_text[patch_text.index("--- a/") :]


def _method(text, signature):
    """One Vala method: from its signature to its closing brace at class depth."""
    start = text.index(signature)
    end = text.index("\n    }\n", start)
    return text[start:end]


def test_the_patch_adds_one_card_per_user_to_add_card(tmp_path):
    root = _source_tree(tmp_path)
    result = _apply(SOURCE_PATCH.read_text(encoding="utf-8"), root)
    assert result.returncode == 0, result.stdout + result.stderr

    patched = (root / "src" / "MainWindow.vala").read_text(encoding="utf-8")
    has_card = _method(patched, "private bool has_card (Act.User user) {")
    # It looks at every card that exists, by the name the greeter authenticates.
    assert "i < user_cards.get_length ()" in has_card
    assert "user_cards.peek_nth (i).user.user_name == user.user_name" in has_card

    add_card = _method(patched, "private void add_card (Act.User user) {")
    guard = add_card.index("if (has_card (user)) {")
    assert guard < add_card.index("new Greeter.UserCard (user)")
    assert "return;" in add_card[guard : add_card.index("new Greeter.UserCard (user)")]
    # The card is still added once, after the guard.
    assert add_card.count("user_cards.push_tail (user_card);") == 1


def test_the_patch_does_not_apply_twice(tmp_path):
    root = _source_tree(tmp_path)
    assert _apply(SOURCE_PATCH.read_text(encoding="utf-8"), root).returncode == 0
    again = _apply(SOURCE_PATCH.read_text(encoding="utf-8"), root, "--forward")
    assert again.returncode != 0


def test_the_deb_patch_carries_the_source_patch_and_runs_it_once(tmp_path):
    root = tmp_path / "tree"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "rules").write_text(DEBIAN_RULES, encoding="utf-8")
    (root / "debian" / "control").write_text(DEBIAN_CONTROL, encoding="utf-8")
    _source_tree(root)

    result = _apply(DEBIAN_PATCH.read_text(encoding="utf-8"), root, "--forward")
    assert result.returncode == 0, result.stdout + result.stderr

    # The file the rules apply is the source patch of the recipe, byte for byte.
    carried = root / "debian" / "tuna-patches" / SOURCE_PATCH.name
    assert carried.read_text(encoding="utf-8") == SOURCE_PATCH.read_text(encoding="utf-8")
    assert "               patch,\n" in (root / "debian" / "control").read_text(encoding="utf-8")

    # Run the rules' own step, twice: a second build of the same tree must not
    # apply the patch again nor fail.
    rules = (root / "debian" / "rules").read_text(encoding="utf-8")
    step = rules.split("override_dh_auto_configure:\n", 1)[1].split("\tdh_auto_configure", 1)[0]
    script = "\n".join(line.removeprefix("\t") for line in step.splitlines())
    script = script.replace("\\\n", "")
    for _ in range(2):
        ran = subprocess.run(
            ["sh", "-ec", script], cwd=root, capture_output=True, text=True, check=False
        )
        assert ran.returncode == 0, ran.stdout + ran.stderr
    patched = (root / "src" / "MainWindow.vala").read_text(encoding="utf-8")
    assert patched.count("private bool has_card (Act.User user) {") == 1
    assert patched.count("if (has_card (user)) {") == 1


def test_the_deb_patch_touches_only_debian_and_is_pinned():
    recipe = _recipe()
    patches = recipe["outputs"]["deb"]["upstream_packaging"]["patches"]
    # First: its hunks are against upstream's own debian/ tree.
    assert patches[0] == {
        "path": DEBIAN_PATCH.relative_to(ROOT).as_posix(),
        "sha256": hashlib.sha256(DEBIAN_PATCH.read_bytes()).hexdigest(),
    }
    touched = {
        line.split(None, 1)[1].split("\t", 1)[0].strip()
        for line in DEBIAN_PATCH.read_text(encoding="utf-8").splitlines()
        if line.startswith(("--- ", "+++ "))
    }
    assert touched
    assert all(
        name == "/dev/null" or name.split("/", 1)[-1].startswith("debian/") for name in touched
    )


def test_the_rpm_applies_the_same_patch_before_it_builds(tmp_path):
    recipe = _recipe()
    (command,) = recipe["build"]["prepare"]
    assert command.startswith("patch -p1 <<'TUNA_PATCH'\n")
    assert command.rstrip().endswith("\nTUNA_PATCH")
    hunk = command.split("\n", 1)[1].rsplit("\nTUNA_PATCH", 1)[0]

    def normalised(text):
        # A context line of one space may be an empty line in the recipe.
        return [line.rstrip() for line in text.rstrip("\n").splitlines()]

    assert normalised(hunk) == normalised(_diff_body(SOURCE_PATCH.read_text(encoding="utf-8")))

    # The recipe's own text applies to the source, as the spec's %build runs it.
    root = _source_tree(tmp_path)
    ran = subprocess.run(
        ["sh", "-ec", command], cwd=root, capture_output=True, text=True, check=False
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "if (has_card (user)) {" in (root / "src" / "MainWindow.vala").read_text(
        encoding="utf-8"
    )
    assert "patch" in recipe["dependencies"]["build"]["targets"]["opensuse-tumbleweed"]


def test_the_rendered_spec_patches_before_meson(tmp_path):
    import tideforge

    recipe = tideforge.load_yaml(PACKAGE / "package.yaml")
    files = tideforge.render_for_target(recipe, "opensuse-tumbleweed")
    (spec,) = [text for name, text in files.items() if name.endswith(".spec")]
    build = spec.split("\n%build\n", 1)[1].split("\n%install", 1)[0]
    assert build.index("patch -p1 <<'TUNA_PATCH'") < build.index("%meson")
    assert "if (has_card (user)) {" in build


def test_a_changed_package_has_a_new_release():
    """The fix changes the bytes, so it cannot ship as the published tuna1."""
    recipe = _recipe()
    assert recipe["release"] != "tuna1"
    assert recipe["verify"]["smoke"].count(f"{recipe['version']}+{recipe['release']}") == 1

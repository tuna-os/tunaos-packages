"""Tuna's im.reply-with-text patch for xdg-desktop-portal-gnome 51 (#1511).

xdg-desktop-portal drops a button's purpose unless the backend reports version
2, and then sends icons and sounds as file descriptors. org.gtk.Notifications
cannot take descriptors, so the patch turns icons back into bytes and drops the
rest. The logic is in a file that the patch adds, so these tests compile that
file out of the patch and run it.
"""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess

import pytest

PACKAGE = pathlib.Path(__file__).resolve().parents[1] / "src/gnome-51/xdg-desktop-portal-gnome"
PATCH = PACKAGE / "tuna-notification-reply-with-text.patch"

HARNESS = r"""
#define _GNU_SOURCE
#undef G_DISABLE_ASSERT
#include <sys/mman.h>
#include <unistd.h>
#include "tunanotification.h"

static GVariant *
inline_fds (const char *text, GUnixFDList *fds)
{
  g_autoptr(GError) error = NULL;
  g_autoptr(GVariant) in = g_variant_parse (G_VARIANT_TYPE_VARDICT, text, NULL, NULL, &error);
  g_assert_no_error (error);
  return g_variant_ref_sink (tuna_notification_inline_fds (in, fds));
}

static void
check (const char *text, GUnixFDList *fds, const char *expected_text)
{
  g_autoptr(GVariant) out = inline_fds (text, fds);
  g_autoptr(GVariant) expected =
    g_variant_parse (G_VARIANT_TYPE_VARDICT, expected_text, NULL, NULL, NULL);
  g_autofree char *printed = g_variant_print (out, TRUE);
  g_autofree char *expected_printed = g_variant_print (expected, TRUE);
  g_assert_cmpstr (printed, ==, expected_printed);
}

static void
test_session (void)
{
  g_assert_true (tuna_notification_is_tuna_session ("Tuna:GNOME"));
  g_assert_true (tuna_notification_is_tuna_session ("GNOME:Tuna"));
  g_assert_false (tuna_notification_is_tuna_session (NULL));
  g_assert_false (tuna_notification_is_tuna_session (""));
  g_assert_false (tuna_notification_is_tuna_session ("GNOME"));
  g_assert_false (tuna_notification_is_tuna_session ("Tunable:GNOME"));
}

static void
test_options (void)
{
  g_autoptr(GVariant) options =
    g_variant_ref_sink (tuna_notification_get_supported_options ());
  g_autofree char *printed = g_variant_print (options, FALSE);
  g_assert_cmpstr (printed, ==,
                   "{'category': <['im.received']>, 'button-purpose': <['im.reply-with-text']>}");
}

static void
test_icon_and_sound (void)
{
  g_autoptr(GUnixFDList) fds = g_unix_fd_list_new ();
  int fd = memfd_create ("icon", MFD_ALLOW_SEALING);

  /* The offset stays at the end: the icon must still be read from the start */
  g_assert_cmpint (write (fd, "PNG", 3), ==, 3);
  g_assert_cmpint (g_unix_fd_list_append (fds, fd, NULL), ==, 0);
  g_assert_cmpint (g_unix_fd_list_append (fds, fd, NULL), ==, 1);
  close (fd);

  check ("{'title': <'t'>, 'sound': <('file-descriptor', <handle 0>)>,"
         " 'icon': <('file-descriptor', <handle 1>)>}", fds,
         "{'title': <'t'>, 'icon': <('bytes', <[byte 0x50, 0x4e, 0x47]>)>}");
}

static void
test_unchanged (void)
{
  const char *notifications[] = {
    "{'icon': <('themed', <['mail-unread']>)>, 'sound': <'silent'>}",
    "{'icon': <('bytes', <[byte 0x01, 0x02]>)>, 'category': <'im.received'>}",
    "{'markup-body': <'<b>b</b>'>, 'display-hint': <['transient']>,"
    " 'default-action-target': <('a', <1>)>,"
    " 'buttons': <[{'label': <'Reply'>, 'action': <'app.reply'>, 'target': <'id'>,"
    "               'purpose': <'im.reply-with-text'>}]>}",
  };
  for (gsize i = 0; i < G_N_ELEMENTS (notifications); i++)
    check (notifications[i], NULL, notifications[i]);
}

static void
test_dangling (void)
{
  g_autoptr(GUnixFDList) empty = g_unix_fd_list_new ();
  const char *icon = "{'title': <'t'>, 'icon': <('file-descriptor', <handle 0>)>}";
  int pipe_fds[2];

  g_test_expect_message (NULL, G_LOG_LEVEL_WARNING, "*invalid file descriptor handle*");
  check (icon, NULL, "{'title': <'t'>}");
  g_test_expect_message (NULL, G_LOG_LEVEL_WARNING, "*invalid file descriptor handle*");
  check (icon, empty, "{'title': <'t'>}");
  g_test_assert_expected_messages ();

  /* Not a regular file: dropped, and reading it must not block */
  g_assert_cmpint (pipe (pipe_fds), ==, 0);
  g_unix_fd_list_append (empty, pipe_fds[0], NULL);
  g_test_expect_message (NULL, G_LOG_LEVEL_WARNING, "*Failed to read the notification icon*");
  check (icon, empty, "{'title': <'t'>}");
  g_test_assert_expected_messages ();

  /* An application chooses the targets, so a handle can hide in one */
  check ("{'title': <'t'>, 'default-action-target': <(1, <[<handle 0>]>)>,"
         " 'buttons': <[{'action': <'a'>, 'target': <handle 0>}]>}", empty,
         "{'title': <'t'>}");
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/session", test_session);
  g_test_add_func ("/options", test_options);
  g_test_add_func ("/icon-and-sound", test_icon_and_sound);
  g_test_add_func ("/unchanged", test_unchanged);
  g_test_add_func ("/dangling", test_dangling);
  return g_test_run ();
}
"""


def _added_file(name: str) -> str:
    """The content of a file that the patch creates."""
    section = PATCH.read_text(encoding="utf-8").split(f"+++ b/{name}\n", 1)[1]
    section = section.split("\n--- ", 1)[0]
    return "".join(f"{line[1:]}\n" for line in section.splitlines() if line.startswith("+"))


def test_the_spec_applies_the_patch():
    spec = (PACKAGE / "xdg-desktop-portal-gnome.spec").read_text(encoding="utf-8")
    assert re.search(rf"^Patch\d*:\s*{re.escape(PATCH.name)}$", spec, re.MULTILINE)
    assert re.search(r"^%autosetup -p1\b", spec, re.MULTILINE)
    assert PATCH.is_file()


def test_the_release_is_bumped_past_the_unpatched_build():
    # The build chain skips an NVR the repository already serves, and an
    # installed 51.0-1 does not upgrade to a rebuild with the same release.
    spec = (PACKAGE / "xdg-desktop-portal-gnome.spec").read_text(encoding="utf-8")
    release = re.search(r"^Release:\s*(\S+)$", spec, re.MULTILINE).group(1)
    number = re.fullmatch(r"(\d+)%\{\?dist\}", release)
    assert number and int(number.group(1)) >= 2, release


def _gio_flags() -> list[str] | None:
    if not shutil.which("gcc") or not shutil.which("pkg-config"):
        return None
    result = subprocess.run(
        ["pkg-config", "--cflags", "--libs", "gio-unix-2.0"], capture_output=True, text=True
    )
    return result.stdout.split() if result.returncode == 0 else None


def test_the_patched_code_never_forwards_a_handle(tmp_path):
    flags = _gio_flags()
    if flags is None:
        pytest.skip("needs gcc, pkg-config and the GLib development files")
    for name in ("tunanotification.c", "tunanotification.h"):
        (tmp_path / name).write_text(_added_file(f"src/{name}"), encoding="utf-8")
    (tmp_path / "config.h").write_text("", encoding="utf-8")
    (tmp_path / "harness.c").write_text(HARNESS, encoding="utf-8")
    binary = tmp_path / "harness"
    subprocess.run(
        ["gcc", "-Wall", "-Werror", f"-I{tmp_path}", "-o", str(binary)]
        + [str(tmp_path / "harness.c"), str(tmp_path / "tunanotification.c"), *flags],
        check=True,
    )
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr

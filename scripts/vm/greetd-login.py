#!/usr/bin/env python3
"""A greeter with no UI: log one user in through greetd's IPC, once.

greetd starts it as its default session. It speaks the protocol a graphical
greeter speaks (greetd-ipc(7)), so the login passes PAM with a password; an
`initial_session` autologin would not. greetd starts the greeter again when the
session ends. It must not log in again then, or a crash-looping compositor
would look like a running one, so the second start only waits.

Usage: greetd-login CREDENTIALS
CREDENTIALS has three lines: the user, the password and the name of the
/usr/share/wayland-sessions entry to start.
"""
import configparser
import json
import os
import shlex
import signal
import socket
import struct
import sys
from pathlib import Path

# /tmp is empty after a boot, so each boot gets one login.
MARKER = Path(os.environ.get("GREETD_LOGIN_MARKER", "/tmp/greetd-login.attempted"))
SESSIONS = Path(os.environ.get("GREETD_LOGIN_SESSIONS", "/usr/share/wayland-sessions"))


def receive_exactly(connection: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = connection.recv(size - len(data))
        if not chunk:
            raise SystemExit("greetd-login: greetd closed the connection")
        data += chunk
    return data


def request(connection: socket.socket, message: dict) -> dict:
    payload = json.dumps(message).encode()
    connection.sendall(struct.pack("=I", len(payload)) + payload)
    (size,) = struct.unpack("=I", receive_exactly(connection, 4))
    return json.loads(receive_exactly(connection, size))


def login(connection: socket.socket, user: str, password: str) -> None:
    reply = request(connection, {"type": "create_session", "username": user})
    while reply["type"] == "auth_message":
        # Only a prompt takes an answer; info and error messages take none.
        kind = reply["auth_message_type"]
        secret = kind == "secret"
        print(f"greetd-login: PAM {kind}: {reply['auth_message']}", flush=True)
        reply = request(
            connection,
            {"type": "post_auth_message_response", "response": password if secret else None},
        )
    if reply["type"] != "success":
        raise SystemExit(f"greetd-login: login refused: {reply}")


def main() -> None:
    user, password, session = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    try:
        MARKER.touch(exist_ok=False)
    except FileExistsError:
        print("greetd-login: the session ended; not logging in again", flush=True)
        signal.pause()
    entry = configparser.ConfigParser(interpolation=None, strict=False)
    entry.optionxform = str
    entry.read_string((SESSIONS / f"{session}.desktop").read_text(encoding="utf-8"))
    desktop = entry["Desktop Entry"]
    environment = [
        "XDG_SESSION_TYPE=wayland",
        f"XDG_SESSION_DESKTOP={session}",
        "XDG_CURRENT_DESKTOP=" + desktop.get("DesktopNames", session).strip(";").replace(";", ":"),
    ]
    with socket.socket(socket.AF_UNIX) as connection:
        connection.connect(os.environ["GREETD_SOCK"])
        login(connection, user, password)
        print(f"greetd-login: {user} authenticated; starting {desktop['Exec']}", flush=True)
        reply = request(
            connection,
            {"type": "start_session", "cmd": shlex.split(desktop["Exec"]), "env": environment},
        )
    # greetd starts the session when this process exits.
    if reply["type"] != "success":
        raise SystemExit(f"greetd-login: session refused: {reply}")


if __name__ == "__main__":
    main()

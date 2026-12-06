"""Interactive, local-only Brain entry point. Installation never invokes this."""

import ctypes
import os
import re
import stat
from pathlib import Path


def command(mode, root, forbidden):
    if mode not in {"init", "doctor", "serve"}:
        raise ValueError("Choose init, doctor, or serve.")
    if not re.fullmatch(r"[a-zA-Z]:\\[^:/\x00-\x1f]+", root):
        raise ValueError("Select an absolute directory on a local fixed drive.")
    root = Path(root)
    if any(
        p == ".."
        or p.endswith((" ", "."))
        or p.isascii()
        and re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?", p, re.I)
        for p in root.parts[1:]
    ):
        raise ValueError("Invalid profile path.")
    if ctypes.windll.kernel32.GetDriveTypeW(str(root.anchor)) != 3:
        raise ValueError("Select a local fixed drive.")
    if any(root.is_relative_to(p) or p.is_relative_to(root) for p in forbidden):
        raise ValueError(
            "Choose a dedicated data directory outside package and system paths."
        )
    state, owner = root / "state", root / "owner.key"
    for p in (*reversed(root.parents), root, state, owner):
        try:
            attributes = p.lstat().st_file_attributes
        except FileNotFoundError:
            continue
        if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Profile paths must not use links or reparse points.")
    if mode == "init":
        if not root.is_dir() or any(root.iterdir()):
            raise ValueError("Create and select a dedicated EMPTY directory first.")
        return ["init", "--state-dir", str(state), "--owner-key-file", str(owner)]
    if (
        not state.is_dir()
        or not (state / "brain-auth.sqlite3").is_file()
        or not owner.is_file()
    ):
        raise ValueError("No initialized profile and owner key at this location.")
    args = [mode, "--state-dir", str(state), "--token-file", str(owner)]
    return args + (["--host", "127.0.0.1"] if mode == "serve" else [])


def main():
    print("WaveMind Brain | local, plaintext profile")
    mode = input("Action (init / doctor / serve): ").strip()
    root = input("Absolute path to your private data directory: ").strip()
    protected = [Path(__file__).resolve().parent]
    for var in (
        "LOCALAPPDATA",
        "APPDATA",
        "ProgramFiles",
        "ProgramFiles(x86)",
        "SystemRoot",
        "ProgramData",
    ):
        if os.environ.get(var):
            protected.append(Path(os.environ[var]))
    args = command(mode, root, protected)
    from wavemind.brain.cli import main as brain

    return brain(args)


if __name__ == "__main__":
    try:
        status = main()
    except (OSError, ValueError, EOFError) as error:
        print(error)
        status = 1
    try:
        input("Press Enter to close.")
    except EOFError:
        pass
    raise SystemExit(status)

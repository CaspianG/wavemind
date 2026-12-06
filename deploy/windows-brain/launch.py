"""Interactive, local-only Brain entry point. Installation never invokes this."""

import ctypes
import os
import re
import sqlite3
import stat
from contextlib import closing
from pathlib import Path


def _existing_profile(state, owner):
    main = state / "brain.sqlite3"
    auth = state / "brain-auth.sqlite3"
    experience = state / "brain-experience.sqlite3"
    incomplete = (
        "Incomplete Brain profile. Stop writers and inspect or recover a separate copy."
    )
    for db in (main, auth, experience):
        for suffix in ("", "-wal", "-shm", "-journal"):
            part = db.with_name(db.name + suffix)
            try:
                st = part.lstat()
            except FileNotFoundError:
                continue
            if (
                st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not stat.S_ISREG(st.st_mode)
            ):
                raise ValueError(incomplete)
            # Immutable reads do not replay a journal. Never grade an ambiguous
            # main/auth snapshot, or treat an orphan sidecar as a lazy store.
            if suffix and (
                not db.is_file()
                or (db != experience and suffix != "-shm" and st.st_size)
            ):
                raise ValueError(incomplete)
    if (
        not owner.is_file()
        or not owner.stat().st_size
        or not main.is_file()
        or not auth.is_file()
    ):
        raise ValueError(incomplete)

    def inspect(db):
        return closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True))

    try:
        with inspect(auth) as conn:
            if not conn.execute("SELECT 1 FROM bootstrap WHERE singleton=1").fetchone():
                raise ValueError(incomplete)
        with inspect(main) as conn:
            conn.execute("SELECT 1 FROM brains LIMIT 1")
            has_links = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='brain_experience_links'"
            ).fetchone()
            if (
                has_links
                and not experience.exists()
                and conn.execute(
                    "SELECT 1 FROM brain_experience_links WHERE experience_id<>'' LIMIT 1"
                ).fetchone()
            ):
                raise ValueError(incomplete)
    except sqlite3.Error as error:
        raise ValueError(incomplete) from error
    if experience.exists():
        # This store uses WAL; check its header without opening it in SQLite.
        with experience.open("rb") as f:
            if f.read(16) != b"SQLite format 3\x00":
                raise ValueError(incomplete)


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
    _existing_profile(state, owner)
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

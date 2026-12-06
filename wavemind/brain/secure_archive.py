"""Local age envelope for the authoritative Brain archive, not database encryption."""

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile

from .auth import BrainAuth
from .cli import _credential, local_path
from .models import BrainError
from .portability import _bootstrap, _owner
from .portability_archive import MAX_ARCHIVE_BYTES
from .service import BrainService


_HEADER = b"age-encryption.org/v1\n"
_RECIPIENT = re.compile(r"age1[023456789acdefghjklmnpqrstuvwxyz]{58}")
# Binary age has no compression; allow framing and recipient overhead.
_MAX_CIPHERTEXT = MAX_ARCHIVE_BYTES + 1024 * 1024


def _find_age():
    # No implicit working directory lookup, PATHEXT scripts or shell wrappers.
    name = "age.exe" if os.name == "nt" else "age"
    for entry in os.get_exec_path():
        directory = Path(entry)
        if directory.is_absolute() and not directory.as_posix().startswith("//"):
            path = directory / name
            if path.is_file() and os.access(path, os.X_OK):
                return str(path)
    raise BrainError("age_unavailable", "Install the age executable on a trusted PATH.")


def _scratch(value):
    root = local_path(value)
    if not root.is_dir():
        raise BrainError(
            "unsafe_scratch", "Select an existing protected scratch directory."
        )
    info = root.stat()
    if os.name == "posix" and (info.st_uid != os.geteuid() or info.st_mode & 0o077):
        raise BrainError(
            "unsafe_scratch", "Scratch must be owned by this user and private."
        )
    return tempfile.TemporaryDirectory(prefix="wmb-secure-", dir=root)


def _age(argv, source, output, scratch):
    # In particular, never pass the Brain token or ambient agent credentials.
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    env["PATH"] = ""
    env.update(
        {
            k: str(scratch)
            for k in (
                "TMPDIR",
                "TMP",
                "TEMP",
                "HOME",
                "USERPROFILE",
                "APPDATA",
                "XDG_CONFIG_HOME",
            )
        }
    )
    try:
        result = subprocess.run(
            argv,
            stdin=source,
            stdout=output,
            stderr=subprocess.DEVNULL,
            env=env,
            cwd=scratch,
            shell=False,
            timeout=900,
        )
    except subprocess.TimeoutExpired:
        raise BrainError(
            "age_timeout", "age exceeded the 15 minute operation limit."
        ) from None
    if result.returncode:
        raise BrainError(
            "age_failed", "age failed; check the selected key and archive."
        )


def _ciphertext(file):
    if (
        os.fstat(file.fileno()).st_size > _MAX_CIPHERTEXT
        or file.read(len(_HEADER)) != _HEADER
    ):
        raise BrainError(
            "invalid_ciphertext", "Expected a supported binary age v1 archive."
        )
    file.seek(0)


def _stamp(conn):
    # data_version tracks commits on other connections; total_changes tracks ours.
    return conn.execute("PRAGMA data_version").fetchone()[0], conn.total_changes


def _backup(args, service, principal, age):
    recipients = args.recipient
    if len(recipients) > 32 or not all(_RECIPIENT.fullmatch(r) for r in recipients):
        raise BrainError(
            "invalid_recipient", "Select 1 to 32 native age X25519 recipients."
        )
    flags = [part for r in recipients for part in ("--recipient", r)]
    with service.store.transaction() as conn:
        _owner(conn, principal, args.brain_id, "manage_access", "export", "read")
        stamp = _stamp(conn)
    dest = local_path(args.destination)
    if dest.is_relative_to(service.store.path.parent.resolve()):
        raise BrainError(
            "invalid_path", "Choose a backup destination outside the profile."
        )
    if dest.exists():
        raise BrainError("destination_exists", "Choose a new backup destination.")

    with _scratch(args.scratch_dir) as raw:
        scratch = Path(raw)
        plain = scratch / "snapshot.wmb"
        result = service.backup_brain(
            principal=principal, brain_id=args.brain_id, destination=plain
        )
        # backup_brain held authority through creation of the private snapshot.
        # Bridge its transaction to ciphertext publication without a revocation gap.
        with service.store.transaction(write=True) as conn:
            if _stamp(conn) != stamp:
                raise BrainError(
                    "snapshot_changed", "Brain state changed; retry the backup."
                )
            with tempfile.TemporaryDirectory(
                prefix=".wmb-seal-", dir=dest.parent
            ) as stage:
                partial = Path(stage) / "ciphertext"
                with plain.open("rb") as source, partial.open("x+b") as output:
                    _age([age, "--encrypt", *flags], source, output, scratch)
                    output.flush()
                    os.fsync(output.fileno())
                    output.seek(0)
                    _ciphertext(output)
                try:
                    if os.name == "nt":
                        os.rename(partial, dest)  # On Windows rename cannot replace.
                    else:
                        os.link(partial, dest)  # Atomic no-replace, same filesystem.
                except FileExistsError:
                    raise BrainError(
                        "destination_exists", "Choose a new backup destination."
                    ) from None
    return {**result, "archive": str(dest), "encryption": "age"}


def _restore(args, service, principal, age):
    _bootstrap(service, principal)
    if len(args.identity) > 32:
        raise BrainError("invalid_identity", "Select 1 to 32 local identity files.")
    flags = []
    for value in args.identity:
        path = local_path(value)
        if value == "-" or not path.is_file():
            raise BrainError(
                "invalid_identity", "Select an explicit local age identity file."
            )
        flags.extend(("--identity", str(path)))  # Only age reads the identity bytes.
    archive = local_path(args.archive)
    current = local_path(args.current_state_dir) if args.current_state_dir else None
    # age inherits the descriptor offset. A buffered reader can seek back only
    # within its Python buffer, leaving the child past the age header.
    with archive.open("rb", buffering=0) as source:
        _ciphertext(source)
        with _scratch(args.scratch_dir) as raw:
            scratch = Path(raw)
            plain = scratch / "snapshot.wmb"
            with plain.open("xb") as output:
                _age([age, "--decrypt", *flags], source, output, scratch)
            # age can emit plaintext chunks before detecting a damaged final chunk.
            # Never pass them to the restore parser until age exits successfully.
            if plain.stat().st_size > MAX_ARCHIVE_BYTES:
                raise BrainError(
                    "archive_limit", "Brain archive exceeds supported size."
                )
            return service.restore_brain(
                principal=principal, archive=plain, current_state_dir=current
            )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("backup", "restore"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument(
            "--state-dir", required=True, help="Initialized local Brain profile."
        )
        command.add_argument(
            "--token-file",
            help="Selected Brain credential; otherwise environment or prompt.",
        )
        command.add_argument(
            "--scratch-dir",
            required=True,
            help="Existing private directory on operator-protected encrypted storage or RAM.",
        )
        if name == "backup":
            command.add_argument("--brain-id", required=True)
            command.add_argument("--destination", required=True)
            command.add_argument(
                "--recipient",
                action="append",
                required=True,
                help="Native age1 public recipient (repeatable).",
            )
        else:
            command.add_argument("--archive", required=True)
            command.add_argument(
                "--identity",
                action="append",
                required=True,
                help="Native age identity file (repeatable).",
            )
            command.add_argument(
                "--current-state-dir",
                help="Separate authorized profile for history verification.",
            )
    args = parser.parse_args(argv)
    service = auth = None
    try:
        age = _find_age()
        state = local_path(args.state_dir)
        if not (state / "brain-auth.sqlite3").is_file():
            raise BrainError(
                "bootstrap_required", "Select a previously initialized Brain profile."
            )
        auth = BrainAuth(state)
        principal = auth.authenticate(_credential(args))
        service = BrainService(state, bootstrap_owner=auth.owner_identity)
        operation = _backup if args.command == "backup" else _restore
        result = operation(args, service, principal, age)
        print(json.dumps(result, allow_nan=False))
        return 0
    except BrainError as error:
        code, message = error.code, error.message
    except (OSError, sqlite3.Error, ValueError, RuntimeError):
        code, message = (
            "local_operation_failed",
            "Check local paths, protected storage, free space and age installation.",
        )
    finally:
        if service is not None:
            service.close()
        if auth is not None:
            auth.close()
    print(json.dumps({"error": {"code": code, "message": message}}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""Transport failure tests and an optional, real age CLI recovery drill."""

import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event

import pytest

from wavemind.brain.auth import BrainAuth
from wavemind.brain.service import BrainService


MODULE = "wavemind.brain.secure_archive"
HEADER = b"age-encryption.org/v1\n"
# Shape only: only age itself validates the Bech32 checksum.
RECIPIENT = "age1" + "q" * 58


@pytest.fixture
def paths(tmp_path):
    profile = tmp_path / "source"
    auth = BrainAuth(profile)
    token = auth.bootstrap_owner()
    owner = auth.authenticate(token)
    auth.close()
    service = BrainService(profile)
    try:
        bid = service.create_brain(principal=owner, title="Recovery drill")["id"]
        preview = service.preview_import(
            principal=owner,
            brain_id=bid,
            files=[
                {"name": "drill.txt", "content": b"private recovery drill sentinel"}
            ],
        )
        service.commit_import(
            principal=owner,
            brain_id=bid,
            preview_id=preview["id"],
            accepted_ids=[preview["files"][0]["id"]],
        )
    finally:
        service.close()
    key = tmp_path / "token"
    key.write_text(token)
    scratch = tmp_path / "protected scratch"
    scratch.mkdir(mode=0o700)
    return profile, key, bid, scratch, tmp_path / "sealed & portable.age"


def backup_args(paths, recipient=RECIPIENT):
    profile, token, bid, scratch, dest = paths
    return [
        "backup",
        "--state-dir",
        str(profile),
        "--token-file",
        str(token),
        "--brain-id",
        bid,
        "--scratch-dir",
        str(scratch),
        "--destination",
        str(dest),
        "--recipient",
        recipient,
    ]


def restore_args(paths, state, token, identity):
    return [
        "restore",
        "--state-dir",
        str(state),
        "--token-file",
        str(token),
        "--scratch-dir",
        str(paths[3]),
        "--archive",
        str(paths[4]),
        "--identity",
        str(identity),
    ]


def init_target(tmp_path):
    profile = tmp_path / "recovery"
    auth = BrainAuth(profile)
    token = tmp_path / "recovery-token"
    token.write_text(auth.bootstrap_owner())
    owner = auth.authenticate(token.read_text())
    auth.close()
    return profile, token, owner


def test_missing_age_refuses_without_creating_state(tmp_path, monkeypatch, capsys):
    from wavemind.brain import secure_archive as secure

    monkeypatch.setenv("PATH", str(tmp_path))
    absent = tmp_path / "not-initialized"
    args = backup_args((absent, absent, "id", absent, tmp_path / "out"))
    assert secure.main(args) != 0
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "age_unavailable"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("recipient", ["-p", "age1abc;whoami", "age1test1plugin", ""])
def test_refuses_non_native_recipient(paths, monkeypatch, recipient, capsys):
    from wavemind.brain import secure_archive as secure

    monkeypatch.setattr(secure, "_find_age", lambda: "age")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("launched age"))
    assert secure.main([*backup_args(paths)[:-2], "--recipient=" + recipient]) != 0
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "invalid_recipient"
    assert not paths[4].exists() and not list(paths[3].iterdir())


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        ("age", "age_failed"),
        ("timeout", "age_timeout"),
        ("existing", "destination_exists"),
        ("racing", "destination_exists"),
        ("revoked", "snapshot_changed"),
    ],
)
def test_backup_does_not_publish_or_overwrite_on_failure(
    paths, monkeypatch, failure, code, capsys
):
    from wavemind.brain import secure_archive as secure

    profile, key, bid, scratch, dest = paths
    monkeypatch.setattr(secure, "_find_age", lambda: "age")
    monkeypatch.setenv("WAVEMIND_BRAIN_TOKEN", "should-not-reach-child")

    def run(argv, *, stdin, stdout, env, **kwargs):
        assert failure in {"age", "racing", "timeout", "revoked"}
        assert argv == ["age", "--encrypt", "--recipient", RECIPIENT]
        assert not kwargs.get("shell") and "WAVEMIND_BRAIN_TOKEN" not in env
        assert Path(stdin.name).is_relative_to(scratch) and stdin.read(2) == b"PK"
        stdout.write(HEADER + b"transport test only")
        if failure == "timeout":
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
        if failure == "racing":
            dest.write_bytes(b"keep")
        return subprocess.CompletedProcess(argv, int(failure == "age"))

    monkeypatch.setattr(subprocess, "run", run)
    if failure == "existing":
        dest.write_bytes(b"keep")
    if failure == "revoked":
        original = BrainService.backup_brain

        def backup_then_revoke(service, **kwargs):
            result = original(service, **kwargs)
            owner = kwargs["principal"]
            source = service.list_sources(principal=owner, brain_id=bid)[0]
            service.change_source(
                principal=owner, brain_id=bid, source_id=source["id"], action="revoke"
            )
            return result

        monkeypatch.setattr(BrainService, "backup_brain", backup_then_revoke)
    before = set(dest.parent.iterdir())
    assert secure.main(backup_args(paths)) != 0
    assert json.loads(capsys.readouterr().err)["error"]["code"] == code
    if failure in {"existing", "racing"}:
        assert dest.read_bytes() == b"keep"
        before.add(dest)
    assert set(dest.parent.iterdir()) == before
    assert list(scratch.iterdir()) == []


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        ("source", "snapshot_changed"),
        ("membership", "not_found"),
        ("credential", "unauthenticated"),
    ],
)
def test_writer_can_revoke_while_ciphertext_is_private(
    paths, monkeypatch, capsys, mutation, code
):
    from wavemind.brain import secure_archive as secure

    profile, key, bid, scratch, old_dest = paths
    delivery = old_dest.parent / "delivery"
    delivery.mkdir()
    dest = delivery / old_dest.name
    entered, finish = Event(), Event()

    def seal(argv, source, output, directory):
        output.write(HEADER + b"finished but not admitted")
        output.flush()
        entered.set()
        assert finish.wait(10)

    monkeypatch.setattr(secure, "_find_age", lambda: "age")
    monkeypatch.setattr(secure, "_age", seal)
    with closing(BrainAuth(profile)) as auth, closing(BrainService(profile)) as writer:
        token = key.read_text()
        owner = auth.authenticate(token)
        sid = writer.list_sources(principal=owner, brain_id=bid)[0]["id"]
        writer.set_member(
            principal=owner, brain_id=bid, identity="backup-owner", role="owner"
        )
        writer.store._conn.execute("PRAGMA busy_timeout=500")
        with ThreadPoolExecutor(max_workers=1) as pool:
            job = pool.submit(secure.main, backup_args((*paths[:4], dest)))
            try:
                assert entered.wait(10)
                if mutation == "source":
                    writer.change_source(
                        principal=owner, brain_id=bid, source_id=sid, action="revoke"
                    )
                elif mutation == "membership":
                    writer.set_member(
                        principal=owner,
                        brain_id=bid,
                        identity=owner.identity,
                        role="reader",
                    )
                else:
                    auth.revoke_token(principal=owner, token_id=auth.token_id(token))
                assert not list(delivery.iterdir())
                assert any(
                    f.is_file() and f.read_bytes().startswith(HEADER)
                    for f in scratch.rglob("*")
                )
            finally:
                finish.set()
            assert job.result(10) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == code
    assert not list(delivery.iterdir()) and not list(scratch.iterdir())


def test_missing_private_ciphertext_stage_is_not_created(paths, monkeypatch, capsys):
    from wavemind.brain import secure_archive as secure

    missing = paths[3] / "missing"
    monkeypatch.setattr(secure, "_find_age", lambda: "age")
    monkeypatch.setattr(secure, "_age", lambda *a: pytest.fail("launched age"))
    assert (
        secure.main([*backup_args(paths), "--ciphertext-stage-dir", str(missing)]) == 2
    )
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "unsafe_scratch"
    assert not missing.exists() and not paths[4].exists()


@pytest.mark.parametrize("change_private", [False, True])
def test_linked_private_snapshot_at_publication(
    paths, monkeypatch, capsys, change_private
):
    from wavemind.brain import secure_archive as secure
    from .test_portability import import_text, verified_runs

    profile, key, bid, scratch, dest = paths
    with closing(BrainAuth(profile)) as auth, closing(BrainService(profile)) as service:
        owner = auth.authenticate(key.read_text())
        cid = import_text(service, owner, bid)["citations"][0]["id"]
        service.propose_claims(
            principal=owner,
            brain_id=bid,
            claims=[
                dict(
                    id="inspection",
                    kind="goal",
                    key="orchard",
                    content="Inspect the orchard",
                    citation_ids=[cid],
                )
            ],
        )
        service.review_claims(
            principal=owner, brain_id=bid, claim_ids=["inspection"], action="approve"
        )
        verified_runs(service, owner, bid, count=1)
        private_path = service.experience.private.path
    stage = dest.parent / "private-ciphertext-stage"
    stage.mkdir(mode=0o700)

    def seal(argv, source, output, directory):
        assert Path(output.name).is_relative_to(stage) and Path(
            source.name
        ).is_relative_to(scratch)
        assert not dest.exists()
        if change_private:
            with closing(sqlite3.connect(private_path, timeout=0.5)) as writer, writer:
                assert writer.execute(
                    "UPDATE experience_records SET content='fixture changed'"
                ).rowcount
        output.write(HEADER + b"test ciphertext")

    monkeypatch.setattr(secure, "_find_age", lambda: "age")
    monkeypatch.setattr(secure, "_age", seal)
    rc = secure.main([*backup_args(paths), "--ciphertext-stage-dir", str(stage)])
    if change_private:
        assert rc == 2 and not dest.exists()
        assert (
            json.loads(capsys.readouterr().err)["error"]["code"] == "snapshot_changed"
        )
    else:
        assert rc == 0 and dest.read_bytes() == HEADER + b"test ciphertext"
        assert json.loads(capsys.readouterr().out)["private_state"] == "included"
    assert not list(stage.iterdir()) and not list(scratch.iterdir())


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory modes and fsync")
def test_public_stage_refused_and_directory_sync_error_preserves_archive(
    paths, monkeypatch, capsys
):
    from wavemind.brain import secure_archive as secure

    stage = paths[4].parent / "stage"
    stage.mkdir()
    stage.chmod(0o755)
    monkeypatch.setattr(secure, "_find_age", lambda: "age")

    def seal(argv, source, output, scratch):
        assert Path(output.name).is_relative_to(stage)
        assert os.fstat(output.fileno()).st_mode & 0o077 == 0
        output.write(HEADER + b"sealed")

    monkeypatch.setattr(secure, "_age", seal)
    args = [*backup_args(paths), "--ciphertext-stage-dir", str(stage)]
    assert secure.main(args) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "unsafe_scratch"
    assert not paths[4].exists()
    stage.chmod(0o700)
    fsync = os.fsync

    def fail_directory(fd):
        info = os.fstat(fd)
        if stat.S_ISDIR(info.st_mode):
            assert os.path.samestat(info, paths[4].parent.stat())
            assert paths[4].read_bytes() == HEADER + b"sealed"
            raise OSError("directory flush failed")
        fsync(fd)

    monkeypatch.setattr(os, "fsync", fail_directory)
    assert secure.main(args) == 2
    assert (
        json.loads(capsys.readouterr().err)["error"]["code"]
        == "archive_durability_unknown"
    )
    assert paths[4].read_bytes() == HEADER + b"sealed"
    assert not list(stage.iterdir()) and not list(paths[3].iterdir())


def test_age_partial_decryption_never_reaches_restore(
    paths, tmp_path, monkeypatch, capsys
):
    from wavemind.brain import secure_archive as secure

    state, token, _ = init_target(tmp_path)
    identity = tmp_path / "-identity & with spaces"
    identity.touch()
    paths[4].write_bytes(HEADER + b"test input")
    monkeypatch.setattr(secure, "_find_age", lambda: "age")

    def run(argv, *, stdin, stdout, **kwargs):
        assert argv == ["age", "--decrypt", "--identity", str(identity)]
        assert not kwargs.get("shell") and stdin.read().startswith(HEADER)
        assert Path(stdout.name).is_relative_to(paths[3])
        stdout.write(b"unauthenticated partial output")
        return subprocess.CompletedProcess(argv, 1)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(
        BrainService,
        "restore_brain",
        lambda *a, **k: pytest.fail("restored partial output"),
    )
    assert secure.main(restore_args(paths, state, token, identity)) != 0
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "age_failed"
    assert not list(paths[3].iterdir())


def test_child_receives_entire_ciphertext_after_header_check(
    paths, tmp_path, monkeypatch, capsys
):
    """A child inherits the kernel file offset, not Python's buffered position."""
    from wavemind.brain import secure_archive as secure

    state, token, _ = init_target(tmp_path)
    identity = tmp_path / "synthetic-identity"
    identity.touch()
    paths[4].write_bytes(HEADER + b"T" * 8192)
    launch = secure._age

    def child(argv, source, output, scratch):
        program = (
            "import sys; "
            f"assert sys.stdin.buffer.read() == {HEADER!r} + b'T' * 8192; "
            "sys.stdout.buffer.write(b'not a Brain archive')"
        )
        launch([sys.executable, "-I", "-B", "-c", program], source, output, scratch)

    monkeypatch.setattr(secure, "_find_age", lambda: "age")
    monkeypatch.setattr(secure, "_age", child)
    assert secure.main(restore_args(paths, state, token, identity)) != 0
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "invalid_archive"
    assert not list(paths[3].iterdir())


@pytest.mark.parametrize("current_history", [False, True])
def test_authoritative_recovery_with_transport_stub(
    paths, tmp_path, monkeypatch, capsys, current_history
):
    """Keep the real snapshot in memory; this stub does not test encryption."""
    from wavemind.brain import secure_archive as secure

    profile, token, bid, scratch, dest = paths
    payload = None

    def run(argv, *, stdin, stdout, **kwargs):
        nonlocal payload
        if argv[1] == "--encrypt":
            payload = stdin.read()
            stdout.write(HEADER + b"test marker")
        else:
            assert stdin.read() == HEADER + b"test marker"
            stdout.write(payload)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(secure, "_find_age", lambda: "age")
    monkeypatch.setattr(subprocess, "run", run)
    assert secure.main(backup_args(paths)) == 0
    assert json.loads(capsys.readouterr().out)["archive"] == str(dest)
    identity = tmp_path / "synthetic-identity"
    identity.touch()
    state, recovery_token, owner = init_target(tmp_path)
    if current_history:
        # History verification must use the same authorized owner at both ends.
        with closing(BrainAuth(profile)) as auth:
            original_owner = auth.authenticate(token.read_text())
        with closing(BrainService(profile)) as service:
            service.set_member(
                principal=original_owner,
                brain_id=bid,
                identity=owner.identity,
                role="owner",
            )
    args = restore_args(paths, state, recovery_token, identity)
    if current_history:
        args.extend(("--current-state-dir", str(profile)))
    assert secure.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["current_history_verified"] is current_history
    with closing(BrainService(state)) as service:
        sources = service.list_managed_sources(principal=owner, brain_id=bid)["sources"]
        assert [s["status"] for s in sources] == [
            "active" if current_history else "quarantined"
        ]
    assert secure.main(args) != 0
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "target_not_empty"
    assert not list(scratch.iterdir())


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        ("not_initialized", "bootstrap_required"),
        ("bad_token", "unauthenticated"),
        ("missing_scratch", "unsafe_scratch"),
        ("profile_destination", "invalid_path"),
    ],
)
def test_local_preconditions(paths, tmp_path, monkeypatch, failure, code, capsys):
    from wavemind.brain import secure_archive as secure

    path_values = list(paths)
    if failure == "not_initialized":
        path_values[0] = tmp_path / "absent"
    elif failure == "bad_token":
        path_values[1].write_text("not a token")
    elif failure == "missing_scratch":
        path_values[3] = tmp_path / "absent"
    else:
        path_values[4] = paths[0] / "brain.sqlite3-wal"
    monkeypatch.setattr(secure, "_find_age", lambda: "age")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("launched age"))
    assert secure.main(backup_args(path_values)) != 0
    assert json.loads(capsys.readouterr().err)["error"]["code"] == code
    assert not (tmp_path / "absent").exists()
    assert not paths[4].exists() and not list(paths[3].iterdir())


@pytest.fixture
def identity_directory(tmp_path):
    with tempfile.TemporaryDirectory(dir=tmp_path) as directory:
        yield Path(directory)


def test_real_age_portable_recovery(paths, tmp_path, identity_directory):
    age, keygen = (shutil.which(tool) for tool in ("age", "age-keygen"))
    if not age or not keygen:
        pytest.skip("requires local age and age-keygen; no download or key discovery")

    def execute(args):
        return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True)

    def cli(*args):
        return execute([sys.executable, "-B", "-m", MODULE, *args])

    def fresh(name):
        identity = identity_directory / name
        help_result = execute([keygen, "--help"])
        key_type = (
            ["-pq=false"]
            if b"-pq=false" in help_result.stdout + help_result.stderr
            else []
        )
        execute([keygen, *key_type, "-o", str(identity)]).check_returncode()
        public = execute([keygen, "-y", str(identity)])
        public.check_returncode()
        return identity, public.stdout.decode("ascii").strip()

    first, public = fresh("first identity")
    second, recovery_public = fresh("recovery & identity")
    wrong, _ = fresh("wrong identity")
    assert (
        cli(*backup_args(paths, public), "--recipient", recovery_public).returncode == 0
    )
    ciphertext = paths[4].read_bytes()
    assert (
        ciphertext.startswith(HEADER)
        and b"private recovery drill sentinel" not in ciphertext
    )
    assert cli(*backup_args(paths, public)).returncode != 0
    assert paths[4].read_bytes() == ciphertext
    # Independent age reader: the payload is the standard Brain ZIP.
    decoded = execute([age, "-d", "-i", str(first), str(paths[4])])
    decoded.check_returncode()
    assert (
        decoded.stdout.startswith(b"PK")
        and b"private recovery drill sentinel" in decoded.stdout
    )

    state, token, owner = init_target(tmp_path)
    restore = restore_args(paths, state, token, second)
    for data, ident in [
        (ciphertext, wrong),
        (ciphertext[:-1], second),
        (ciphertext[:-1] + bytes([ciphertext[-1] ^ 1]), second),
    ]:
        paths[4].write_bytes(data)
        assert cli(*restore_args(paths, state, token, ident)).returncode != 0
        assert not list(paths[3].iterdir())
    paths[4].write_bytes(ciphertext)
    result = cli(*restore)
    assert result.returncode == 0, result.stderr
    assert "restored_sources_quarantined" in json.loads(result.stdout)["warnings"]
    preserved = cli(*restore)
    assert json.loads(preserved.stderr)["error"]["code"] == "target_not_empty"
    service = BrainService(state)
    try:
        assert not service.list_sources(principal=owner, brain_id=paths[2])
        sources = service.list_managed_sources(principal=owner, brain_id=paths[2])[
            "sources"
        ]
        assert [s["status"] for s in sources] == ["quarantined"]
        detail = service.review_restored_source(
            principal=owner, brain_id=paths[2], source_id=sources[0]["id"]
        )
        assert detail["citations"][0]["text"] == "private recovery drill sentinel"
    finally:
        service.close()
    assert not list(paths[3].iterdir())

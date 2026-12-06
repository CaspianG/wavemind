"""Use the real D1 app, not an imitation of the handoff endpoints."""

import http.client
import io
import socket
import threading
import time
from contextlib import contextmanager

import pytest
import uvicorn
from fastapi import FastAPI

from wavemind.brain.auth import BrainAuth
from wavemind.brain.http import mount_brain
from wavemind.brain.service import BrainService
from .test_experience_bridge import independent_runs, import_text


@contextmanager
def loopback(service, auth):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        auth.allowed_hosts = (f"127.0.0.1:{port}",)
        app = FastAPI()
        mount_brain(app, service, auth)
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                lifespan="off",
                access_log=False,
                log_config=None,
                ws="none",
                proxy_headers=False,
            )
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while (
                not server.started and thread.is_alive() and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            assert server.started
            yield port
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def test_model_replacement_on_live_loopback(tmp_path, monkeypatch):
    from wavemind.brain.client import ClientError, SuccessorClient

    auth = BrainAuth(tmp_path)
    owner = auth.authenticate(auth.bootstrap_owner())
    service = BrainService(tmp_path, bootstrap_owner=owner.identity)
    try:
        brain = service.create_brain(principal=owner, title="Operations")["id"]
        other = service.create_brain(principal=owner, title="Separate namespace")["id"]

        def grant(label, **kw):
            return auth.issue_agent(
                principal=owner,
                brain_ids=[brain],
                operations=["read", "record_outcome"],
                label=label,
                **kw,
            )

        original = grant("outgoing")
        successor = grant("successor")
        source = import_text(service, owner, brain)
        cid = source["citations"][0]["id"]
        service.propose_claims(
            principal=owner,
            brain_id=brain,
            claims=[
                dict(
                    id="goal",
                    kind="goal",
                    key="orchard",
                    content="Check the orchard.",
                    citation_ids=[cid],
                )
            ],
        )
        service.review_claims(
            principal=owner, brain_id=brain, claim_ids=["goal"], action="approve"
        )
        limited = grant("restricted", source_grants={brain: [source["id"]]})
        independent_runs(service, owner, auth.authenticate(original["token"]), brain)
        monkeypatch.setenv("WAVEMIND_BRAIN_TOKEN", original["token"])
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
        monkeypatch.setenv("NO_PROXY", "")
        with loopback(service, auth) as port:

            def client(credential, bid=brain, **kw):
                return SuccessorClient(
                    brain_id=bid, token=credential["token"], port=port, **kw
                )

            old, new = client(original), client(successor)
            query = "What should be checked in the orchard?"
            packet = old.context(query)
            assert old.access(packet["id"])["digest"] == packet["digest"]
            ref = old.discover(query)["matches"][0]["reference"]
            assert ref == new.discover(query)["matches"][0]["reference"]
            _, old_receipt = old.apply_and_record(ref, query, run_id="outgoing-run")
            auth.revoke_token(principal=owner, token_id=original["token_id"])
            with pytest.raises(ClientError) as err:
                old.access(packet["id"])
            assert err.value.status == 401
            with pytest.raises(ClientError):
                new.access(packet["id"])
            with pytest.raises(ClientError):
                client(successor, other).context(query)
            with pytest.raises(ClientError):
                client(successor, project_id="other-project").resume(ref, query)
            with pytest.raises(ClientError):
                new.resume({**ref, "brain_id": other}, query)
            with pytest.raises(ClientError):
                client(limited).resume(ref, query)

            handoff, receipt = new.apply_and_record(ref, query, run_id="drill-1")
            assert handoff["procedure"]["id"] == ref["procedure_id"]
            assert [c["id"] for c in handoff["claims"]] == ["goal"]
            assert receipt.id == new.receipt(handoff, run_id="drill-1").id
            assert new.access(handoff["packet_id"])["id"] == handoff["packet_id"]
            with pytest.raises(ClientError):
                client(successor, project_id="other-project").receipt(
                    handoff, run_id="other"
                )
            # A separately observed result may arrive after the packet stops being current.
            result_cid = import_text(service, owner, brain, "Inspection finished.")[
                "citations"
            ][0]["id"]
            with pytest.raises(ClientError):
                new.access(handoff["packet_id"])
            fields = dict(
                idempotency_key="drill-result",
                summary="Inspection finished.",
                procedure=["Checked orchard"],
                evidence_citation_ids=[result_cid],
            )
            with pytest.raises(ClientError, match="byte limit"):
                new.report(
                    receipt,
                    **{
                        **fields,
                        "procedure": ["x" * 1024] * 50,
                        "evidence_citation_ids": ["x" * 256] * 100,
                    },
                )
            with pytest.raises(ClientError) as err:
                old.report(old_receipt, **fields)
            assert err.value.status == 401
            report = new.report(receipt, **fields)
            assert report["status"] == "unverified" and report["verification"] is None
            assert new.report(receipt, **fields)["id"] == report["id"]
            with pytest.raises(ClientError):
                old.report(receipt, **fields)
            from examples.successor_client import walkthrough

            answers = iter(
                [
                    query,
                    "1",
                    "interactive-job",
                    "yes",
                    "Checked the log.",
                    "Reviewed the result",
                    "",
                    result_cid,
                    "interactive-result",
                ]
            )
            screens = []
            walkthrough(new, ask=lambda _: next(answers), show=screens.append)
            assert screens[-1].startswith("Outcome: ") and '"unverified"' in screens[-1]
            retained = new.resume(ref, query)
            service.change_source(
                principal=owner, brain_id=brain, source_id=source["id"], action="revoke"
            )
            for operation in (
                lambda: new.resume(ref, query),
                lambda: new.access(retained["packet_id"]),
                lambda: new.receipt(retained, run_id="no-longer-eligible"),
                lambda: new.report(receipt, **fields),
            ):
                with pytest.raises(ClientError):
                    operation()
            assert not new.discover(query)["matches"]
    finally:
        service.close()
        auth.close()


def test_project_pending_is_live_no_action_context(tmp_path):
    from wavemind.brain.client import ClientError, SuccessorClient
    from wavemind.brain.sources import mark_context_pending

    auth = BrainAuth(tmp_path)
    token = auth.bootstrap_owner()
    owner = auth.authenticate(token)
    service = BrainService(tmp_path, bootstrap_owner=owner.identity)
    try:
        bid = service.create_brain(principal=owner, title="Pending")["id"]
        with service.store.transaction(write=True) as conn:
            mark_context_pending(conn, brain_id=bid, reason="test")
        with loopback(service, auth) as port:
            client = SuccessorClient(
                brain_id=bid, token=token, project_id="selected", port=port
            )
            packet = client.context("What is known?")
            assert (
                packet["project_id"] is None
                and packet["coverage"]["status"] == "pending"
            )
            found = client.discover("What is known?")
            assert (
                found["matches"] == []
                and "context_pending_no_action" in found["warnings"]
            )
            with pytest.raises(ClientError) as err:
                client.access(packet["id"])
            assert err.value.status == 422
    finally:
        service.close()
        auth.close()


@pytest.mark.parametrize(
    "changes",
    [
        {"claims": [{"private": "do not return"}]},
        {"project_id": "unselected"},
        {"brain_id": "e" * 32},
        {"warnings": []},
        {"coverage": {"status": "partial"}},
    ],
)
def test_pending_never_waives_scope_for_usable_content(monkeypatch, changes):
    from wavemind.brain.client import ClientError, SuccessorClient

    client = SuccessorClient(brain_id="f" * 32, token="a" * 43, project_id="selected")
    pending = dict(
        schema="wavemind.brain_context.v1",
        id="a" * 32,
        brain_id="f" * 32,
        project_id=None,
        coverage={"status": "pending"},
        warnings=["context_pending_no_action"],
        claims=[],
        citations=[],
        experiences=[],
        conflicts=[],
    )
    monkeypatch.setattr(SuccessorClient, "_post", lambda *a: {**pending, **changes})
    with pytest.raises(ClientError):
        client.context("query")
    monkeypatch.setattr(SuccessorClient, "_post", lambda *a: pending)
    with pytest.raises(ClientError):
        client.access(pending["id"])


class WireSocket:
    """Feed http.client a response without creating another HTTP service."""

    def __init__(self, response):
        self.response = response
        self.writes = []

    def makefile(self, mode):
        return io.BytesIO(self.response)

    def sendall(self, data):
        self.writes.append(data)

    def close(self):
        pass


@pytest.mark.parametrize("stop", ["review", "receipt", "report"])
def test_walkthrough_requires_explicit_choices(stop):
    from examples.successor_client import walkthrough

    calls = []

    class Client:
        def discover(self, question):
            return {
                "matches": [{"content": "\x1b[2J", "reference": "ref"}],
                "warnings": [],
                "unknowns": [],
            }

        def resume(self, reference, question):
            return {
                "procedure": {"content": "review first"},
                "claims": [],
                "citations": [],
                "warnings": [],
                "unknowns": [],
            }

        def receipt(self, handoff, *, run_id):
            calls.append(("receipt", run_id))
            return "receipt"

        def report(self, receipt, **fields):
            calls.append(("report", receipt, fields))
            return {"id": "outcome", "status": "unverified"}

    replies = (
        ["orchard?", "1", ""]
        if stop == "review"
        else ["orchard?", "1", "run-1", "yes" if stop == "report" else ""]
    )
    if stop == "report":
        replies += [
            "Reviewed the harvest.",
            "Checked the log.",
            "",
            "citation-1",
            "attempt-1",
        ]
    inputs = iter(replies)
    screens = []
    walkthrough(Client(), ask=lambda _: next(inputs), show=screens.append)
    assert not any("\x1b" in screen for screen in screens)
    assert any("review first" in screen for screen in screens)
    assert calls == (
        []
        if stop == "review"
        else [("receipt", "run-1")]
        + (
            [
                (
                    "report",
                    "receipt",
                    dict(
                        summary="Reviewed the harvest.",
                        procedure=["Checked the log."],
                        evidence_citation_ids=["citation-1"],
                        idempotency_key="attempt-1",
                    ),
                )
            ]
            if stop == "report"
            else []
        )
    )


@pytest.mark.parametrize(
    "reply",
    [
        b"HTTP/1.1 307 Temporary Redirect\r\nLocation: http://example.invalid/sensitive\r\n\r\n",
        b"HTTP/1.1 401 sensitive reason\r\n\r\nsensitive error body",
        b"sensitive invalid status line\r\n",
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 9999999\r\n\r\n{}",
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 20\r\n\r\n{}",
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n"
        + b" " * (512 * 1024)
        + b"{}",
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\nsensitive malformed JSON",
    ],
    ids=[
        "redirect",
        "denied",
        "invalid-status",
        "declared-size",
        "truncated",
        "stream-size",
        "invalid-json",
    ],
)
def test_transport_errors_are_bounded_and_redacted(monkeypatch, reply, capsys):
    from wavemind.brain.client import ClientError, SuccessorClient

    connections = []

    def connect(conn):
        assert conn.host == "127.0.0.1" and conn.port == 8000 and 0 < conn.timeout <= 30
        conn.sock = WireSocket(reply)
        connections.append(conn.sock)

    monkeypatch.setattr(http.client.HTTPConnection, "connect", connect)
    monkeypatch.setattr(http.client.HTTPConnection, "debuglevel", 1)
    token = "secret-token-" * 4
    c = SuccessorClient(brain_id="f" * 32, token=token)
    with pytest.raises(ClientError) as err:
        c.context("sensitive question")
    assert len(connections) == 1
    public = repr(c) + repr(err.value) + str(err.value) + "".join(capsys.readouterr())
    assert "sensitive" not in public and token not in public
    assert err.value.__context__ is None


def test_invalid_config_and_input_refused_before_network(monkeypatch):
    from wavemind.brain.client import ClientError, SuccessorClient

    monkeypatch.setattr(
        http.client.HTTPConnection, "connect", lambda _: pytest.fail("connected")
    )
    monkeypatch.setenv("WAVEMIND_BRAIN_TOKEN", "a" * 43)
    valid = dict(brain_id="f" * 32, token="b" * 43)
    for bad in (
        dict(host="localhost"),
        dict(host="example.invalid"),
        dict(port=0),
        dict(timeout=float("nan")),
        dict(timeout=0),
        dict(brain_id="../other"),
        dict(token=None),
        dict(token="a" * 43 + "\r\nother"),
    ):
        with pytest.raises(ClientError):
            SuccessorClient(**{**valid, **bad})
    c = SuccessorClient(**valid)
    with pytest.raises(ClientError):
        c.context("s" * 100000)


@pytest.mark.parametrize(
    ("host", "expected"), [("127.0.0.1", b"127.0.0.1:80"), ("::1", b"[::1]:80")]
)
def test_d1_host_includes_explicit_port_even_on_port_80(monkeypatch, host, expected):
    from wavemind.brain.client import SuccessorClient, ClientError

    sock = WireSocket(b"HTTP/1.1 404 Not Found\r\n\r\n")
    monkeypatch.setattr(
        http.client.HTTPConnection, "connect", lambda conn: setattr(conn, "sock", sock)
    )
    with pytest.raises(ClientError) as err:
        SuccessorClient(brain_id="f" * 32, token="a" * 43, host=host, port=80).context(
            "query"
        )
    assert err.value.status == 404
    assert b"\r\nHost: " + expected + b"\r\n" in sock.writes[0]

import json
import time

import pytest
from fastapi.testclient import TestClient

from wavemind.api import create_app
from wavemind.brain.auth import BrainAuth
from wavemind.brain.cli import main as brain_cli
from wavemind.brain.mcp import BrainMCPAdapter
from wavemind.brain.models import BrainError
from wavemind.brain.service import BrainService
from .test_experience_bridge import import_text, independent_runs


def test_model_replacement_uses_live_authority_and_independent_evidence(
    tmp_path, monkeypatch, capsys
):
    auth = BrainAuth(tmp_path)
    owner = auth.authenticate(auth.bootstrap_owner())
    service = BrainService(tmp_path, bootstrap_owner=owner.identity)
    try:
        brain = service.create_brain(principal=owner, title="Operations")["id"]
        common = dict(
            principal=owner, brain_ids=[brain], operations=["read", "record_outcome"]
        )
        original = auth.issue_agent(**common, label="Model A")
        actor = auth.authenticate(original["token"])
        source = import_text(service, owner, brain, "Check the orchard.")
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
        query = dict(brain_id=brain, question="orchard")
        independent_runs(service, owner, actor, brain, count=1)
        first = service.build_context(principal=actor, **query)
        assert not first["experiences"]
        with pytest.raises(BrainError):
            service.prepare_handoff(
                principal=actor,
                brain_id=brain,
                packet_id=first["id"],
                procedure_id="0" * 32,
            )
        independent_runs(service, owner, actor, brain, count=2, prefix="later")
        first = service.build_context(principal=actor, **query)
        pid = first["experiences"][0]["id"]
        app = create_app(brain_service=service, brain_auth=auth, brain_only=True)
        # No lifespan here: the test runs the real maintenance explicitly.
        client_http = TestClient(app, base_url="http://127.0.0.1:8000")
        try:
            response = client_http.post(
                f"/brain/api/{brain}/handoff/prepare",
                headers={"Authorization": "Bearer " + original["token"]},
                json=dict(packet_id=first["id"], procedure_id=pid),
            )
            assert response.status_code == 200
            ref = response.json()
        finally:
            client_http.close()
        assert set(ref) == {
            "schema",
            "brain_id",
            "project_id",
            "procedure_id",
            "anchor_outcome_id",
        }
        common_cli = ["--state-dir", str(tmp_path), "--brain-id", brain]
        selected = ["--packet-id", first["id"], "--procedure-id", pid]
        monkeypatch.setenv("WAVEMIND_BRAIN_TOKEN", original["token"])
        assert brain_cli(["handoff-prepare", *common_cli, *selected]) == 0
        assert json.loads(capsys.readouterr().out) == ref
        auth.revoke_token(principal=owner, token_id=original["token_id"])
        service.close()
        future = time.time() + 5 * 365 * 86400
        monkeypatch.setattr(time, "time", lambda: future)
        service = BrainService(tmp_path, bootstrap_owner=owner.identity)
        successor = auth.issue_agent(**common, label="Model B")

        def client(grant):
            return BrainMCPAdapter(
                service,
                auth.authenticate(grant["token"]),
                auth=auth,
                token=grant["token"],
            )

        api = client(successor)
        args = dict(**query, reference=ref)
        with pytest.raises(BrainError):
            auth.authenticate(original["token"])
        with pytest.raises(BrainError):
            api.call_tool(
                "validate_packet", dict(brain_id=brain, packet_id=first["id"])
            )
        ordinary = api.call_tool("build_context", query)
        # Abrupt departure: the replacement can discover verified work without
        # contacting the predecessor, not just resume a prearranged reference.
        assert (
            api.call_tool(
                "prepare_handoff",
                dict(brain_id=brain, packet_id=ordinary["id"], procedure_id=pid),
            )
            == ref
        )
        with pytest.raises(BrainError):
            api.call_tool(
                "begin_handoff_action",
                dict(
                    brain_id=brain,
                    packet_id=ordinary["id"],
                    procedure_id=pid,
                    run_id="not-resumed",
                ),
            )
        limited = auth.issue_agent(
            **common, label="Limited", source_grants={brain: [source["id"]]}
        )
        with pytest.raises(BrainError, match="Resource not found"):
            client(limited).call_tool("resume_handoff", args)
        with pytest.raises(BrainError):
            api.call_tool(
                "resume_handoff", {**args, "reference": {**ref, "brain_id": "other"}}
            )
        resumed = api.call_tool("resume_handoff", args)
        assert resumed["procedure"]["id"] == pid
        assert resumed["procedure"]["citation_ids"]
        assert [c["id"] for c in resumed["claims"]] == ["goal"]
        assert {c["id"] for c in resumed["citations"]} == (
            set(resumed["procedure"]["citation_ids"]) | {cid}
        )
        assert source["id"] in {c["source_id"] for c in resumed["citations"]}
        begin = dict(
            brain_id=brain,
            packet_id=resumed["packet_id"],
            procedure_id=pid,
            run_id="new-job",
        )
        with pytest.raises(BrainError):
            api.call_tool("begin_handoff_action", {**begin, "procedure_id": "0" * 32})
        receipt = api.call_tool("begin_handoff_action", begin)
        assert receipt["procedure_id"] == pid
        ordinary_receipt = api.call_tool(
            "begin_action",
            dict(
                brain_id=brain,
                packet_id=begin["packet_id"],
                run_id=begin["run_id"],
                action=receipt["action"],
            ),
        )
        assert ordinary_receipt["id"] != receipt["id"]
        assert api.call_tool("begin_handoff_action", begin) == receipt
        monkeypatch.setenv("WAVEMIND_BRAIN_TOKEN", successor["token"])
        assert (
            brain_cli(["handoff-find", *common_cli, "--question", query["question"]])
            == 0
        )
        assert json.loads(capsys.readouterr().out)["matches"][0]["reference"] == ref
        ref_file = tmp_path / "handoff.json"
        ref_file.write_text(json.dumps(ref), encoding="utf-8")
        resume_cli = [
            "handoff-resume",
            *common_cli,
            "--reference-file",
            str(ref_file),
            "--question",
            query["question"],
        ]
        assert brain_cli(resume_cli) == 0
        cli_packet = json.loads(capsys.readouterr().out)
        assert cli_packet["procedure"]["id"] == pid
        assert (
            brain_cli(
                [
                    "handoff-begin",
                    *common_cli,
                    "--procedure-id",
                    pid,
                    "--packet-id",
                    cli_packet["packet_id"],
                    "--run-id",
                    "cli-run",
                ]
            )
            == 0
        )
        assert json.loads(capsys.readouterr().out)["procedure_id"] == pid
        reported = api.call_tool(
            "record_outcome",
            dict(
                brain_id=brain,
                receipt_id=receipt["id"],
                outcome=dict(
                    idempotency_key="new",
                    summary="Completed",
                    procedure=["Check orchard"],
                    evidence_citation_ids=[cid],
                ),
            ),
        )
        assert reported["status"] == "unverified"
        service.change_source(
            principal=owner, brain_id=brain, source_id=source["id"], action="revoke"
        )
        for operation, arguments in [
            ("resume_handoff", args),
            ("begin_handoff_action", begin),
        ]:
            with pytest.raises(BrainError):
                api.call_tool(operation, arguments)
        assert original["token"] not in json.dumps(ref)
    finally:
        service.close()
        auth.close()

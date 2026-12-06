"""Contract tests with mocked SDKs and reservation authority; never a comparison."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock, Mock, patch
from uuid import UUID

import pytest

from wavemind import effect_rivals as r


SCOPE = UUID("7f2fecc8-adb8-4578-84cf-90a324e34865")
TEXT = "The development team reviewed the build."
QUESTION = "Who reviewed the build?"


class Authority:
    def __init__(self, profile):
        self.profile = profile
        self.usage = Mock(return_value=r.Usage("ledger:1", 42, 0))
        self.calls = []
        self.rewrite = lambda req: req
        self.closed = False

    @contextmanager
    def reserve(self, request):
        self.calls.append(request)
        try:
            yield r.PilotLease(
                self.rewrite(request), "review:1", SCOPE, self.profile, self.usage
            )
        finally:
            self.closed = True


def run(arm="mem0-oss", authority=None, **kw):
    kwargs = dict(
        case_id="case-a",
        split="development",
        max_inference_tokens=500,
        authority=authority,
    )
    return r.retrieve_rival_evidence(arm, TEXT, QUESTION, **(kwargs | kw))


def test_inspection_is_discovery_only():
    with (
        patch.object(r, "find_spec", side_effect=[None, object(), None]),
        patch.object(r, "import_module", side_effect=AssertionError),
    ):
        data = r.inspect_rivals()
    assert set(data) == {"mem0-oss", "hindsight-self-hosted", "zep-hosted"}
    assert [row["module_discoverable"] for row in data.values()] == [False, True, False]
    assert all(
        row["status"] == "not executed" and row["prerequisites"]
        for row in data.values()
    )


@pytest.mark.parametrize(
    "arm, changes",
    [
        ("mem0-oss", {"split": "test"}),
        ("mem0-oss", {"case_id": ""}),
        ("mem0-oss", {"max_inference_tokens": True}),
        ("mem0-oss", {"max_charge_microusd": 1}),
        ("zep-hosted", {}),
        ("zep-hosted", {"allow_hosted": "yes"}),
        ("unknown", {}),
    ],
)
def test_refuse_before_reservation(arm, changes):
    authority = Authority(None)
    with pytest.raises(r.PilotRefused):
        run(arm, authority, **changes)
    assert not authority.calls


def test_no_implicit_authority_or_client():
    with patch.object(r, "import_module", side_effect=AssertionError):
        with pytest.raises(r.PilotRefused):
            run()


@pytest.mark.parametrize(
    "field", ["case_id", "episode_sha256", "question_sha256", "arm"]
)
def test_cannot_reuse_another_approval(field):
    authority = Authority(None)
    authority.rewrite = lambda req: replace(req, **{field: "different"})
    with patch.object(r, "import_module", side_effect=AssertionError):
        with pytest.raises(r.PilotRefused):
            run(authority=authority)
    assert authority.closed


def test_mem0_native_inference_and_scoped_search():
    authority = Authority(None)
    memory = Mock()
    memory.add.return_value = {"results": []}
    memory.search.return_value = {
        "results": [{"run_id": str(SCOPE), "memory": "SDK evidence"}]
    }
    with patch.object(r, "_mem0_memory") as factory:
        factory.return_value.__enter__.return_value = memory
        assert run(authority=authority) == "SDK evidence"
    memory.add.assert_called_once_with(TEXT, run_id=str(SCOPE), infer=True)
    memory.search.assert_called_once_with(
        QUESTION, filters={"run_id": str(SCOPE)}, top_k=5, rerank=False
    )
    assert TEXT not in repr(authority.calls) and QUESTION not in repr(authority.calls)
    authority.usage.assert_called_once()
    assert authority.closed


def test_hindsight_is_loopback_sync_retain_and_recall_not_reflect():
    authority = Authority(r.HindsightProfile(port=8888))
    sdk = MagicMock()
    client = sdk.Hindsight.return_value.__enter__.return_value
    client.retain.return_value = Obj(
        success=True, bank_id=str(SCOPE), items_count=1, var_async=False
    )
    client.recall.return_value = Obj(results=[Obj(text="a"), Obj(text="b")])
    with patch.object(r, "import_module", return_value=sdk) as imp:
        assert run("hindsight-self-hosted", authority) == "a\nb"
    imp.assert_called_once_with("hindsight_client")
    sdk.Hindsight.assert_called_once_with(
        base_url="http://127.0.0.1:8888", timeout=30.0, max_attempts=1
    )
    client.retain.assert_called_once_with(
        bank_id=str(SCOPE), content=TEXT, retain_async=False
    )
    client.recall.assert_called_once_with(
        bank_id=str(SCOPE), query=QUESTION, budget="low", max_tokens=1024
    )
    client.reflect.assert_not_called()


def test_hindsight_cannot_search_queued_ingest():
    sdk = MagicMock()
    client = sdk.Hindsight.return_value.__enter__.return_value
    client.retain.return_value = Obj(
        success=True, bank_id=str(SCOPE), items_count=1, var_async=True
    )
    with (
        patch.object(r, "import_module", return_value=sdk),
        pytest.raises(r.PilotRefused),
    ):
        run("hindsight-self-hosted", Authority(r.HindsightProfile(8888)))
    client.recall.assert_not_called()


@pytest.mark.parametrize(
    "episode, question",
    [
        ({"text": TEXT, "answer": "gold"}, QUESTION),
        (TEXT, ""),
        ("\u20ac" * 11000, QUESTION),
        (TEXT, "q" * 4097),
    ],
    ids=["structured-data", "blank-question", "episode-byte-limit", "question-limit"],
)
def test_invalid_case_data_never_reaches_reservation(episode, question):
    a = Authority(None)
    with pytest.raises(r.PilotRefused):
        r.retrieve_rival_evidence(
            "mem0-oss",
            episode,
            question,
            case_id="c",
            split="development",
            max_inference_tokens=500,
            authority=a,
        )
    assert not a.calls


def test_zep_v4_waits_for_ingest_and_reads_one_page():
    class Zep:
        pass

    client = Zep()
    client.graph, client.task = Mock(), Mock()
    client.graph.episode.add.return_value = Obj(
        episode=Obj(graph_uuid=str(SCOPE), uuid_="ep"), task=Obj(uuid_="task")
    )
    client.task.get.side_effect = [Obj(status="pending"), Obj(status="succeeded")]
    client.graph.search_edges.return_value = Obj(
        items=[Obj(graph_uuid=str(SCOPE), fact="fact")]
    )
    a = Authority(r.ZepProfile(client))
    with (
        patch.object(r, "import_module", return_value=Obj(Zep=Zep)),
        patch.object(r, "sleep"),
    ):
        assert run("zep-hosted", a, allow_hosted=True, max_charge_microusd=10) == "fact"
        client.task.get.side_effect = None
        for state in ("failed", "partial", "pending"):
            client.task.get.return_value = Obj(status=state)
            with pytest.raises(r.PilotRefused):
                run("zep-hosted", a, allow_hosted=True, max_charge_microusd=10)
    opts = {"max_retries": 0, "timeout_in_seconds": 30}
    client.graph.episode.add.assert_called_with(
        str(SCOPE), data=TEXT, type="text", request_options=opts
    )
    client.graph.search_edges.assert_called_once_with(
        str(SCOPE), query=QUESTION, page_size=5, request_options=opts
    )


@pytest.mark.parametrize(
    "usage",
    [None, ("", 1, 0), ("ledger", True, 0), ("ledger", 501, 0), ("ledger", 0, 1)],
)
def test_unknown_or_excess_usage_never_releases_evidence(usage):
    a = Authority(None)
    a.usage.return_value = r.Usage(*usage) if usage else None
    with patch.object(r, "_mem0_memory") as factory:
        m = factory.return_value.__enter__.return_value
        m.add.return_value = m.search.return_value = {"results": []}
        with pytest.raises(r.PilotRefused):
            run(authority=a)
    assert a.closed


def test_mem0_constructor_never_uses_cloud_defaults(monkeypatch):
    root = Path.cwd() / str(SCOPE)
    a = Authority(r.Mem0Profile(root, 11434, "local-llm", "local-embedding", 768))
    sdk = Mock()
    memory = sdk.Memory.from_config.return_value
    memory.add.return_value = memory.search.return_value = {"results": []}
    monkeypatch.setenv("MEM0_DIR", str(root))
    monkeypatch.setenv("MEM0_TELEMETRY", "false")
    with (
        patch.object(Path, "is_dir", return_value=True),
        patch.object(Path, "resolve", return_value=root),
        patch.object(Path, "iterdir", return_value=iter(())),
        patch.object(r, "import_module", return_value=sdk) as imp,
    ):
        assert run(authority=a) == ""
    imp.assert_called_once_with("mem0")
    config = sdk.Memory.from_config.call_args.args[0]
    for component in ("llm", "embedder"):
        assert config[component]["provider"] == "ollama"
        assert (
            config[component]["config"]["ollama_base_url"] == "http://127.0.0.1:11434"
        )
    assert config["vector_store"]["config"]["path"] == str(root / "qdrant")
    assert config["history_db_path"] == str(root / "history.db")
    memory.close.assert_called_once()


@pytest.mark.parametrize(
    "arm, profile",
    [
        ("mem0-oss", None),
        ("mem0-oss", r.Mem0Profile(Path("."), 11434, "a", "b", 128)),
        ("hindsight-self-hosted", r.HindsightProfile("https://example.invalid")),
        ("hindsight-self-hosted", r.HindsightProfile(False)),
        ("zep-hosted", None),
    ],
)
def test_unsafe_profiles_never_load_sdks(arm, profile):
    with patch.object(r, "import_module", side_effect=AssertionError):
        with pytest.raises(r.PilotRefused):
            run(arm, Authority(profile), allow_hosted=arm == "zep-hosted")


def test_reject_foreign_evidence_and_unconfirmed_ingest():
    a = Authority(None)
    with patch.object(r, "_mem0_memory") as factory:
        m = factory.return_value.__enter__.return_value
        m.add.return_value = None
        with pytest.raises(r.PilotRefused):
            run(authority=a)
        m.search.assert_not_called()
        m.add.return_value = {"results": []}
        m.search.return_value = {
            "results": [{"run_id": "unrelated", "memory": "foreign"}]
        }
        with pytest.raises(r.PilotRefused):
            run(authority=a)


def test_identical_utf8_envelope_without_fabricated_evidence():
    assert r._evidence([]) == ""
    assert r._evidence(["ok"] * 8) == "\n".join(["ok"] * 5)
    assert r._evidence(["x" + "\u20ac" * 2000]) == "x" + "\u20ac" * 1365
    assert r._evidence(["xx" + "\u20ac" * 2000]) == "xx" + "\u20ac" * 1364

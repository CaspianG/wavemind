"""Optional development-pilot SDK adapters. No implicit deployment or authority."""

from __future__ import annotations

import hashlib
import os
import re
import sys
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from time import sleep
from typing import Any, ContextManager, Protocol
from uuid import UUID


_ARMS = {
    "mem0-oss": (
        "mem0ai",
        "mem0",
        "mem0.Memory",
        "Fresh offline worker, embedded Qdrant, SQLite, telemetry off; "
        "preloaded loopback Ollama extraction and embedding models.",
    ),
    "hindsight-self-hosted": (
        "hindsight-client",
        "hindsight_client",
        "hindsight_client.Hindsight",
        "Already-running loopback Hindsight server, fresh bank and isolated "
        "database; metered local extraction, embedding and retrieval.",
    ),
    "zep-hosted": (
        "zep-cloud",
        "zep_cloud",
        "zep_cloud.client.Zep",
        "Authorized Zep v4 project and empty dedicated graph UUID, hosted data approval, "
        "enforceable provider cap and metering including asynchronous extraction.",
    ),
}


def inspect_rivals() -> dict:
    """Local module discovery only, not a successful import or a service/readiness probe."""
    return {
        arm: dict(
            distribution=dist,
            module=module,
            sdk=sdk,
            module_discoverable=find_spec(module) is not None,
            status="not executed",
            prerequisites=[
                prereq,
                "Single-use reviewed development reservation and usage ledger.",
            ],
        )
        for arm, (dist, module, sdk, prereq) in _ARMS.items()
    }


class PilotRefused(RuntimeError):
    """No admissible pilot evidence; no fallback is permitted."""


@dataclass(frozen=True)
class PilotRequest:
    arm: str
    case_id: str
    split: str
    episode_sha256: str
    question_sha256: str
    max_inference_tokens: int
    max_charge_microusd: int


@dataclass(frozen=True)
class Mem0Profile:
    root: Path  # Fresh empty MEM0_DIR, named for the lease UUID.
    port: int
    llm_model: str
    embedding_model: str
    embedding_dims: int


@dataclass(frozen=True)
class HindsightProfile:
    port: int  # Only an uncredentialed, loopback-only self-hosted pilot.


@dataclass(frozen=True)
class ZepProfile:
    client: Any = field(
        repr=False
    )  # Already-authorized Zep v4 client, no key discovery here.


@dataclass(frozen=True)
class Usage:
    ledger_ref: str
    inference_tokens: int
    charge_microusd: int


@dataclass(frozen=True)
class PilotLease:
    approved: PilotRequest
    approval_ref: str
    namespace: UUID
    profile: Mem0Profile | HindsightProfile | ZepProfile
    settle: Callable[[], Usage]


class PilotAuthority(Protocol):
    def reserve(self, request: PilotRequest) -> ContextManager[PilotLease]:
        """Check independent review; enforce caps, unique scope and egress before yielding.

        Persist actual usage on success and failures, including outstanding backend jobs.
        No implementation or permissive default is supplied. See docs/brain/effect-rivals.md.
        """
        ...


def _integer(value: object, minimum: int, maximum: int) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _loopback(port: int) -> str:
    if not _integer(port, 1, 65535):
        raise PilotRefused("expected an explicit loopback port")
    return f"http://127.0.0.1:{port}"


@contextmanager
def _mem0_memory(lease: PilotLease) -> Iterator[Any]:
    profile = lease.profile
    if not isinstance(profile, Mem0Profile):
        raise PilotRefused("an isolated Mem0 OSS profile is required")
    url = _loopback(profile.port)
    if not _integer(profile.embedding_dims, 1, 65536) or not all(
        isinstance(s, str) and re.fullmatch(r"[a-zA-Z0-9._:/-]{1,160}", s)
        for s in (profile.llm_model, profile.embedding_model)
    ):
        raise PilotRefused("explicit preloaded models and embedding dimension required")
    root = profile.root
    if (
        not isinstance(root, Path)
        or not root.is_absolute()
        or root.name != str(lease.namespace)
        or os.environ.get("MEM0_DIR") != str(root)
        or os.environ.get("MEM0_TELEMETRY", "").lower() != "false"
        or "mem0" in sys.modules
        or not root.is_dir()
        or root.resolve() != root
        or any(root.iterdir())
    ):
        raise PilotRefused(
            "Mem0 needs a fresh worker and empty isolated MEM0_DIR with telemetry off"
        )
    memory = import_module("mem0").Memory.from_config(
        {
            "llm": {
                "provider": "ollama",
                "config": {"model": profile.llm_model, "ollama_base_url": url},
            },
            "embedder": {
                "provider": "ollama",
                "config": {
                    "model": profile.embedding_model,
                    "ollama_base_url": url,
                    "embedding_dims": profile.embedding_dims,
                },
            },
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "collection_name": "effect_pilot",
                    "path": str(root / "qdrant"),
                    "embedding_model_dims": profile.embedding_dims,
                },
            },
            "history_db_path": str(root / "history.db"),
        }
    )
    try:
        yield memory
    finally:
        memory.close()


def _evidence(rows: Iterable[str]) -> str:
    # Identical first-five, 4096 UTF-8 byte envelope; no answering model or input fallback.
    selected = []
    for row in rows:
        if not isinstance(row, str) or not row.strip():
            raise PilotRefused("malformed evidence row")
        selected.append(row[:4096])
        if len(selected) == 5:
            break
    return "\n".join(selected).encode("utf-8")[:4096].decode("utf-8", errors="ignore")


def _mem0(lease: PilotLease, text: str, question: str) -> str:
    scope = str(lease.namespace)
    with _mem0_memory(lease) as memory:
        added = memory.add(text, run_id=scope, infer=True)
        if not isinstance(added, dict) or not isinstance(added.get("results"), list):
            raise PilotRefused("unexpected Mem0 add response")
        rows = memory.search(
            question, filters={"run_id": scope}, top_k=5, rerank=False
        )["results"]
        if not isinstance(rows, list) or any(
            row.get("run_id") != scope for row in rows
        ):
            raise PilotRefused("unscoped Mem0 result")
        return _evidence(row["memory"] for row in rows)


def _hindsight(lease: PilotLease, text: str, question: str) -> str:
    if not isinstance(lease.profile, HindsightProfile):
        raise PilotRefused("a loopback Hindsight profile is required")
    url = _loopback(lease.profile.port)
    scope = str(lease.namespace)
    with import_module("hindsight_client").Hindsight(
        base_url=url, timeout=30.0, max_attempts=1
    ) as client:
        retained = client.retain(bank_id=scope, content=text, retain_async=False)
        if (
            retained.success is not True
            or retained.var_async is not False
            or retained.bank_id != scope
            or retained.items_count != 1
        ):
            raise PilotRefused(
                "Hindsight did not confirm synchronous retain in pilot bank"
            )
        recalled = client.recall(
            bank_id=scope, query=question, budget="low", max_tokens=1024
        )
        return _evidence(row.text for row in recalled.results)


def _zep(lease: PilotLease, text: str, question: str) -> str:
    if not isinstance(lease.profile, ZepProfile):
        raise PilotRefused("a metered hosted Zep project is required")
    client = lease.profile.client
    if not isinstance(client, import_module("zep_cloud.client").Zep):
        raise PilotRefused("expected authorized Zep SDK client")
    # Resolve the full v4 surface before the first write; v3 is not a fallback.
    add, status, search = (
        client.graph.episode.add,
        client.task.get,
        client.graph.search_edges,
    )
    scope = str(lease.namespace)
    opts = {"max_retries": 0, "timeout_in_seconds": 30}
    added = add(scope, data=text, type="text", request_options=opts)
    if (
        not added.episode
        or added.episode.graph_uuid != scope
        or not added.task
        or not added.task.uuid_
    ):
        raise PilotRefused(
            "Zep did not acknowledge a trackable episode in the pilot graph"
        )
    for attempt in range(6):
        if attempt:
            sleep(2)
        state = status(added.task.uuid_, request_options=opts).status
        if state == "succeeded":
            break
        if state not in {"pending", "processing"}:
            raise PilotRefused("Zep extraction did not succeed")
    else:
        raise PilotRefused("Zep extraction pending at pilot polling limit")
    rows = search(scope, query=question, page_size=5, request_options=opts).items
    if not isinstance(rows, list) or any(row.graph_uuid != scope for row in rows):
        raise PilotRefused("unscoped Zep result")
    return _evidence(row.fact for row in rows)


def retrieve_rival_evidence(
    arm: str,
    episode_text: str,
    question: str,
    *,
    case_id: str,
    split: str,
    max_inference_tokens: int,
    max_charge_microusd: int = 0,
    allow_hosted: bool = False,
    authority: PilotAuthority | None = None,
) -> str:
    """Ingest one reviewed development episode, then retrieve evidence for its exact question."""
    if authority is None or arm not in _ARMS or split != "development":
        raise PilotRefused(
            "known arm, development split and independent pilot authority required"
        )
    if (
        not isinstance(case_id, str)
        or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", case_id)
        or not _integer(max_inference_tokens, 1, 2**31 - 1)
        or not _integer(max_charge_microusd, 0, 2**31 - 1)
    ):
        raise PilotRefused("invalid case identifier or pilot caps")
    if (
        arm == "zep-hosted"
        and allow_hosted is not True
        or arm != "zep-hosted"
        and (allow_hosted is not False or max_charge_microusd != 0)
    ):
        raise PilotRefused(
            "hosted transfer requires separate opt-in; local arms require zero fees"
        )
    hashes = []
    for value, limit in ((episode_text, 32768), (question, 4096)):
        if type(value) is not str or len(value) > limit or not value.strip():
            raise PilotRefused("expected bounded, nonempty reviewed text")
        encoded = value.encode("utf-8")
        if len(encoded) > limit:
            raise PilotRefused("reviewed text exceeds the byte limit")
        hashes.append(hashlib.sha256(encoded).hexdigest())
    request = PilotRequest(
        arm, case_id, split, *hashes, max_inference_tokens, max_charge_microusd
    )
    with authority.reserve(request) as lease:
        if (
            not isinstance(lease, PilotLease)
            or lease.approved != request
            or not isinstance(lease.approval_ref, str)
            or not lease.approval_ref.strip()
            or not isinstance(lease.namespace, UUID)
            or not lease.namespace.int
            or not callable(lease.settle)
        ):
            raise PilotRefused(
                "missing or mismatched approval, namespace or accounting"
            )
        adapter = {
            "mem0-oss": _mem0,
            "hindsight-self-hosted": _hindsight,
            "zep-hosted": _zep,
        }[arm]
        evidence = adapter(lease, episode_text, question)
        usage = lease.settle()
        if (
            not isinstance(usage, Usage)
            or not isinstance(usage.ledger_ref, str)
            or not usage.ledger_ref.strip()
            or not _integer(usage.inference_tokens, 0, max_inference_tokens)
            or not _integer(usage.charge_microusd, 0, max_charge_microusd)
        ):
            raise PilotRefused(
                "incomplete or over-budget usage ledger; evidence withheld"
            )
        return evidence
    raise PilotRefused("deployment suppressed a pilot failure")

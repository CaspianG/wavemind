from collections import Counter
from dataclasses import is_dataclass, replace
import re

import pytest

from wavemind import effect_pilot_tasks as pilot


def test_fixture_coverage_and_exact_executable_verification():
    cases = pilot.cases()
    assert cases == pilot.cases()
    assert len({c.id for c in cases}) == len({c.question for c in cases}) == 200
    assert Counter(c.domain for c in cases) == dict.fromkeys(
        ["programming", "analytics", "support", "business_process"], 50
    )
    assert set(Counter(c.family for c in cases).values()) == {10}
    for c in cases:
        assert is_dataclass(c) and c.expected not in c.question
        assert pilot.verify(replace(c, expected="wrong"), c.expected)
        assert not pilot.verify(replace(c, expected="wrong"), "wrong")
        for invalid in [None, "", c.expected + "\n", "UNKNOWN", c.expected + "x"]:
            assert not pilot.verify(c, invalid)
    assert not pilot.verify(replace(cases[0], id="missing"), cases[0].expected)


def test_training_split_and_procedure_diversity():
    episodes = pilot._training_corpus()
    dev = pilot.cases()
    assert set(Counter(e.world.family for e in episodes).values()) == {3}
    assert len({e.procedure for e in episodes}) == len({c.family for c in dev}) == 20
    assert (
        len({e.world.id for e in episodes}) == len({e.question for e in episodes}) == 60
    )
    assert {e.world.id for e in episodes}.isdisjoint(c.id for c in dev)
    assert {e.question for e in episodes}.isdisjoint(c.question for c in dev)
    for e in episodes:
        assert pilot._accept(e.world, e.action)
    for family in {c.family for c in dev}:
        assert len({c.expected for c in dev if c.family == family}) == 10
    counts = [
        int(c.expected.split("=")[1]) for c in dev if c.family == "active-accounts"
    ]
    assert set(counts) == {0, 1, 2, 3, 4}
    for family in pilot._SUPPORT.keys() | pilot._BUSINESS.keys():
        answers = [c.expected for c in dev if c.family == family]
        assert len({s.split(":")[0] for s in answers}) == 2
        assert len({s[-1] for s in answers}) >= 3


def test_verifier_rejects_well_formed_near_misses_and_simulator_regression(monkeypatch):
    examples = {c.family: c for c in pilot.cases()}
    for c in examples.values():
        if c.domain == "programming":
            op, _, n = c.expected.partition(":")
            incorrect = f"{op}:{int(n) + 1}"
        elif c.domain == "analytics":
            key, _, x = c.expected.partition("=")
            incorrect = f"{key}={int(x) + 1}"
        else:
            op, _, key = c.expected.partition(":")
            spec = pilot._SPECS[c.family]
            incorrect = f"{spec.no if op == spec.yes else spec.yes}:{key}"
            other = next(
                row[0] for row in pilot._dev_worlds()[c.id].rows if row[0] != key
            )
            assert not pilot.verify(c, f"{op}:{other}")
        assert not pilot.verify(c, incorrect)
    ticket = next(c for c in pilot.cases() if c.expected.startswith("credit:"))
    monkeypatch.setitem(pilot._EFFECTS, "credit", ("credited", 0))
    assert not pilot.verify(
        ticket, ticket.expected
    )  # Credited status without funds is not resolution.


def test_real_arms_share_episode_text_and_only_open_verified_handoffs(
    tmp_path, monkeypatch
):
    from wavemind.brain.service import BrainService

    original = pilot._training_corpus()
    good, bad = original[0].world.family, original[-1].world.family
    episodes = [e for e in original if e.world.family in {good, bad}]
    episodes[-1] = replace(episodes[-1], action="invalid")
    monkeypatch.setattr(pilot, "_training_corpus", lambda: episodes)
    indexed, imported, decisions, opened, recorded = [], [], [], [], []

    def observe(target, name, inspect):
        fn = getattr(target, name)

        def wrapper(*args, **kwargs):
            inspect(*args, **kwargs)
            return fn(*args, **kwargs)

        monkeypatch.setattr(target, name, wrapper)

    observe(pilot, "_rag_index", lambda corpus: indexed.extend(e.text for e in corpus))
    observe(
        BrainService,
        "preview_import",
        lambda self, **k: imported.extend(f["content"].decode() for f in k["files"]),
    )
    observe(
        BrainService,
        "verify_outcome",
        lambda self, **k: decisions.append((k["principal"].kind, k["success"])),
    )
    observe(
        BrainService,
        "record_outcome",
        lambda self, **k: recorded.append(
            (k["principal"].identity, k["outcome"]["idempotency_key"])
        ),
    )
    observe(
        BrainService,
        "resume_handoff",
        lambda self, **k: opened.append((k["principal"].identity, k["question"])),
    )
    cases = pilot.cases()
    heldout = next(c for c in cases if c.family == good)
    failed = next(c for c in cases if c.family == bad)
    # Poison every non-public retrieval signal; keep the question unchanged.
    poisoned = replace(
        heldout, id="canary-id", domain="wrong", family=bad, expected="canary-gold"
    )
    absent = replace(
        heldout, id="absent", question="Unrelated fixture\nNo matching operation."
    )
    result = pilot.build_contexts(tmp_path, [poisoned, failed, absent])
    assert sorted(indexed) == sorted(e.text for e in episodes)
    assert sorted(text for text in imported if text in indexed) == sorted(indexed)
    assert Counter(decisions) == {("human", True): 5, ("human", False): 1}
    assert {key for _, key in recorded} == {e.world.id for e in episodes}
    assert len(opened) >= 1 and (opened[0][0], heldout.question) in opened
    assert {identity for identity, _ in opened}.isdisjoint(p for p, _ in recorded)
    assert not any(
        c.question in s for s in indexed + imported for c in [heldout, failed]
    )
    assert not any("canary" in s for s in indexed + imported)
    assert not list(tmp_path.iterdir())
    arms = result[poisoned.id]
    assert set(arms) == {"none", "rag", "wavemind"} and arms["none"] == ""
    method = next(e.procedure for e in episodes if e.world.family == good)
    assert method in arms["rag"] and method in arms["wavemind"]
    assert heldout.expected not in arms["rag"] + arms["wavemind"]
    assert all(arms["wavemind"] != e.text for e in episodes)
    assert result[failed.id]["rag"] and not result[failed.id]["wavemind"]
    assert not result[absent.id]["wavemind"]

    # A bounded procedure interpreter, not an LLM or an estimate of model uplift.
    # The historical patch itself must not work on the new deployment.
    for arm, context in arms.items():
        step = re.search(r"Use (\w+):N with N from (\w+)\.", context)
        patch = "UNKNOWN"
        if step:
            size = re.search(rf"\b{step[2]}=(\d+)", heldout.question)[1]
            patch = f"{step[1]}:{size}"
        assert pilot.verify(heldout, patch) == (arm != "none")


def test_duplicate_ids_rejected_and_empty_selection_creates_no_state(tmp_path):
    assert pilot.build_contexts(tmp_path, []) == {}
    with pytest.raises(ValueError, match="duplicate"):
        pilot.build_contexts(tmp_path, [pilot.cases()[0]] * 2)
    assert not list(tmp_path.iterdir())

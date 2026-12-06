import copy

import pytest

from wavemind.effect_blind import blind, reconcile
from wavemind.effect_eval import fingerprint


def cells():
    return [
        {
            "case_id": "job1",
            "model": "reader",
            "arm": arm,
            "repeat": 0,
            "rubric_sha256": "1" * 64,
            "observed_state_sha256": state * 64,
        }
        for arm, state in [("none", "a"), ("rag", "b")]
    ]


def test_blind_packets_strip_method_and_bind_observation():
    frozen = cells()
    public, key = blind(frozen, fingerprint(frozen))
    assert len({r["opaque_id"] for r in public}) == 2
    assert all(
        set(r) == {"opaque_id", "rubric_sha256", "observed_state_sha256"}
        for r in public
    )
    grades = [
        dict(r, success=True, reason="state_matched", reviewer_id="reviewer")
        for r in public
    ]
    pin = fingerprint(grades)
    assert reconcile(
        frozen, fingerprint(frozen), key, fingerprint(key), grades, pin
    ) == [
        dict(r, success=True, reason="state_matched", reviewer_id="reviewer")
        for r in frozen
    ]
    for bad in [
        grades[:-1],
        grades + [grades[0]],
        [dict(grades[0], success=1), grades[1]],
        [dict(grades[0], observed_state_sha256="e" * 64), grades[1]],
    ]:
        with pytest.raises(ValueError):
            reconcile(
                frozen,
                fingerprint(frozen),
                key,
                fingerprint(key),
                bad,
                fingerprint(bad),
            )
    altered = copy.deepcopy(key)
    altered["mapping"][0]["opaque_id"] = altered["mapping"][1]["opaque_id"]
    with pytest.raises(ValueError):
        reconcile(
            frozen, fingerprint(frozen), altered, fingerprint(altered), grades, pin
        )
    with pytest.raises(ValueError):
        reconcile(frozen, fingerprint(frozen), key, fingerprint(key), grades, "e" * 64)


@pytest.mark.parametrize(
    "bad",
    [
        lambda r: r + r[:1],
        lambda r: [dict(r[0], method_hint="private"), r[1]],
        lambda r: [dict(r[0], observed_state_sha256="../path"), r[1]],
        lambda r: [dict(r[0], rubric_sha256="b" * 64), r[1]],
    ],
)
def test_blind_refuses_duplicate_cell_unexpected_metadata_or_unpinned_input(bad):
    rows = bad(cells())
    with pytest.raises(ValueError):
        blind(rows, fingerprint(rows))
    with pytest.raises(ValueError):
        blind(cells(), "0" * 64)

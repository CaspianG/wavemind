"""Custodian-side blinding of references to scored states, not of raw prose."""

import re
import secrets

from .effect_eval import fingerprint


_CELL = {"case_id", "model", "arm", "repeat", "rubric_sha256", "observed_state_sha256"}
_PACKET = {"opaque_id", "rubric_sha256", "observed_state_sha256"}
_GRADE = {"success", "reason", "reviewer_id"}


def _check(condition):
    if not condition:
        raise ValueError("Invalid or unbound blind-evaluation material")


def _match(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value)


def _validated(rows, pin):
    _check(isinstance(rows, list) and rows and fingerprint(rows) == pin)
    identities = set()
    rubrics = {}
    for r in rows:
        _check(isinstance(r, dict) and set(r) == _CELL)
        _check(
            all(
                _match(r"[a-zA-Z0-9._:/-]{1,160}", r[k])
                for k in ("case_id", "arm", "model")
            )
        )
        _check(type(r["repeat"]) is int and r["repeat"] >= 0)
        _check(
            all(
                _match(r"[a-f0-9]{64}", r[k])
                for k in ("rubric_sha256", "observed_state_sha256")
            )
        )
        identity = (r["case_id"], r["arm"], r["model"], r["repeat"])
        _check(
            rubrics.setdefault(r["case_id"], r["rubric_sha256"]) == r["rubric_sha256"]
        )
        _check(identity not in identities)
        identities.add(identity)


def _packet(row, opaque_id):
    return {
        "opaque_id": opaque_id,
        "rubric_sha256": row["rubric_sha256"],
        "observed_state_sha256": row["observed_state_sha256"],
    }


def blind(rows, inventory_pin):
    """Return shuffled public packet references and a SEPARATE private allocation key."""
    _validated(rows, inventory_pin)
    ids = set()
    while len(ids) < len(rows):
        ids.add(secrets.token_hex(16))
    opaque = list(ids)
    secrets.SystemRandom().shuffle(opaque)
    mapping = [
        {"opaque_id": oid, "cell_sha256": fingerprint(r)}
        for oid, r in zip(opaque, rows)
    ]
    public = [_packet(row, oid) for row, oid in zip(rows, opaque)]
    secrets.SystemRandom().shuffle(public)
    return public, {"inventory_sha256": inventory_pin, "mapping": mapping}


def reconcile(rows, inventory_pin, key, key_pin, grades, grades_pin):
    """After grade freeze, require a bijection. Never infer a score for a missing grade."""
    _validated(rows, inventory_pin)
    _check(
        isinstance(key, dict)
        and set(key) == {"inventory_sha256", "mapping"}
        and key["inventory_sha256"] == inventory_pin
        and fingerprint(key) == key_pin
    )
    _check(isinstance(grades, list) and fingerprint(grades) == grades_pin)
    mapping = key["mapping"]
    _check(isinstance(mapping, list) and len(mapping) == len(rows) == len(grades))
    for link in mapping:
        _check(
            isinstance(link, dict)
            and set(link) == {"opaque_id", "cell_sha256"}
            and _match(r"[a-f0-9]{32}", link["opaque_id"])
            and _match(r"[a-f0-9]{64}", link["cell_sha256"])
        )
    reverse = {link["cell_sha256"]: link["opaque_id"] for link in mapping}
    _check(
        len(set(reverse.values())) == len(rows)
        and set(reverse) == {fingerprint(r) for r in rows}
    )
    indexed = {}
    for g in grades:
        _check(
            isinstance(g, dict)
            and set(g) == _PACKET | _GRADE
            and type(g["success"]) is bool
            and _match(r"[a-f0-9]{32}", g["opaque_id"])
            and all(
                _match(r"[a-zA-Z0-9._-]{1,128}", g[k])
                for k in ("reviewer_id", "reason")
            )
        )
        indexed[g["opaque_id"]] = g
    _check(set(indexed) == set(reverse.values()))
    result = []
    for row in rows:
        oid = reverse[fingerprint(row)]
        grade = indexed[oid]
        _check(_packet(row, oid) == {k: grade[k] for k in _PACKET})
        result.append(dict(row, **{k: grade[k] for k in sorted(_GRADE)}))
    return result

"""Offline D3 preflight contracts. No live tenant, identity, network or disk probes."""

import hashlib
import importlib.util
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1] / "deploy" / "brain-team"
SPEC = importlib.util.spec_from_file_location(
    "brain_team_profile", ROOT / "preflight.py"
)
p = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(p)
NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def profile():
    return json.loads((ROOT / "profile.example.json").read_bytes())


def receipt(profile):
    probes = p.plan(profile)
    return {
        "schema": "brain-team.probes.v1",
        "profile_sha256": "f" * 64,
        "discovery_sha256": "d" * 64,
        "reviewer": profile["reviewer"],
        "observed_from": "2030-01-01T10:00:00Z",
        "issued_at": "2030-01-01T11:00:00Z",
        "expires_at": "2030-01-02T10:00:00Z",
        "cert_not_before": "2029-12-01T00:00:00Z",
        "cert_not_after": "2030-02-01T00:00:00Z",
        "probes": {
            name: {
                "observation": value,
                "transcript_sha256": hashlib.sha256(name.encode()).hexdigest(),
                "observed_at": "2030-01-01T10:30:00Z",
            }
            for name, value in probes.items()
        },
    }


def test_complete_offline_receipt_never_grants_launch(profile):
    data = receipt(profile)
    p.verify_evidence(profile, "f" * 64, data, NOW)
    assert p.report("matched", "not_checked")["activation"] == "blocked"
    assert p.report("matched", "matched")["activation"] == "blocked"


@pytest.mark.parametrize(
    "field, value",
    [
        ("origin", "http://brain.example.invalid"),
        ("origin", "https://a@brain.example.invalid"),
        ("origin", "https://127.0.0.1"),
        ("origin", "https://brain.example.invalid/%2f"),
        ("issuer", "https://brain.example.invalid/idp"),
        ("issuer", "https://idp.example.invalid/../realm"),
        ("redirect_uri", "https://other.example.invalid/oidc/callback"),
        ("jwks_uri", "https://other.example.invalid/certs"),
        ("node_ipv4", "0.0.0.0"),
        ("probe_ipv4", "10.44.0.10"),
        ("foreign_brain", "brain-development-a"),
        ("tenant", "../engineering"),
        ("release_sha256", "latest"),
        ("trust_forwarded_identity", True),
    ],
)
def test_bad_candidate_denied(profile, field, value):
    profile[field] = value
    with pytest.raises(p.Refused):
        p.plan(profile)


def test_backup_must_be_separate_and_tenant_bound(profile):
    profile["backup"]["luks_uuid"] = profile["data"]["luks_uuid"]
    with pytest.raises(p.Refused):
        p.plan(profile)
    profile["backup"]["luks_uuid"] = "94d15a41-9b07-4bb1-b295-6189e6158b5a"
    profile["data"]["mount"] = "/srv/wavemind/other/state"
    with pytest.raises(p.Refused):
        p.plan(profile)


@pytest.mark.parametrize(
    "field, value",
    [
        ("expires_at", "2030-01-01T12:00:00Z"),
        ("expires_at", "2030-01-03T11:00:00Z"),
        ("issued_at", "2030-01-01T12:00:01Z"),
        ("observed_from", "2029-12-29T11:00:00Z"),
        ("cert_not_after", "2030-01-01T11:59:59Z"),
        ("cert_not_before", "2030-01-01T12:00:00Z"),
        ("reviewer", "other"),
        ("profile_sha256", "e" * 64),
    ],
)
def test_replayed_or_mismatched_review(profile, field, value):
    data = receipt(profile)
    data[field] = value
    with pytest.raises(p.Refused):
        p.verify_evidence(profile, "f" * 64, data, NOW)


def test_every_probe_binds_complete_observation_and_capture_time(profile):
    original = receipt(profile)
    for name in original["probes"]:
        for field, value in (
            ("observation", True),
            ("transcript_sha256", ""),
            ("observed_at", "2030-01-01T09:59:59Z"),
        ):
            data = deepcopy(original)
            data["probes"][name][field] = value
            with pytest.raises(p.Refused):
                p.verify_evidence(profile, "f" * 64, data, NOW)
        data = deepcopy(original)
        del data["probes"][name]
        with pytest.raises(p.Refused):
            p.verify_evidence(profile, "f" * 64, data, NOW)


def test_host_storage_checks_kernel_dm_identity_and_actual_mount(profile):
    def line(dev, mount):
        return f"1 0 {dev} / {mount} rw,nosuid,nodev,noexec - ext4 /dev/dm-3 rw"

    mounts = "\n".join(
        line(dev, profile[k]["mount"])
        for dev, k in [("253:3", "data"), ("253:4", "backup")]
    )
    ids = {
        dev: "CRYPT-LUKS2-" + profile[k]["luks_uuid"].replace("-", "") + "-wm"
        for dev, k in [("253:3", "data"), ("253:4", "backup")]
    }
    p.verify_mounts(profile, mounts, ids.__getitem__)
    p.verify_mounts(profile, mounts.replace("rw,nosuid", "ro,nosuid"), ids.__getitem__)
    for bad in (
        mounts.replace("253:4", "253:3"),
        mounts.replace("noexec", "exec"),
        mounts.replace("/dev/dm-3 rw", "/dev/dm-3 ro"),
        mounts.replace(" / ", " /subdir "),
        mounts + "\n" + mounts,
        mounts + "\n" + line("8:1", profile["data"]["mount"] + "/unprotected"),
    ):
        with pytest.raises(p.Refused):
            p.verify_mounts(profile, bad, ids.__getitem__)
    with pytest.raises(p.Refused):
        p.verify_mounts(profile, mounts, lambda _: "CRYPT-PLAIN-foreign")


def test_unit_confines_preflight_and_has_no_service_activation():
    unit = (ROOT / "wavemind-brain-team-preflight.service").read_text()
    for required in (
        "PrivateNetwork=yes",
        "IPAddressDeny=any",
        "SystemCallFilter=~@network-io",
        "CapabilityBoundingSet=\n",
        "--check-host-storage",
    ):
        assert required in unit
    assert unit.count("ExecStart=") == 1
    assert not any(
        term in unit for term in ("[Install]", "ExecStartPost=", "uvicorn", " serve ")
    )


def test_complete_candidate_cli_is_still_nonzero(profile, monkeypatch, capsys):
    profile = json.loads(
        json.dumps(profile).replace("example.invalid", "staging.company.net")
    )
    data = receipt(profile)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    discovery = {
        k: profile[k]
        for k in ("issuer", "authorization_endpoint", "token_endpoint", "jwks_uri")
    }
    discovery.update(
        response_types_supported=["code"],
        code_challenge_methods_supported=["S256"],
        id_token_signing_alg_values_supported=["RS256"],
    )
    inputs = {
        "profile.json": (profile, "f" * 64),
        "probes.json": (data, "e" * 64),
        "brain-team-pins.json": (
            {"evidence_sha256": "e" * 64, "profile_sha256": "f" * 64},
            "",
        ),
        "oidc-discovery.json": (discovery, "d" * 64),
    }
    args = [
        "--profile",
        "profile.json",
        "--evidence",
        "probes.json",
        "--pins",
        "review/brain-team-pins.json",
    ]
    monkeypatch.setattr(p, "datetime", Clock)
    monkeypatch.setattr(p, "read_public", lambda path, _: inputs[path.name])
    monkeypatch.setattr(p, "read_bytes", lambda *_: p.gateway_config(profile).encode())
    assert p.main(args) == 3
    assert json.loads(capsys.readouterr().out) == p.report("matched", "not_checked")
    for k in (
        "issuer",
        "authorization_endpoint",
        "token_endpoint",
        "jwks_uri",
        "response_types_supported",
        "code_challenge_methods_supported",
        "id_token_signing_alg_values_supported",
    ):
        with monkeypatch.context() as m:
            m.setitem(discovery, k, "different")
            assert p.main(args) == 2
    with monkeypatch.context() as m:
        m.setattr(p, "read_bytes", lambda *_: b"http { }")
        assert p.main(args) == 2
    with monkeypatch.context() as m:
        m.setitem(inputs["brain-team-pins.json"][0], "evidence_sha256", "0" * 64)
        assert p.main(args) == 2
    assert p.main([*args[:-1], "brain-team-pins.json"]) == 2


def test_inspection_is_not_admission(profile, capsys):
    assert p.main(["--profile", str(ROOT / "profile.example.json"), "--plan"]) == 3
    output = json.loads(capsys.readouterr().out)
    assert output["operator_evidence"] == "not_checked"
    assert output["activation"] == "blocked"
    assert "proxy_pass" not in output["deny_only_nginx"]
    assert "listen 443 ssl;" in output["deny_only_nginx"]
    assert output["required_observations"] == p.plan(profile)
    assert p.main(["--profile", str(ROOT / "profile.example.json")]) == 2


def test_ambiguous_evidence_is_rejected():
    with pytest.raises(p.Refused):
        json.loads(
            '{"http_status":403,"http_status":200}', object_pairs_hook=p.json_object
        )


def test_firewall_reference_is_additive_ipv4_and_ipv6_quarantine(profile):
    raw = (ROOT / "d1-quarantine.nft").read_bytes()
    rules = "\n".join(
        line for line in raw.decode().splitlines() if not line.startswith("#")
    )
    assert "table inet wavemind_d3_quarantine" in rules
    assert 'iifname != "lo" tcp dport { 80, 8000 } reject with tcp reset' in rules
    assert "hook forward" in rules and rules.count("reject with tcp reset") == 2
    assert not any(term in rules for term in ("flush", "accept", "dnat", "redirect"))
    assert (
        p.plan(profile)["host_quarantine"]["installed_rules_sha256"]
        == hashlib.sha256(raw).hexdigest()
    )

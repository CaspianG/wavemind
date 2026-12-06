"""D3 reference preflight. Reads public metadata; never starts or connects to a service."""

import argparse
import hashlib
import ipaddress
import json
import os
import re
import stat
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID


class Refused(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def fields(obj, names, context):
    require(
        type(obj) is dict and obj.keys() == set(names.split()), context + ": fields"
    )


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sha(value):
    return matches("[0-9a-f]{64}", value)


def https(value, origin=False):
    # Deliberately narrow: DNS names, port 443, no userinfo, encoding, query or fragment.
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    pattern = rf"https://(?:{label}\.)+[a-z]{{2,63}}"
    if not origin:
        pattern += r"(?:/[a-zA-Z0-9._~-]+)*"
    require(matches(pattern, value) and len(value) <= 512, "noncanonical HTTPS URL")
    parsed = urlsplit(value)
    require(
        not parsed.hostname.endswith((".localhost", ".local"))
        and not any(s in (".", "..") for s in parsed.path.split("/")),
        "unsafe host or path",
    )
    return parsed


def validate_profile(p):
    fields(
        p,
        "schema deployment reviewer probe_nonce release_sha256 tenant member_brain foreign_brain "
        "origin certificate_sha256 issuer authorization_endpoint token_endpoint jwks_uri "
        "client_id redirect_uri node_ipv4 probe_ipv4 data backup restore_canary_sha256",
        "profile",
    )
    require(p["schema"] == "brain-team.profile.v1", "profile schema")
    require(matches("[0-9a-f]{32}", p["probe_nonce"]), "review nonce")
    for k in ("release_sha256", "certificate_sha256", "restore_canary_sha256"):
        require(sha(p[k]), k)
    for k in ("deployment", "reviewer", "member_brain", "foreign_brain", "client_id"):
        require(matches(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}", p[k]), k)
    require(matches("[a-z][a-z0-9-]{0,39}", p["tenant"]), "tenant slug")
    require(p["member_brain"] != p["foreign_brain"], "distinct Brain controls required")
    origin = https(p["origin"], origin=True)
    issuer = https(p["issuer"])
    require(origin.hostname != issuer.hostname, "issuer must be independent of gateway")
    require(p["redirect_uri"] == p["origin"] + "/oidc/callback", "redirect mismatch")
    endpoints = [p[k] for k in ("authorization_endpoint", "token_endpoint", "jwks_uri")]
    for url in endpoints:
        endpoint = https(url)
        require(
            endpoint.hostname == issuer.hostname and endpoint.path,
            "unexpected IdP endpoint",
        )
    require(len(set(endpoints + [p["issuer"]])) == 4, "overlapping IdP endpoints")
    nets = tuple(
        map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    )
    for k in ("node_ipv4", "probe_ipv4"):
        require(isinstance(p[k], str), k)
        try:
            address = ipaddress.IPv4Address(p[k])
        except ValueError:
            raise Refused(k) from None
        require(
            any(address in net for net in nets), "expected private staging IPv4 address"
        )
    require(p["probe_ipv4"] != p["node_ipv4"], "independent network vantage required")
    for k, mount in (
        ("data", f"/srv/wavemind/{p['tenant']}/state"),
        ("backup", f"/srv/wavemind-backups/{p['tenant']}"),
    ):
        fields(p[k], "mount luks_uuid", k)
        require(p[k]["mount"] == mount, k + ": tenant mount mismatch")
        val = p[k]["luks_uuid"]
        require(
            matches("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", val)
            and UUID(val).int != 0,
            k + ": invalid LUKS UUID",
        )
    require(
        p["data"]["luks_uuid"] != p["backup"]["luks_uuid"],
        "separate encrypted volumes required",
    )


def gateway_config(p):
    """Render a complete deny-only reference config as text, never install or run it."""
    validate_profile(p)
    host = urlsplit(p["origin"]).hostname
    tls = "/etc/wavemind-tls/" + p["tenant"]
    return f"""events {{}}
http {{
    access_log off;
    ssl_protocols TLSv1.3;
    server {{
        listen 443 ssl default_server;
        server_name _;
        ssl_reject_handshake on;
        return 403;
    }}
    server {{
        listen 443 ssl;
        server_name {host};
        ssl_certificate {tls}/fullchain.pem;
        ssl_certificate_key {tls}/server.key;
        return 403;
    }}
}}
"""


def plan(p):
    """Exact normalized public observations to collect, not completed probe results."""
    config = gateway_config(p)
    edge = p["origin"]
    outside = p["probe_ipv4"]
    loop = "http://127.0.0.1:8000/brain/api/"
    probes = {
        "host_quarantine": {
            "node": p["node_ipv4"],
            "table": "inet wavemind_d3_quarantine",
            "installed_rules_sha256": digest(
                Path(__file__).with_name("d1-quarantine.nft").read_bytes()
            ),
            "input_non_loopback": "tcp/80,8000 reject-reset",
            "forward": "tcp/80,8000 reject-reset",
        },
        "gateway_config": {
            "deployment": p["deployment"],
            "config_sha256": digest(config.encode()),
            "active_upstreams": [],
            "public_listeners": ["tcp4:443/tls"],
        },
        "tls": {
            "url": edge,
            "sni": urlsplit(edge).hostname,
            "protocol": "TLSv1.3",
            "leaf_der_sha256": p["certificate_sha256"],
            "chain_and_hostname": "verified",
            "source": outside,
        },
        "http_closed": {
            "source": outside,
            "target": p["node_ipv4"] + ":80",
            "tcp": "ECONNREFUSED",
        },
        "d1_closed": {
            "source": outside,
            "target": p["node_ipv4"] + ":8000",
            "tcp": "ECONNREFUSED",
        },
        "d1_listener": {
            "release_sha256": p["release_sha256"],
            "tcp_listeners": ["127.0.0.1:8000"],
            "published_ports": [],
            "proxy_headers": "disabled",
        },
        "edge_denies": {
            "method": "GET",
            "url": edge + "/brain/api/brains",
            "source": outside,
            "client_identity_header": "X-Forwarded-User",
            "http_status": 403,
            "upstream_connections": [],
        },
        "oidc_discovery": {
            "url": p["issuer"] + "/.well-known/openid-configuration",
            "issuer": p["issuer"],
            "authorization_endpoint": p["authorization_endpoint"],
            "token_endpoint": p["token_endpoint"],
            "jwks_uri": p["jwks_uri"],
            "required_supported_values": [
                "response_type:code",
                "pkce:S256",
                "id_token_alg:RS256",
            ],
        },
        "oidc_registration": {
            "issuer": p["issuer"],
            "client_id": p["client_id"],
            "redirect_uris": [p["redirect_uri"]],
            "grant_types": ["authorization_code"],
        },
        "restore_canary": {
            "backup_luks_uuid": p["backup"]["luks_uuid"],
            "tenant": p["tenant"],
            "destination": "disposable-offline-restore",
            "readback_sha256": p["restore_canary_sha256"],
        },
    }
    for k in ("data", "backup"):
        probes[k + "_mount"] = {
            **p[k],
            "mapping": "CRYPT-LUKS2",
            "filesystem": "ext4",
            "required_mount_options": ["rw", "nodev", "nosuid", "noexec"],
        }
    for k in ("origin", "issuer"):
        host = urlsplit(p[k]).hostname
        probes[k + "_dns_control"] = {
            "rrname": "_wm-d3-check." + host,
            "rrtype": "TXT",
            "rdata": "wm-d3:"
            + digest((p["deployment"] + "|" + host + "|" + p["probe_nonce"]).encode()),
        }
    for k, brain, credential, status in (
        ("member_read", "member_brain", "member-canary", 200),
        ("foreign_read", "foreign_brain", "same-member-canary", 404),
        ("revoked_read", "member_brain", "same-canary-after-revocation", 401),
        (
            "header_only",
            "member_brain",
            "X-Forwarded-User-without-Brain-credential",
            401,
        ),
    ):
        probes[k] = {
            "method": "GET",
            "url": loop + p[brain] + "/sources",
            "tenant": p["tenant"],
            "credential_state": credential,
            "http_status": status,
        }
    return probes


def utc(value):
    require(
        matches(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value), "UTC timestamp required"
    )
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        raise Refused("invalid timestamp") from None


def verify_evidence(profile, profile_sha256, evidence, now):
    expected = plan(profile)
    fields(
        evidence,
        "schema profile_sha256 discovery_sha256 reviewer observed_from issued_at expires_at "
        "cert_not_before cert_not_after probes",
        "receipt",
    )
    require(
        evidence["schema"] == "brain-team.probes.v1"
        and sha(profile_sha256)
        and evidence["profile_sha256"] == profile_sha256
        and evidence["reviewer"] == profile["reviewer"]
        and sha(evidence["discovery_sha256"]),
        "receipt binding",
    )
    start, issued, expiry = (
        utc(evidence[k]) for k in ("observed_from", "issued_at", "expires_at")
    )
    require(
        start <= issued <= now < expiry <= start + timedelta(hours=24),
        "stale or future receipt",
    )
    require(
        utc(evidence["cert_not_before"]) <= start
        and expiry <= utc(evidence["cert_not_after"]),
        "certificate does not cover observation and review window",
    )
    probes = evidence["probes"]
    require(
        isinstance(probes, dict) and probes.keys() == expected.keys(),
        "missing or extra probe",
    )
    times = {}
    for name, observation in expected.items():
        row = probes[name]
        fields(row, "observation observed_at transcript_sha256", name)
        times[name] = utc(row["observed_at"])
        require(
            start <= times[name] <= issued and sha(row["transcript_sha256"]),
            name + ": capture",
        )
        require(row["observation"] == observation, name + ": observation mismatch")
    require(
        max(times["member_read"], times["foreign_read"]) <= times["revoked_read"],
        "revocation probe order",
    )


def verify_mounts(p, mountinfo, read_dm_uuid):
    """Require direct whole-filesystem mounts of distinct active LUKS2 mappings; no submounts."""
    validate_profile(p)
    rows = []
    for line in mountinfo.splitlines():
        left, sep, right = line.partition(" - ")
        a, b = left.split(), right.split()
        require(sep and len(a) >= 6 and len(b) >= 3, "malformed kernel mountinfo")
        rows.append(
            (a[2], a[3], a[4], set(a[5].split(",")), b[0], set(b[2].split(",")))
        )
    devices = {}
    for k in ("data", "backup"):
        mount = p[k]["mount"]
        found = [row for row in rows if row[2] == mount]
        require(
            len(found) == 1 and not any(r[2].startswith(mount + "/") for r in rows),
            k + ": missing, shadowed or nested mount",
        )
        dev, root, _, flags, fs, superflags = found[0]
        # ProtectSystem=strict may project this mount read-only in the verifier.
        # Require the backing filesystem to be writable and the runtime rw probe separately.
        require(
            matches(r"[0-9]+:[0-9]+", dev)
            and root == "/"
            and fs == "ext4"
            and len(flags & {"rw", "ro"}) == 1
            and "rw" in superflags
            and {"nodev", "nosuid", "noexec"} <= flags,
            k + ": mount policy",
        )
        require(sum(row[0] == dev for row in rows) == 1, k + ": aliased block device")
        prefix = "CRYPT-LUKS2-" + UUID(p[k]["luks_uuid"]).hex + "-"
        require(read_dm_uuid(dev).startswith(prefix), k + ": LUKS2 mapping mismatch")
        devices[mount] = dev
    return devices


def check_host_storage(p):
    require(sys.platform.startswith("linux"), "Linux host mount namespace required")
    info = Path("/proc/self/mountinfo").read_text(encoding="utf-8")
    devices = verify_mounts(
        p,
        info,
        lambda dev: (
            (Path("/sys/dev/block") / dev / "dm" / "uuid")
            .read_text(encoding="ascii")
            .strip()
        ),
    )
    for name, dev in devices.items():
        mount = Path(name)
        st = mount.stat()
        require(
            stat.S_ISDIR(st.st_mode)
            and mount.resolve(strict=True) == mount
            and f"{os.major(st.st_dev)}:{os.minor(st.st_dev)}" == dev,
            "visible mount mismatch",
        )


def json_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON field")
    return result


def read_bytes(path, names):
    require(
        path.name in names and not path.is_symlink() and path.is_file(),
        "expected regular public input file",
    )
    with path.open("rb") as stream:
        raw = stream.read(131073)
    require(len(raw) <= 131072, "public input file too large")
    return raw


def read_public(path, names):
    raw = read_bytes(path, names)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=json_object), digest(raw)


def check_gateway_and_discovery(p, directory, evidence):
    config = read_bytes(directory / "gateway.conf", {"gateway.conf"})
    require(
        config == gateway_config(p).encode(),
        "gateway config differs from deny-only reference",
    )
    meta, h = read_public(directory / "oidc-discovery.json", {"oidc-discovery.json"})
    require(
        h == evidence["discovery_sha256"] and isinstance(meta, dict),
        "discovery document pin",
    )
    for k in ("issuer", "authorization_endpoint", "token_endpoint", "jwks_uri"):
        require(meta.get(k) == p[k], "discovery mismatch: " + k)
    for key, value in (
        ("response_types_supported", "code"),
        ("code_challenge_methods_supported", "S256"),
        ("id_token_signing_alg_values_supported", "RS256"),
    ):
        require(
            isinstance(meta.get(key), list) and value in meta[key],
            "unsupported OIDC capability: " + key,
        )


def check_operator_paths(args):
    require(sys.platform.startswith("linux"), "Linux host required")
    for path, target in (
        (args.profile, "/etc/wavemind/brain-team/profile.json"),
        (args.evidence, "/etc/wavemind/brain-team/probes.json"),
        (args.pins, "/etc/wavemind-review/brain-team-pins.json"),
        (
            args.profile.with_name("gateway.conf"),
            "/etc/wavemind/brain-team/gateway.conf",
        ),
        (
            args.profile.with_name("oidc-discovery.json"),
            "/etc/wavemind/brain-team/oidc-discovery.json",
        ),
    ):
        require(
            path == Path(target) and path.resolve(strict=True) == path,
            "untrusted operator path",
        )
        for component in (path, *path.parents):
            st = component.stat()
            require(
                st.st_uid == 0 and st.st_mode & 0o022 == 0,
                "operator input not root-controlled",
            )


def report(evidence, storage):
    return {
        "activation": "blocked",
        "operator_evidence": evidence,
        "local_storage": storage,
        "blocker": "D1 has no external-origin secure session or OIDC subject binding to live Brain auth.",
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--profile", type=Path, required=True)
    cli.add_argument(
        "--plan", action="store_true", help="print required observations, not evidence"
    )
    cli.add_argument("--evidence", type=Path)
    cli.add_argument("--pins", type=Path)
    cli.add_argument("--check-host-storage", action="store_true")
    args = cli.parse_args(argv)
    try:
        if args.check_host_storage:
            check_operator_paths(args)
        profile, profile_hash = read_public(
            args.profile, {"profile.json", "profile.example.json"}
        )
        expected = plan(profile)
        if args.plan:
            require(
                not (args.evidence or args.pins or args.check_host_storage),
                "plan is inspection only",
            )
            print(
                json.dumps(
                    {
                        **report("not_checked", "not_checked"),
                        "profile_sha256": profile_hash,
                        "required_observations": expected,
                        "deny_only_nginx": gateway_config(profile),
                    },
                    indent=2,
                )
            )
            return 3
        require(
            args.pins and args.evidence,
            "independent digest pins and probe receipt required",
        )
        require(
            args.pins.parent.resolve()
            not in (args.profile.parent.resolve(), args.evidence.parent.resolve()),
            "review pins must be delivered separately",
        )
        pins, _ = read_public(args.pins, {"brain-team-pins.json"})
        fields(pins, "profile_sha256 evidence_sha256", "independent pins")
        require(
            pins["profile_sha256"] == profile_hash and sha(pins["evidence_sha256"]),
            "profile pin mismatch",
        )
        data, evidence_hash = read_public(args.evidence, {"probes.json"})
        require(pins["evidence_sha256"] == evidence_hash, "evidence pin mismatch")
        verify_evidence(profile, profile_hash, data, datetime.now(timezone.utc))
        check_gateway_and_discovery(profile, args.profile.parent, data)
        require(
            all(
                not urlsplit(profile[k]).hostname.endswith(
                    (".invalid", ".example", ".test")
                )
                for k in ("origin", "issuer")
            ),
            "example DNS names are not deployment inventory",
        )
        if args.check_host_storage:
            check_host_storage(profile)
        print(
            json.dumps(
                report(
                    "matched", "matched" if args.check_host_storage else "not_checked"
                )
            )
        )
        return 3
    except (OSError, ValueError, RecursionError) as exc:
        print(
            json.dumps(
                {
                    **report("not_admitted", "not_admitted"),
                    "error": str(exc)
                    if isinstance(exc, Refused)
                    else "unreadable or invalid public evidence",
                }
            )
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

# D3 team deployment: quarantine and preflight

**Team activation is blocked, even with a complete preflight.** This reference
lets an operator stage a deny-only TLS endpoint and review a specific tenant,
identity-provider registration and encrypted storage layout. It does not publish
D1, perform SSO, start a service, collect probes, or certify an installation.

## Why there is no upstream

[D1 serve](../../wavemind/brain/cli.py) requires a local owner to start it,
binds loopback, restricts the allowed Host to that listener, and disables
proxy headers. The [HTTP boundary](../../wavemind/brain/http.py) checks raw Host
and same-origin scheme before dispatch. The browser cookie is HttpOnly and
SameSite=Strict, scoped to `/brain`, but is not issued with Secure. The
[authentication path](../../wavemind/brain/auth.py) resolves a Brain bearer
credential or session; [authorization](../../wavemind/brain/access.py) checks
current membership, grants and source rights. There is no OIDC subject binding.

Do not rewrite Host/Origin to impersonate loopback, forward a shared owner
credential, translate a forwarded email or group into a principal, or publish
port 8000. A TLS proxy or successful IdP login alone would not preserve these
boundaries. The reference gateway returns **403 for every request**, including
the OIDC callback. It has no upstream, static data route or HTTP listener.

## Inspect a candidate

The [verifier](../../deploy/brain-team/preflight.py) uses only the Python
standard library. Run from the repository root, offline:

```console
python -I -B deploy/brain-team/preflight.py --profile deploy/brain-team/profile.example.json --plan
```

Exit **3** means blocked, not launch-ready. The output contains
`required_observations` (a collection plan, **not evidence**), the byte-level
profile digest and `deny_only_nginx` (a complete, LF-terminated standalone
configuration for a dedicated staging gateway). The tool never installs,
reloads, contacts or parses private files referenced by nginx. Do not apply
this configuration to an existing production proxy.

The separate [nftables quarantine](../../deploy/brain-team/d1-quarantine.nft)
is an additive inet table for the dedicated staging host: reject non-loopback
TCP/80 and TCP/8000 on input, and reject both ports on forwarding, including
forwarded container traffic. It covers IPv4 and IPv6, adds no allow or NAT
rule and does not flush existing rules. The verifier never applies it.
The operator must review the dedicated host's **effective** chains and record
the installed source digest and observed rule behavior; a source file alone
is not an active firewall. Other ports and other host services are out of scope.

Replace the example with operator-reviewed `profile.json`: a release/artifact
SHA-256, deployment, independent reviewer, fresh 128-bit probe nonce, tenant
slug, member and genuinely existing foreign control Brain IDs, two distinct
private staging node/probe IPv4 addresses, DNS names, certificate fingerprint,
IdP metadata/client registration, encrypted volume IDs and restore-canary
digest. Example DNS names are deliberately ineligible for evidence review.
This narrow profile uses IPv4, HTTPS/443, dedicated origin and IdP hosts, and
explicit IdP endpoints on the issuer's host. Use a new review for each release,
profile, certificate, IdP registration or storage change. Do not reuse a nonce.

## What is checked

| Gate | Required observations and independent checks |
| --- | --- |
| Ownership and TLS | Operator DNS TXT challenge for each of the two exact hostnames, bound to nonce and deployment. External vantage, SNI, verified chain/hostname, TLS 1.3, SHA-256 of the DER leaf; validity must cover the whole review window. Verifier compares the local gateway file with the exact no-upstream reference. An operator must identify the actual loaded config and certificate. |
| Isolation | Dedicated TLS gateway has only TCP/443, denies a forwarded-identity request with 403 and makes no upstream connection. Off-node probes to the node at ports 80 and 8000 must record connection refused. D1 process listener inventory is exactly IPv4 loopback:8000, no published ports, proxy headers disabled. A timeout is not substituted for refusal. Review IPv6, host NAT, tunnels, other listeners, alternative interfaces and load-balancer routes independently; the sampled probe is not a firewall audit. |
| OIDC readiness, not login | Compare independently archived `oidc-discovery.json` against its receipt digest and the configured issuer, authorization/token endpoints and JWKS URI. Discovery must advertise code, S256 and RS256. The operator's registered client ID must have only the exact HTTPS callback and authorization-code grant. Discovery capabilities do not prove an implementation enforces them. No JWKS, token, cookie, secret or private key is requested. |
| Tenant and live D1 authority | In a disposable D1 tenant on loopback only, use a dedicated non-owner canary: GET member Brain sources = 200, same credential on an existing foreign Brain = 404, same credential after revocation = 401, forwarded identity alone = 401. Keep route, status, sequence and credential-state labels, not credential values or response bodies. This exercises the Brain boundary, **not** an SSO user journey. |
| Data and backup | Different, named LUKS2 UUIDs; exact tenant paths `/srv/wavemind/<tenant>/state` and `/srv/wavemind-backups/<tenant>`. Dedicated direct ext4 mounts with rw/nodev/nosuid/noexec in the runtime. An offline disposable restore must reproduce the precommitted canary digest from the specified backup. These requirements do not establish independent failure domains or production recovery. |

## Evidence custody

The operator supplies sanitized public inputs only. Do not hand the verifier
Brain state, archives, unlock material, certificates with private keys, live
tokens, raw HTTP captures, environment dumps or an IdP client-secret file.

- Place `profile.json`, `gateway.conf` (exact UTF-8 bytes from the decoded
  plan string, no BOM), the public `oidc-discovery.json`, and `probes.json`
  together. Profile and discovery digests are over the exact file bytes.
- The receipt is a JSON object with **only** `schema: "brain-team.probes.v1"`,
  `profile_sha256`, `discovery_sha256`, `reviewer`, `observed_from`,
  `issued_at`, `expires_at`, `cert_not_before`, `cert_not_after` and `probes`.
  Times use UTC seconds (`YYYY-MM-DDTHH:MM:SSZ`). Each probe name from the
  plan must occur exactly once and have only `observation` (actual normalized
  observation), `observed_at`, and `transcript_sha256` (digest of the retained
  sanitized transcript). No extra probes, missing fields or duplicate JSON keys.
- The independent reviewer verifies actual transcripts, DNS/PKI authority,
  gateway and IdP admin records, tenant controls, release, disk inventory and
  clock. Do **not** convert the plan to a receipt. Capture all observations in
  `[observed_from, issued_at]`; issue no later than now; now must be strictly
  before expiry, at most 24 hours after the first capture window opened. Bind
  both files by delivering `brain-team-pins.json` via a separately authenticated
  channel: exactly `profile_sha256` and `evidence_sha256`, lower-case hex.
- Pins are a trust input, **not a signature**. A digest copied from an untrusted
  receipt does not authenticate the reviewer. The verifier neither fetches the
  transcripts nor independently performs any network or restore probe. Retain
  those records with the operator; no secrets belong in their place.

Offline comparison (no host inspection):

```console
python -I -B deploy/brain-team/preflight.py --profile candidate/profile.json --evidence candidate/probes.json --pins review/brain-team-pins.json
```

The optional [Linux systemd unit](../../deploy/brain-team/wavemind-brain-team-preflight.service)
is a **preflight only**: private network namespace, IP deny-all, network
syscalls denied, no capabilities, dynamic unprivileged user, read-only system,
no install target or follow-on service. It expects the verifier and the
unchanged reference `d1-quarantine.nft` together under
`/opt/wavemind/brain-team/`, candidate files under `/etc/wavemind/brain-team/`
and pins under `/etc/wavemind-review/`. Install inputs and program only through
trusted operator provisioning. The five input paths and their ancestors must
be root-owned, non-symlinked and not group/world writable in host mode.
The unit does not confine unrelated services or establish a firewall for D1.

`--check-host-storage` additionally reads the local Linux mount table and
the kernel's device-mapper UUIDs, not keys. It requires the expected ext4
mount roots, exact active `CRYPT-LUKS2-<uuid>-...` mappings, separate device
identities, mount flags, no bind aliases/nested mounts, and visible directory
device numbers matching mountinfo. A read-only view in the preflight sandbox
is acceptable only with a writable backing filesystem; the runtime's rw mount
is a separate attested observation. Run on the intended host, not a workstation
or unrelated container. Inaccessible metadata fails closed; do not make Brain
data readable or grant the preflight privileged access to make it pass.

**Exit 2:** input, evidence or requested host checks failed. **Exit 3:** plan
printed or all requested checks matched; activation still blocked. No run
returns a deployment approval. Do not treat either exit as permission to start
a service.

## Remaining work

Before any real team traffic, an independently reviewed application integration
must validate issuer/signature/audience/expiry, state, nonce and PKCE, bind an
immutable issuer/subject to an individual Brain identity, preserve live
membership and revocation, and implement/test secure external-origin sessions
and CSRF without changing loopback semantics. Agent access, deprovisioning,
logout and cross-tenant negative tests need explicit acceptance. D1's plaintext
SQLite, journals and backup files also require operational coverage for keys,
swap, logs, temporary files, snapshots, retention and restore. This artifact
establishes none of operational soak, GDPR compliance or production readiness.

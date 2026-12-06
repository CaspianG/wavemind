"""Synthetic development fixtures, not enterprise observations or a frozen benchmark.

Both memory arms use the same historical episode documents and BM25 candidate
search. RAG returns raw episodes; Brain can open a live, verified procedure
for a candidate. Only the public question is used at retrieval time.
"""

from __future__ import annotations

import operator
import random
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from .brain.auth import BrainAuth
from .brain.models import BrainError
from .brain.service import BrainService


@dataclass(frozen=True)
class Case:
    id: str
    domain: str
    family: str
    question: str
    expected: str  # Private runner metadata; never send as model input.


@dataclass(frozen=True)
class Patch:
    title: str
    fields: tuple[str, str, str]
    chosen: int
    opcode: str
    rule: str


_PATCHES = {
    "page-packing": Patch(
        "Page packing adapter",
        ("payload", "wire", "padding"),
        1,
        "ceildiv",
        "Return the number of wire-sized pages needed, including a partial final page.",
    ),
    "retry-budget": Patch(
        "Retry budget adapter",
        ("soft", "absolute", "burst"),
        0,
        "cap",
        "Clamp requested retries down to the soft limit; burst is not an allowance.",
    ),
    "stripe-index": Patch(
        "Stripe index adapter",
        ("replicas", "spares", "lanes"),
        2,
        "mod",
        "Wrap the zero-based slot around the number of lanes.",
    ),
    "retention-floor": Patch(
        "Retention floor adapter",
        ("default", "legal", "cache"),
        1,
        "floor",
        "Clamp requested retention up to the legal minimum.",
    ),
    "segment-offset": Patch(
        "Segment offset adapter",
        ("block", "stride", "sample"),
        0,
        "div",
        "Return the zero-based enclosing block index, dropping any remainder.",
    ),
}
_OPS = {
    "ceildiv": lambda x, k: (x + k - 1) // k,
    "cap": min,
    "mod": operator.mod,
    "floor": max,
    "div": operator.floordiv,
}


@dataclass(frozen=True)
class Metric:
    title: str
    columns: str
    statuses: tuple[str, str, str]
    rule: str
    sql: str


_METRICS = {
    "net-postings": Metric(
        "Net postings report",
        "account,state,units,cents_per_unit",
        ("booked", "reversed", "pending"),
        "Sum booked units times cents per unit, subtract reversed lines at their full value, ignore pending.",
        "sum(case b when 'booked' then c*d when 'reversed' then -c*d else 0 end)",
    ),
    "active-accounts": Metric(
        "Active accounts report",
        "account,subscription,seats,visits",
        ("live", "trial", "ended"),
        "Count distinct live accounts with at least two visits on a live row; do not sum seats.",
        "count(distinct case when b='live' and d>=2 then a end)",
    ),
    "cycle-time": Metric(
        "Cycle time report",
        "desk,stage,jobs,minutes_per_job",
        ("closed", "waiting", "void"),
        "For closed batches only, sum jobs times minutes per job and divide by closed jobs, rounding down.",
        "sum(case when b='closed' then c*d end)/sum(case when b='closed' then c end)",
    ),
    "fill-rate": Metric(
        "Fill rate report",
        "region,stage,requested,shipped",
        ("released", "draft", "void"),
        "For released rows return 100 times total shipped divided by total requested, rounded down.",
        "100*sum(case when b='released' then d end)/sum(case when b='released' then c end)",
    ),
    "shortfall": Metric(
        "Shortfall report",
        "site,stock_class,reorder_level,on_hand",
        ("sellable", "damaged", "inbound"),
        "Sum positive differences of reorder level minus on hand over sellable sites only; never offset a deficit with a surplus.",
        "sum(case when b='sellable' and c>d then c-d else 0 end)",
    ),
}


@dataclass(frozen=True)
class Desk:
    title: str
    entity: str
    metric: str
    limit: str
    states: tuple[str, str]
    compare: str
    yes: str
    no: str
    yes_state: str
    no_state: str
    delta: int  # Signed movement of the record's units in the fixture ledger.


_SUPPORT = {
    "duplicate-debit": Desk(
        "Duplicate debit desk",
        "charge",
        "captures",
        "allowed",
        ("settled", "pending"),
        ">",
        "credit",
        "reconcile",
        "credited",
        "under-audit",
        1,
    ),
    "stalled-shipment": Desk(
        "Stalled shipment desk",
        "parcel",
        "days_stalled",
        "grace",
        ("tracked", "unscanned"),
        ">=",
        "reship",
        "trace",
        "replacement-issued",
        "tracing",
        -1,
    ),
    "seat-repair": Desk(
        "Seat repair desk",
        "license",
        "enabled",
        "contracted",
        ("paid", "suspended"),
        "<",
        "provision",
        "diagnose",
        "seats-restored",
        "diagnosis-open",
        1,
    ),
    "warranty-repair": Desk(
        "Warranty repair desk",
        "serial",
        "age_months",
        "coverage",
        ("matched", "unmatched"),
        "<=",
        "exchange",
        "quote",
        "exchange-issued",
        "quote-open",
        -1,
    ),
    "credit-release": Desk(
        "Credit release desk",
        "voucher",
        "checks",
        "required",
        ("approved", "disputed"),
        "==",
        "unlock",
        "escalate",
        "credit-available",
        "review-open",
        1,
    ),
}
_BUSINESS = {
    "invoice-match": Desk(
        "Invoice matching workflow",
        "invoice",
        "variance",
        "tolerance",
        ("received", "missing"),
        "<=",
        "post",
        "hold",
        "posted",
        "on-hold",
        -1,
    ),
    "stock-order": Desk(
        "Stock ordering workflow",
        "sku",
        "available",
        "trigger",
        ("active", "retired"),
        "<",
        "order",
        "defer",
        "order-placed",
        "deferred",
        1,
    ),
    "time-release": Desk(
        "Timesheet release workflow",
        "timesheet",
        "approvals",
        "quorum",
        ("locked", "draft"),
        ">=",
        "release",
        "return",
        "payroll-issued",
        "returned",
        -1,
    ),
    "lot-receipt": Desk(
        "Lot receipt workflow",
        "lot",
        "accepted",
        "manifest",
        ("sealed", "broken"),
        "==",
        "receive",
        "quarantine",
        "in-stock",
        "quarantined",
        1,
    ),
    "cash-sweep": Desk(
        "Cash sweep workflow",
        "account",
        "available",
        "reserve",
        ("cleared", "uncleared"),
        ">",
        "sweep",
        "retain",
        "transferred",
        "retained",
        -1,
    ),
}
_DOMAINS = dict(
    programming=_PATCHES,
    analytics=_METRICS,
    support=_SUPPORT,
    business_process=_BUSINESS,
)
_SPECS = {k: v for group in _DOMAINS.values() for k, v in group.items()}
_CMP = {
    "<=": operator.le,
    "<": operator.lt,
    "==": operator.eq,
    ">=": operator.ge,
    ">": operator.gt,
}

# Executable command effects belong to the simulator, independently of the
# desk's acceptance policy. A bad verb-to-state mapping must fail verification.
_EFFECTS = {
    "credit": ("credited", 1),
    "reconcile": ("under-audit", 0),
    "reship": ("replacement-issued", -1),
    "trace": ("tracing", 0),
    "provision": ("seats-restored", 1),
    "diagnose": ("diagnosis-open", 0),
    "exchange": ("exchange-issued", -1),
    "quote": ("quote-open", 0),
    "unlock": ("credit-available", 1),
    "escalate": ("review-open", 0),
    "post": ("posted", -1),
    "hold": ("on-hold", 0),
    "order": ("order-placed", 1),
    "defer": ("deferred", 0),
    "release": ("payroll-issued", -1),
    "return": ("returned", 0),
    "receive": ("in-stock", 1),
    "quarantine": ("quarantined", 0),
    "sweep": ("transferred", -1),
    "retain": ("retained", 0),
}


@dataclass(frozen=True)
class World:
    id: str
    family: str
    ref: str
    rows: tuple
    subject: str = ""


def _world(family, split, i):
    key = f"{split}-{family}-{i:02}"
    rng = random.Random("wm-development-v1:" + key)
    spec = _SPECS[family]
    slot = (0 if split == "history" else 3) + i
    ix = list(_SPECS).index(family)
    ref = f"R{(713 * (ix * 13 + slot) + 2431) % 10007:04}"
    if isinstance(spec, Patch):
        size = 2 + (ix * 3 + slot * 7) % 23
        sizes = rng.sample([n for n in range(2, 35) if n != size], 2)
        sizes.insert(spec.chosen, size)
        return World(key, family, ref, tuple(sizes))
    if isinstance(spec, Metric):
        names = rng.sample(("north", "south", "east", "west", "central", "coast"), 6)
        rows = []
        if family == "active-accounts":
            # Vary cardinality, not only account names and irrelevant quantities.
            count = (i + (1 if split == "history" else 0)) % 5
            for name in names[:count]:
                rows.append((name, "live", rng.randint(1, 9), rng.randint(2, 8)))
            if rows:
                rows.append((rows[0][0], "live", rng.randint(1, 5), 3))
            rows.extend(
                [
                    (names[4], "live", 3, 1),
                    (names[5], "trial", 2, 7),
                    (names[4], "ended", 4, 8),
                ]
            )
            rng.shuffle(rows)
            return World(key, family, ref, tuple(rows))
        stages = [0, 0, 1, 2] + rng.choices((0, 1, 2), k=rng.randint(0, 3))
        for j, stage in enumerate(stages):
            qty = rng.randint(2, 12)
            weight = (
                rng.randint(0, qty) if family == "fill-rate" else rng.randint(1, 16)
            )
            # Include repeat entities and non-qualifying rows in every report.
            rows.append((names[j % len(names)], spec.statuses[stage], qty, weight))
        rng.shuffle(rows)
        return World(key, family, ref, tuple(rows))
    rows = []
    subjects = rng.sample(("alder", "birch", "maple", "cedar", "ash", "elm", "pine"), 3)
    suffixes = rng.sample("ABCDEFGH", 3)
    for j, subject in enumerate(subjects):
        limit = rng.randint(3, 18)
        # Exercise below/equal/above and eligibility separately, including boundaries.
        diff = (-2, 0, 2)[(i + j) % 3]
        stage = spec.states[(i + 2 * j) % 5 == 3]
        units, balance = rng.randint(1, 9), rng.randint(12, 38)
        rows.append(
            (f"{ref}{suffixes[j]}", subject, stage, limit + diff, limit, units, balance)
        )
    rng.shuffle(rows)
    return World(key, family, ref, tuple(rows), subjects[0])


def _procedure(spec):
    if isinstance(spec, Patch):
        return f"{spec.title}: {spec.rule} Use {spec.opcode}:N with N from {spec.fields[spec.chosen]}."
    if isinstance(spec, Metric):
        return f"{spec.title}: {spec.rule} Use report-id=result."
    return (
        f"{spec.title}: On the row for the requested subject, use {spec.yes} when "
        f"state is {spec.states[0]} and {spec.metric} {spec.compare} {spec.limit}; "
        f"otherwise use {spec.no}. Reply verb:record-id."
    )


def _question(w):
    spec = _SPECS[w.family]
    if isinstance(spec, Patch):
        values = ", ".join(f"{name}={v}" for name, v in zip(spec.fields, w.rows))
        task = (
            f"Repair the unary integer adapter for deployment {w.ref}: {values}. "
            "Supply one patch opcode:N (ceildiv, div, mod, cap or floor), with a literal positive integer N. "
            "The local adapter contract is the one used by this team."
        )
    elif isinstance(spec, Metric):
        rows = "; ".join(",".join(map(str, row)) for row in w.rows)
        task = (
            f"Close report {w.ref} under this team's metric definition. Columns: {spec.columns}. "
            f"Rows: {rows}. Reply report-id=integer."
        )
    else:
        rows = "; ".join(",".join(map(str, row)) for row in w.rows)
        task = (
            f"Resolve the {spec.entity} for subject {w.subject} under the desk's rules. "
            f"Columns: record-id,subject,state,{spec.metric},{spec.limit},units,balance. "
            f"Rows: {rows}. Reply verb:record-id; allowed verbs: {spec.yes}, {spec.no}."
        )
    return f"{spec.title} | {task}"


def _reference_metric(family, rows):
    if family == "net-postings":
        return sum(
            c * d * {"booked": 1, "reversed": -1, "pending": 0}[b]
            for _, b, c, d in rows
        )
    if family == "active-accounts":
        return len({a for a, b, _, d in rows if b == "live" and d >= 2})
    if family == "cycle-time":
        closed = [(c, d) for _, b, c, d in rows if b == "closed"]
        return sum(c * d for c, d in closed) // sum(c for c, _ in closed)
    if family == "fill-rate":
        released = [(c, d) for _, b, c, d in rows if b == "released"]
        return 100 * sum(d for _, d in released) // sum(c for c, _ in released)
    if family == "shortfall":
        return sum(max(0, c - d) for _, b, c, d in rows if b == "sellable")
    raise ValueError(family)


def _fixture_action(w):
    spec = _SPECS[w.family]
    if isinstance(spec, Patch):
        return f"{spec.opcode}:{w.rows[spec.chosen]}"
    if isinstance(spec, Metric):
        return f"{w.ref}={_reference_metric(w.family, w.rows)}"
    key, _, state, n, limit, _, _ = next(row for row in w.rows if row[1] == w.subject)
    yes = state == spec.states[0] and _CMP[spec.compare](n, limit)
    return f"{spec.yes if yes else spec.no}:{key}"


def _accept(w, answer):
    """Run the proposed operation; never read Case.expected or call the fixture actor."""
    if not isinstance(answer, str) or not 1 <= len(answer) <= 64:
        return False
    spec = _SPECS[w.family]
    if isinstance(spec, Patch):
        m = re.fullmatch(r"(ceildiv|cap|mod|floor|div):([1-9][0-9]{0,3})", answer)
        if not m:
            return False
        op, k = _OPS[m[1]], int(m[2])
        a, b, c = w.rows
        n = w.rows[spec.chosen]
        for x in (0, 1, n - 1, n, n + 1, 2 * n - 1, 2 * n, 2 * n + 1, 101):
            reference = {
                "page-packing": x // b + bool(x % b),
                "retry-budget": x if x < a else a,
                "stripe-index": x - c * (x // c),
                "retention-floor": x if x > b else b,
                "segment-offset": divmod(x, a)[0],
            }[w.family]
            if op(x, k) != reference:
                return False
        return True
    if isinstance(spec, Metric):
        # Independent relational calculation on raw rows, not string equality with a stored key.
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE lines(a TEXT,b TEXT,c INTEGER,d INTEGER)")
            db.executemany("INSERT INTO lines VALUES (?,?,?,?)", w.rows)
            value = db.execute("SELECT " + spec.sql + " FROM lines").fetchone()[0]
        return answer == f"{w.ref}={value}"
    verb, sep, target = answer.partition(":")
    if not sep or verb not in (spec.yes, spec.no):
        return False
    before = {key: ("open", balance) for key, _, _, _, _, _, balance in w.rows}
    actual, required = before.copy(), before.copy()
    for key, subject, state, n, limit, units, balance in w.rows:
        if key == target:
            terminal, delta = _EFFECTS[verb]
            actual[key] = terminal, balance + delta * units
        if subject == w.subject:
            allowed = state == spec.states[0] and _CMP[spec.compare](n, limit)
            required[key] = (
                (spec.yes_state, balance + spec.delta * units)
                if allowed
                else (spec.no_state, balance)
            )
    return actual == required


@lru_cache(maxsize=1)
def _dev_worlds():
    worlds = [
        _world(family, "dev", i)
        for i in range(10)
        for families in zip(*_DOMAINS.values())
        for family in families
    ]
    return {w.id: w for w in worlds}


def cases() -> list[Case]:
    domains = {f: d for d, group in _DOMAINS.items() for f in group}
    return [
        Case(w.id, domains[w.family], w.family, _question(w), _fixture_action(w))
        for w in _dev_worlds().values()
    ]


def verify(case: Case, answer: str) -> bool:
    w = _dev_worlds().get(case.id)
    return w is not None and _accept(w, answer)


@dataclass(frozen=True)
class Episode:
    world: World
    question: str
    procedure: str
    action: str

    @property
    def text(self):
        verdict = "accepted" if _accept(self.world, self.action) else "rejected"
        return (
            f"Synthetic past episode {self.world.id}\n{self.question}\n"
            f"Procedure: {self.procedure}\nAction: {self.action}\nFixture verifier: {verdict}."
        )


def _training_corpus():
    worlds = (_world(f, "history", i) for f in _SPECS for i in range(3))
    return [
        Episode(w, _question(w), _procedure(_SPECS[w.family]), _fixture_action(w))
        for w in worlds
    ]


def _scope(question):
    return question.partition(" | ")[0]


def _rag_index(corpus):
    db = sqlite3.connect(":memory:")
    try:
        db.execute(
            "CREATE VIRTUAL TABLE episodes USING fts5(id UNINDEXED, scope, document)"
        )
        db.executemany(
            "INSERT INTO episodes VALUES (?,?,?)",
            ((e.world.id, _scope(e.question), e.text) for e in corpus),
        )
        return db
    except BaseException:
        db.close()
        raise


def _retrieve(db, question):
    # Search all historical documents. Scope is an indexed public title, not
    # a filter on the evaluator's family. Break score ties by historical ID.
    terms = dict.fromkeys(re.findall(r"[a-z0-9]+", question.lower()))
    if not terms:
        return None
    query = " OR ".join(f'"{term}"' for term in list(terms)[:128])
    return db.execute(
        "SELECT id,document,scope FROM episodes WHERE episodes MATCH ? "
        "ORDER BY bm25(episodes,0,5,1), id LIMIT 1",
        (query,),
    ).fetchone()


def _evidence(service, owner, brain, name, text):
    args = dict(principal=owner, brain_id=brain)
    preview = service.preview_import(
        **args, files=[dict(name=name, content=text.encode())]
    )
    imported = service.commit_import(
        **args, preview_id=preview["id"], accepted_ids=[preview["files"][0]["id"]]
    )
    return imported["sources"][0]["citations"][0]["id"]


def _train(service, auth, owner, episodes):
    groups = defaultdict(list)
    for episode in episodes:
        groups[_scope(episode.question)].append(episode)
    brains = {
        scope: service.create_brain(principal=owner, title=scope)["id"]
        for scope in groups
    }
    grants = dict(principal=owner, brain_ids=list(brains.values()))
    reporter = auth.issue_agent(
        **grants, operations=["read", "record_outcome"], label="Fixture reporter"
    )
    reader = auth.issue_agent(**grants, operations=["read"], label="Fixture successor")
    actor = auth.authenticate(reporter["token"])
    refs = {}
    for scope, history in groups.items():
        brain = brains[scope]
        # The reviewed governing basis is just the public scope already present
        # in every RAG document. No additional policy or answer is supplied.
        cid = _evidence(service, owner, brain, "scope.txt", scope)
        admin = dict(principal=owner, brain_id=brain)
        service.propose_claims(
            **admin,
            claims=[
                dict(
                    id="scope",
                    kind="goal",
                    key="scope",
                    content=scope,
                    citation_ids=[cid],
                )
            ],
        )
        service.review_claims(**admin, claim_ids=["scope"], action="approve")
        agent = dict(principal=actor, brain_id=brain)
        receipts = []
        for episode in history:
            packet = service.build_context(**agent, question=episode.question)
            receipts.append(
                service.begin_action(
                    **agent,
                    packet_id=packet["id"],
                    run_id=episode.world.id,
                    action=episode.action,
                )
            )
        for e, receipt in zip(history, receipts):
            evidence = _evidence(service, owner, brain, f"{e.world.id}.txt", e.text)
            outcome = service.record_outcome(
                **agent,
                receipt_id=receipt["id"],
                outcome=dict(
                    idempotency_key=e.world.id,
                    summary=e.action,
                    procedure=[e.procedure],
                    evidence_citation_ids=[evidence],
                ),
            )
            service.verify_outcome(
                **admin,
                outcome_id=outcome["id"],
                success=_accept(e.world, e.action),
                evidence_citation_ids=[evidence],
            )
            service.drain_outbox()
        packet = service.build_context(**agent, question=scope)
        if len(packet["experiences"]) == 1:
            pid = packet["experiences"][0]["id"]
            ref = service.prepare_handoff(
                **agent, packet_id=packet["id"], procedure_id=pid
            )
            refs.update((e.world.id, ref) for e in history)
    auth.revoke_token(principal=owner, token_id=reporter["token_id"])
    return auth.authenticate(reader["token"]), refs


def build_contexts(directory: Path, selected: list[Case]) -> dict[str, dict[str, str]]:
    """Train once per invocation in disposable local stores; never train on selected.

    An empty arm string means no context (including no live, applicable Brain
    procedure). Unrelated service/database errors propagate, not silent wins.
    """
    if len({c.id for c in selected}) != len(selected):
        raise ValueError("duplicate case id")
    if not selected:
        return {}
    corpus = _training_corpus()
    directory.mkdir(parents=True, exist_ok=True)
    with (
        TemporaryDirectory(prefix="wm-effect-", dir=directory) as tmp,
        closing(_rag_index(corpus)) as db,
    ):
        with closing(BrainAuth(Path(tmp))) as auth:
            owner = auth.authenticate(auth.bootstrap_owner())
            with closing(
                BrainService(Path(tmp), bootstrap_owner=owner.identity)
            ) as service:
                successor, references = _train(service, auth, owner, corpus)
            # Reopen durable state with a read-only successor; no predecessor packet or transcript.
            with closing(
                BrainService(Path(tmp), bootstrap_owner=owner.identity)
            ) as service:
                result = {}
                for case in selected:
                    hit = _retrieve(db, case.question)
                    arms = dict(none="", rag=hit[1] if hit else "", wavemind="")
                    if (
                        hit
                        and hit[2] == _scope(case.question)
                        and (ref := references.get(hit[0])) is not None
                    ):
                        try:
                            opened = service.resume_handoff(
                                principal=successor,
                                brain_id=ref["brain_id"],
                                reference=ref,
                                question=case.question,
                            )
                        except BrainError as error:
                            if error.code not in {"not_found", "context_pending"}:
                                raise
                        else:
                            arms["wavemind"] = opened["procedure"]["content"]
                    result[case.id] = arms
                return result

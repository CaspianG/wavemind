"""A synchronous, loopback-only SDK for D1 procedure handoff."""

from dataclasses import dataclass, field
import http.client
import json
import re


_REQUEST_LIMIT = 64 * 1024
_RESPONSE_LIMIT = 512 * 1024
_ID = re.compile(r"[a-f0-9]{32}")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{32,256}")
_REFERENCE = "wavemind.procedure_reference.v1"


class ClientError(Exception):
    """Local validation/transport failure, or D1 refusal (numeric status only)."""

    def __init__(self, message, *, status=None):
        super().__init__(message)
        self.status = status


def _text(value, maximum):
    if type(value) is not str or not 1 <= len(value) <= maximum or not value.strip():
        raise ClientError("Invalid text field.")
    return value


def _id(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ClientError("Invalid Brain identifier.")
    return value


def _budget(value):
    if type(value) is not int or not 512 <= value <= 262144:
        raise ClientError("Invalid context budget.")
    return value


def _field(obj, key, kind):
    if type(obj) is not dict or type(obj.get(key)) is not kind:
        raise ClientError("Invalid D1 response.")
    return obj[key]


@dataclass(frozen=True, slots=True, repr=False)
class ActionReceipt:
    """Identifier only; not a token, a permission grant, or proof of execution."""

    id: str
    _binding: object = field(repr=False)


class SuccessorClient:
    """Pin one local endpoint, Brain, project scope and explicitly supplied token."""

    __slots__ = (
        "_brain",
        "_project",
        "_token",
        "_host",
        "_port",
        "_timeout",
        "_binding",
    )

    def __init__(
        self,
        *,
        brain_id,
        token,
        project_id=None,
        host="127.0.0.1",
        port=8000,
        timeout=5.0,
    ):
        self._brain = _id(brain_id)
        self._project = None if project_id is None else _text(project_id, 256)
        if type(token) is not str or not _TOKEN.fullmatch(token):
            raise ClientError("An explicit D1 bearer credential is required.")
        if (
            host not in ("127.0.0.1", "::1")
            or type(host) is not str
            or type(port) is not int
            or not 1 <= port <= 65535
            or type(timeout) not in (int, float)
            or not 0 < timeout <= 30
        ):
            raise ClientError(
                "Select a numeric loopback endpoint and a bounded timeout."
            )
        self._host, self._port, self._timeout = host, port, timeout
        self._token, self._binding = token, object()

    def __reduce__(self):
        raise TypeError("Do not serialize a credential-bound client.")

    def _post(self, route, fields):
        # http.client connects directly. No URL joining, proxy discovery, cookies,
        # redirect handling, credential fallback or automatic retries.
        conn = http.client.HTTPConnection(self._host, self._port, timeout=self._timeout)
        conn.set_debuglevel(0)
        try:
            body = json.dumps(
                fields, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode("utf-8")
            if len(body) > _REQUEST_LIMIT:
                raise ClientError("Request exceeds the SDK byte limit.")
            host = "[::1]" if self._host == "::1" else self._host
            conn.request(
                "POST",
                f"/brain/api/{self._brain}/{route}",
                body=body,
                headers={
                    "Host": f"{host}:{self._port}",
                    "Authorization": "Bearer " + self._token,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                },
            )
            with conn.getresponse() as res:
                if res.status != 200:
                    raise ClientError(
                        f"D1 request refused (HTTP {res.status}).", status=res.status
                    )
                if (
                    res.headers.get_content_type() != "application/json"
                    or res.getheader("Content-Encoding", "identity") != "identity"
                ):
                    raise ClientError("Unexpected D1 response encoding.")
                length = res.getheader("Content-Length")
                if length is not None and (
                    not length.isascii()
                    or not length.isdecimal()
                    or len(length) > 9
                    or int(length) > _RESPONSE_LIMIT
                ):
                    raise ClientError("Invalid or oversized D1 response.")
                raw = res.read(_RESPONSE_LIMIT + 1)
                if len(raw) > _RESPONSE_LIMIT or (
                    length is not None and len(raw) != int(length)
                ):
                    raise ClientError("Incomplete or oversized D1 response.")
            result = json.loads(raw.decode("utf-8"))
            if type(result) is not dict:
                raise ClientError("Invalid D1 response.")
            return result
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            # HTTP/JSON exceptions may contain a private status line, body or header.
            pass
        finally:
            conn.close()
        raise ClientError("D1 transport or JSON failure.")

    def _packet(self, packet, *, allow_pending=False):
        if (
            packet.get("schema") != "wavemind.brain_context.v1"
            or packet.get("brain_id") != self._brain
            or "project_id" not in packet
        ):
            raise ClientError("Packet does not match the selected scope.")
        if _field(packet, "coverage", dict).get("status") == "pending":
            # D1 deliberately clears the project and all actionable material
            # for a Brain-wide pending gate. This is diagnostic, not authority.
            if (
                not allow_pending
                or packet["project_id"] is not None
                or "context_pending_no_action" not in _field(packet, "warnings", list)
                or any(
                    _field(packet, key, list)
                    for key in ("claims", "citations", "experiences", "conflicts")
                )
            ):
                raise ClientError("Invalid pending context packet.")
        elif packet["project_id"] != self._project:
            raise ClientError("Packet does not match the selected scope.")
        _id(packet.get("id"))
        return packet

    def context(self, question, *, max_bytes=16384):
        """Build fresh context for this credential and project."""
        return self._packet(
            self._post(
                "context",
                dict(
                    question=_text(question, 8192),
                    project_id=self._project,
                    max_bytes=_budget(max_bytes),
                ),
            ),
            allow_pending=True,
        )

    def access(self, packet_id):
        """Return the server-validated packet, never the caller's retained copy."""
        packet = self._packet(
            self._post("context/validate", {"packet_id": _id(packet_id)})
        )
        if packet["id"] != packet_id:
            raise ClientError("Packet binding mismatch.")
        return packet

    def _reference(self, reference):
        if (
            type(reference) is not dict
            or reference.keys()
            != {"schema", "brain_id", "project_id", "procedure_id", "anchor_outcome_id"}
            or reference["schema"] != _REFERENCE
            or reference["brain_id"] != self._brain
            or reference["project_id"] != self._project
        ):
            raise ClientError("Reference does not match the selected scope.")
        return dict(
            schema=_REFERENCE,
            brain_id=self._brain,
            project_id=self._project,
            procedure_id=_id(reference["procedure_id"]),
            anchor_outcome_id=_id(reference["anchor_outcome_id"]),
        )

    def discover(self, question, *, max_bytes=16384):
        """Find eligible procedures in fresh context; D1 prepares each reference."""
        packet = self.context(question, max_bytes=max_bytes)
        coverage = _field(packet, "coverage", dict)
        warnings = _field(packet, "warnings", list)
        matches = []
        if (
            coverage.get("status") != "pending"
            and not _field(packet, "conflicts", list)
            and "budget_truncated" not in warnings
        ):
            for item in _field(packet, "experiences", list):
                if _field(item, "verification", str) != "verified_procedure":
                    continue
                pid = _id(item.get("id"))
                ref = self._reference(
                    self._post(
                        "handoff/prepare",
                        {"packet_id": packet["id"], "procedure_id": pid},
                    )
                )
                if ref["procedure_id"] != pid:
                    raise ClientError("Procedure binding mismatch.")
                matches.append(
                    {"content": _field(item, "content", str), "reference": ref}
                )
        return dict(
            schema="wavemind.procedure_discovery.v1",
            matches=matches,
            coverage=coverage,
            warnings=warnings,
            unknowns=_field(packet, "unknowns", list),
        )

    def resume(self, reference, question, *, max_bytes=16384):
        """Resolve a non-authoritative reference for the successor's actual question."""
        ref = self._reference(reference)
        handoff = self._post(
            "handoff/resume",
            dict(
                reference=ref,
                question=_text(question, 8192),
                max_bytes=_budget(max_bytes),
            ),
        )
        if (
            handoff.get("schema") != "wavemind.procedure_handoff.v1"
            or _field(handoff, "procedure", dict).get("id") != ref["procedure_id"]
        ):
            raise ClientError("Procedure binding mismatch.")
        _id(handoff.get("packet_id"))
        return handoff

    def receipt(self, handoff, *, run_id):
        """Bind the intended run to a validated, resumed packet. Executes nothing."""
        pid = _id(_field(handoff, "procedure", dict).get("id"))
        packet = _id(handoff.get("packet_id"))
        # The handoff response does not itself carry a project id. Check the
        # persisted packet scope; D1 checks authority again when issuing the receipt.
        self.access(packet)
        action = self._post(
            "handoff/actions",
            dict(packet_id=packet, procedure_id=pid, run_id=_text(run_id, 256)),
        )
        if (
            action.get("packet_id"),
            action.get("procedure_id"),
            action.get("run_id"),
        ) != (packet, pid, run_id):
            raise ClientError("Receipt binding mismatch.")
        return ActionReceipt(_id(action.get("id")), self._binding)

    def apply_and_record(self, reference, question, *, run_id, max_bytes=16384):
        """Prepare to apply: return fresh handoff and receipt. Explicitly report later."""
        handoff = self.resume(reference, question, max_bytes=max_bytes)
        return handoff, self.receipt(handoff, run_id=run_id)

    def report(
        self, receipt, *, idempotency_key, summary, procedure, evidence_citation_ids
    ):
        """Report observed work, not a verification decision or an instruction to act."""
        if type(receipt) is not ActionReceipt or receipt._binding is not self._binding:
            raise ClientError("Use a receipt issued to this client.")
        if (
            type(procedure) is not list
            or len(procedure) > 50
            or type(evidence_citation_ids) is not list
            or len(evidence_citation_ids) > 100
        ):
            raise ClientError("Invalid reported steps or evidence.")
        return self._post(
            "outcomes",
            dict(
                receipt_id=_id(receipt.id),
                outcome=dict(
                    idempotency_key=_text(idempotency_key, 128),
                    summary=_text(summary, 8192),
                    procedure=[_text(step, 1024) for step in procedure],
                    evidence_citation_ids=[
                        _text(cid, 256) for cid in evidence_citation_ids
                    ],
                ),
            ),
        )

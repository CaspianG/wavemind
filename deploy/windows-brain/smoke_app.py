"""Exercise the packaged Brain UI in process, without a listener or developer SDK."""

import asyncio
import platform
import sys
import tempfile
from pathlib import Path


async def _get(app, path):
    headers = [(b"host", b"127.0.0.1:8000")]
    scope = dict(
        type="http",
        asgi={"version": "3.0"},
        http_version="1.1",
        method="GET",
        scheme="http",
        path=path,
        raw_path=path.encode(),
        root_path="",
        query_string=b"",
        headers=headers,
        server=("127.0.0.1", 8000),
        client=("127.0.0.1", 1),
    )
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    if not messages or messages[0].get("status") != 200:
        raise RuntimeError(f"Brain UI request failed: {path}")
    media = dict(messages[0]["headers"]).get(b"content-type", b"").split(b";", 1)[0]
    return media, b"".join(m.get("body", b"") for m in messages[1:])


async def _probe(profile):
    # Import the same HTTP stack the packaged CLI imports for 'serve'.
    import uvicorn
    from wavemind.api import create_app
    from wavemind.brain.auth import BrainAuth
    from wavemind.brain.service import BrainService

    if not callable(uvicorn.run):
        raise RuntimeError("Missing server entry point")
    auth = BrainAuth(profile)
    auth.bootstrap_owner()
    service = BrainService(profile, bootstrap_owner=auth.owner_identity)
    try:
        app = create_app(brain_service=service, brain_auth=auth, brain_only=True)
    except BaseException:
        service.close()
        auth.close()
        raise
    paths = {"/brain": b"text/html", "/brain/ui/style.css": b"text/css"}
    for asset in ("app.js", "ui.js", "panels.js"):
        paths["/brain/ui/" + asset] = b"text/javascript"
    # Brain's lifespan starts maintenance and closes both stores on shutdown.
    async with app.router.lifespan_context(app):
        for path, want in paths.items():
            media, body = await _get(app, path)
            if media != want or not body.strip():
                raise RuntimeError(f"Missing or invalid Brain UI resource: {path}")
            if path == "/brain" and not all(
                s in body for s in (b"/brain/ui/app.js", b"/brain/ui/style.css")
            ):
                raise RuntimeError("Brain page is missing its UI entry points")
    return list(paths)


def smoke(scratch):
    with tempfile.TemporaryDirectory(prefix="wm-ui-", dir=scratch) as profile:
        return asyncio.run(_probe(Path(profile)))


if __name__ == "__main__":
    import wavemind

    runtime = Path(sys.executable).resolve().parent
    if (
        platform.python_version() != sys.argv[1]
        or not sys.flags.isolated
        or not Path(wavemind.__file__)
        .resolve()
        .is_relative_to(runtime / "Lib" / "site-packages")
    ):
        raise SystemExit(
            "Expected the approved embedded interpreter and bundled WaveMind"
        )
    smoke(Path.cwd())

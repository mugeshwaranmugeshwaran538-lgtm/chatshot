"""Entrypoint for ChatShot."""

from __future__ import annotations

import threading

from werkzeug.serving import make_server

from app import create_app

app = create_app()


def run_dual_stack_local(port: int) -> None:
    """Serve on both IPv4 127.0.0.1 and IPv6 ::1 so http://localhost works on Windows."""
    ipv4_server = make_server("127.0.0.1", port, app, threaded=True)
    try:
        ipv6_server = make_server("::1", port, app, threaded=True)
    except OSError:
        ipv4_server.serve_forever()
        return

    print(f" * Serving ChatShot on http://localhost:{port} (127.0.0.1 & ::1)")
    t = threading.Thread(target=ipv6_server.serve_forever, daemon=True)
    t.start()
    try:
        ipv4_server.serve_forever()
    finally:
        ipv6_server.shutdown()


if __name__ == "__main__":
    host = app.config.get("HOST", "127.0.0.1")
    port = int(app.config.get("PORT", 5000))
    if host in {"127.0.0.1", "localhost"}:
        run_dual_stack_local(port)
    else:
        app.run(host=host, port=port, debug=False)

"""Launch the HEIMDALL demo in a native window or a local browser."""

from __future__ import annotations

import argparse
import base64
import binascii
import logging
import os
import sys
import threading
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

STATIC_DIR = Path(__file__).with_name("static")
LOG = logging.getLogger("heimdall.ui")


class StaticHandler(SimpleHTTPRequestHandler):
    extensions_map: ClassVar[dict[str, str]] = {
        **SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
    }

    def __init__(self, *args: Any, desktop: bool = False, **kwargs: Any) -> None:
        # pywebview uses eval to return native dialog results to the page.
        self._script_sources = "'self' 'unsafe-eval'" if desktop else "'self'"
        super().__init__(*args, **kwargs)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'self'; script-src {self._script_sources}; "
            "img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        super().end_headers()

    def list_directory(self, path: str) -> None:
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        LOG.debug(format, *args)


class DesktopFiles:
    """Open the system Save dialog for a report created by this window."""

    def __init__(self, webview: object) -> None:
        self._webview = webview
        self._window = None

    def save_report(self, name: str, encoded: str) -> str:
        if (
            not isinstance(name, str)
            or not isinstance(encoded, str)
            or len(name) > 120
            or not name.endswith(".pdf")
            or any(char in name for char in '/\\:*?"<>|')
            or len(encoded) > 12_000_000
        ):
            return "error"
        try:
            contents = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            return "error"
        if not contents.startswith(b"%PDF-") or self._window is None:
            return "error"
        destination = self._window.create_file_dialog(
            self._webview.FileDialog.SAVE,
            save_filename=name,
            file_types=("PDF (*.pdf)",),
        )
        if not destination:
            return "cancelled"
        try:
            path = Path(destination if isinstance(destination, str) else destination[0])
            if path.suffix.lower() != ".pdf":
                path = path.with_suffix(".pdf")
            path.write_bytes(contents)
        except OSError:
            LOG.exception("Could not save the PDF")
            return "error"
        return "saved"


def desktop_storage() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "HEIMDALL"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "HEIMDALL"
    return Path.home() / ".local" / "share" / "heimdall"


def main() -> None:
    parser = argparse.ArgumentParser(description="HEIMDALL — демонстрационное приложение")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--browser", action="store_true", help="открыть в системном браузере")
    mode.add_argument("--no-browser", action="store_true", help="запустить только локальный сервер")
    parser.add_argument("--port", type=int, default=8765, help="порт на 127.0.0.1, 0 — свободный")
    args = parser.parse_args()

    webview = None
    if not (args.browser or args.no_browser):
        try:
            import webview
        except ImportError:
            parser.error('Для окна установите pip install -e ".[desktop]" или используйте --browser.')

    try:
        server = ThreadingHTTPServer(
            ("127.0.0.1", args.port),
            partial(StaticHandler, directory=STATIC_DIR, desktop=webview is not None),
        )
    except (OSError, OverflowError) as exc:
        parser.error(f"Не удалось открыть порт {args.port}. Укажите другой через --port. {exc}")

    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"HEIMDALL: {url}", flush=True)
        if webview is None:
            if args.browser:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            return

        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            files = DesktopFiles(webview)
            files._window = webview.create_window(
                "HEIMDALL",
                url,
                js_api=files,
                width=1440,
                height=920,
                min_size=(920, 640),
                background_color="#e5e5e8",
                text_select=True,
            )
            webview.start(
                gui="edgechromium" if sys.platform == "win32" else None,
                private_mode=False,
                storage_path=str(desktop_storage()),
            )
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()

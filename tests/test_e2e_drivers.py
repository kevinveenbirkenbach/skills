from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from stubs import stub

E2E = Path(__file__).resolve().parent / "e2e"
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
BANNERS = {"bidi.mjs": "WebDriver BiDi listening on ws://127.0.0.1:{port}", "cdp.mjs": "DevTools listening on ws://127.0.0.1:{port}/devtools/browser/x"}


def silent_server(held: list[socket.socket], hangs_up: bool) -> int:
    """Args:
        held: receives the accepted connection, never answered.
        hangs_up: True closes the connection at the first command.

    Returns:
        The port of a WebSocket server that completes the handshake and then
        stays silent.
    """
    server = socket.create_server(("127.0.0.1", 0))
    held.append(server)

    def serve() -> None:
        connection, _ = server.accept()
        held.append(connection)
        request = connection.recv(4096).decode()
        key = next(line.split(":", 1)[1].strip() for line in request.split("\r\n") if line.lower().startswith("sec-websocket-key:"))
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        connection.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())
        while connection.recv(4096) and not hangs_up:
            pass
        connection.close()

    threading.Thread(target=serve, daemon=True).start()
    return server.getsockname()[1]


def close_all(sockets: list[socket.socket]) -> None:
    for item in sockets:
        item.close()


def closed_port() -> int:
    """Returns:
        A port nobody listens on.
    """
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]


class TestDrivers(unittest.TestCase):
    def drive(self, driver: str, browser_stub: str, folder: Path, hangs_up: bool) -> subprocess.CompletedProcess:
        """Args:
            driver: file name of the driver under test.
            browser_stub: stub that stands in for the browser.
            folder: receives the stub, the plan and the driver's own profile.
            hangs_up: passed on to silent_server.

        Returns:
            The finished run of the driver.
        """
        held: list[socket.socket] = []
        self.addCleanup(close_all, held)
        return self.driven(driver, browser_stub, folder, BANNERS[driver].format(port=silent_server(held, hangs_up)))

    def driven(self, driver: str, browser_stub: str, folder: Path, banner: str) -> subprocess.CompletedProcess:
        """Args:
            driver: file name of the driver under test.
            browser_stub: stub that stands in for the browser.
            folder: receives the stub, the plan and the driver's own profile.
            banner: what the browser says at its start.

        Returns:
            The finished run of the driver.
        """
        browser = stub(browser_stub, folder / "browser")
        browser.with_name("browser.banner").write_text(f"{banner}\n", encoding="utf-8")
        plan = folder / "plan.json"
        plan.write_text(json.dumps({"steps": []}), encoding="utf-8")
        return subprocess.run(["node", str(E2E / driver), str(browser), str(plan)], capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "TMPDIR": str(folder)})

    def test_a_driver_fails_fast_when_the_browser_dies_while_a_command_waits_for_its_answer(self):
        for driver in BANNERS:
            with self.subTest(driver=driver), tempfile.TemporaryDirectory() as tmp:
                done = self.drive(driver, "hub/e2e-dying-browser.sh", Path(tmp), hangs_up=False)
                self.assertNotEqual(done.returncode, 0, done.stdout)
                self.assertIn("browser exited with 3", done.stderr)

    def test_a_driver_leaves_no_profile_of_a_browser_that_still_writes_while_it_shuts_down(self):
        for driver in BANNERS:
            with self.subTest(driver=driver), tempfile.TemporaryDirectory() as tmp:
                done = self.drive(driver, "hub/e2e-late-browser.sh", Path(tmp), hangs_up=True)
                self.assertIn("socket closed", done.stderr)
                ended, patience = Path(tmp) / "browser.ended", time.monotonic() + 10
                while not ended.exists() and time.monotonic() < patience:
                    time.sleep(0.05)
                self.assertTrue(ended.exists())
                self.assertEqual([one.name for one in Path(tmp).glob(f"{Path(driver).stem}-*")], [])

    def test_a_driver_leaves_neither_browser_nor_profile_when_no_session_opens_or_the_browser_ignores_the_first_signal(self):
        for driver, banner in BANNERS.items():
            for why, said in ((f"no debugger at {banner.split(' on ')[1].split('{')[0]}", banner.format(port=closed_port())), ("browser exited with 3", "exit")):
                with self.subTest(driver=driver, why=why), tempfile.TemporaryDirectory() as tmp:
                    done = self.driven(driver, "hub/e2e-stubborn-browser.sh", Path(tmp), said)
                    self.assertIn(why, done.stderr)
                    self.assertFalse(Path("/proc", (Path(tmp) / "browser.pid").read_text().strip()).exists())
                    self.assertEqual([one.name for one in Path(tmp).glob(f"{Path(driver).stem}-*")], [])


if __name__ == "__main__":
    unittest.main()

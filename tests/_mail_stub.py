"""Two small mail servers on the loopback, as client/mail.py speaks to them."""

from __future__ import annotations

import re
import socketserver
import threading

USER, PASSWORD = "ops", "correct horse"


class Smtp(socketserver.StreamRequestHandler):
    def say(self, line: str) -> None:
        self.wfile.write(line.encode() + b"\r\n")

    def taken(self) -> bytes:
        self.say("354 go on")
        lines = []
        while (part := self.rfile.readline()) != b".\r\n":
            lines.append(part.removeprefix(b".") if part.startswith(b"..") else part)
        return b"".join(lines)

    def handle(self) -> None:
        box = self.server.box
        self.say("220 stub")
        to = ""
        while line := self.rfile.readline().decode().strip():
            word = line.split(" ")[0].upper()
            if word == "EHLO":
                self.say("250-stub")
                self.say("250 AUTH PLAIN")
            elif word == "AUTH":
                box.logins.append(line)
                self.say(box.login.format(line))
            elif word == "RCPT":
                to = re.search(r"<(.+?)>", line)[1]
                self.say(box.unknown.format(to.upper()) if to in box.refused else "250 ok")
            elif word == "DATA":
                raw = self.taken()
                if box.lost:
                    return
                box.sent.append((to, raw))
                self.say("250 taken")
            elif word == "QUIT":
                self.say(box.goodbye)
                return
            else:
                self.say("250 ok")


class Imap(socketserver.StreamRequestHandler):
    def say(self, line: bytes) -> None:
        self.wfile.write(line + b"\r\n")

    def search(self, command: str) -> None:
        inbox = self.server.box.inbox
        first = re.search(r"UID (\d+):", command)
        sender = re.search(r'FROM "(.+?)"', command)
        uids = [uid for uid in inbox if not first or uid >= int(first[1])]
        if sender:
            uids = [uid for uid in uids if sender[1].encode() in inbox[uid].partition(b"\r\n\r\n")[0]]
        elif inbox and not uids:
            uids = [max(inbox)]
        self.say(b"* SEARCH " + b" ".join(str(uid).encode() for uid in uids))

    def uid(self, tag: bytes, command: str) -> None:
        box = self.server.box
        if command.startswith("SEARCH"):
            self.search(command)
        else:
            uid = int(command.split(" ")[1])
            raw = box.inbox[uid]
            box.fetched.append((uid, command))
            self.say(f"* 1 FETCH (UID {uid} BODY[]<0> {{{len(raw)}}}".encode())
            self.wfile.write(raw)
            self.say(b")")
        self.say(tag + b" OK done")

    def handle(self) -> None:
        box = self.server.box
        self.say(b"* OK stub")
        while line := self.rfile.readline().strip():
            tag, _, rest = line.partition(b" ")
            word = rest.split(b" ")[0].upper()
            if word == b"UID":
                self.uid(tag, rest[4:].decode())
                continue
            if word == b"CAPABILITY":
                self.say(b"* CAPABILITY IMAP4rev1")
            elif word in (b"SELECT", b"EXAMINE"):
                box.opened.append(word.decode())
                self.say(f"* {len(box.inbox)} EXISTS".encode())
                self.say(f"* OK [UIDVALIDITY {box.life}] life".encode())
            self.say(tag + b" OK done")
            if word == b"LOGOUT":
                return


class MailBox:
    """Args:
        sent: per mail the server took (recipient, its bytes).
        refused: the addresses it answers 550 to.
        login: what it answers to a login, {} for the line it got.
        unknown: what it answers for a refused address, {} for that one.
        down: which of smtp and imap nobody answers.
        lost: whether it hangs up once it has a mail, without a word.
        goodbye: what it answers to QUIT.
        life: the UIDVALIDITY of its inbox.
        inbox: the mails that came in, by their UID.
        opened: how the inbox was opened.
        fetched: (UID, command) of each mail read.
    """

    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes]] = []
        self.logins: list[str] = []
        self.refused: set[str] = set()
        self.down: set[str] = set()
        self.login, self.unknown = "235 in", "550 5.1.1 <{}>: user unknown"
        self.lost, self.goodbye, self.life = False, "221 bye", 7
        self.inbox: dict[int, bytes] = {}
        self.opened: list[str] = []
        self.fetched: list[tuple[int, str]] = []
        self.servers = [self.started(handler) for handler in (Smtp, Imap)]

    def started(self, handler: type) -> socketserver.ThreadingTCPServer:
        server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
        server.daemon_threads = True
        server.box = self
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def config(self) -> dict:
        smtp, imap = (1 if name in self.down else server.server_address[1] for name, server in zip(("smtp", "imap"), self.servers, strict=True))
        return {"address": "hub@example.org", "user": USER, "smtp": f"smtp://127.0.0.1:{smtp}", "imap": f"imap://127.0.0.1:{imap}"}

    def arrive(self, sender: str, subject: str, text: str, headers: dict[str, str]) -> None:
        """Args:
            headers: further ones; a value takes the place of the made-up
                Message-ID or Date, "" leaves it out.
        """
        uid = max(self.inbox, default=0) + 1
        fields = {"From": sender, "Subject": subject, "Message-ID": f"<in-{uid}@example.org>", "Date": "Fri, 01 Jan 2027 10:00:00 +0000", **headers}
        self.inbox[uid] = "\r\n".join([*(f"{name}: {value}" for name, value in fields.items() if value), "", text]).encode()

    def close(self) -> None:
        for server in self.servers:
            server.shutdown()
            server.server_close()

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import unittest
import wave
from pathlib import PurePosixPath
from unittest import mock

import yaml
from hub_case import HubCase
from hub_engines import OPERATOR_VOICE, VOICES, log_rows, wav_bytes
from hub_support import HOST_STATE, HUB, server
from kvb_orchestrator import council, engines, exchange, handler, phrasing

ROW = f"; the operator row {engines.MODEL_ROW} installs it"


def closed_folders(steps: list[str]) -> dict[str, int]:
    """Args:
        steps: the Dockerfile's instructions, one line each.

    Returns:
        Each folder an ADD or COPY creates without the search bit, keyed to that step's index: the target of a
        directory copy, else the target's parent.
    """
    closed: dict[str, int] = {}
    for number, step in enumerate(steps):
        found = re.fullmatch(r"(?:ADD|COPY) .*--chmod=([0-7]{3,4}) (.+) (/\S+)", step)
        if found and not int(found[1], 8) & 0o111:
            target = PurePosixPath(found[3])
            closed[str(target if any((HUB / source).is_dir() for source in found[2].split()) else target.parent)] = number
    return closed


class TestHubSpeech(HubCase):
    def test_voices_come_from_the_models_and_stick_to_their_session(self):
        speech = self.httpd.hub.speech
        self.assertEqual(list(speech.voices), VOICES)
        self.assertEqual((speech.voices["de_DE-solo-medium:0"], speech.voices["en_US-test-high:3"]), (("de_DE-solo-medium", None), ("en_US-test-high", 3)))
        pool = [voice for voice in VOICES if voice != OPERATOR_VOICE]
        self.assertEqual((speech.pool, speech.operator), (pool, OPERATOR_VOICE))
        keys = [f"session-{n}" for n in range(40)] + ["s1", "name:Docs"]
        picked = [engines.voice_of(key, pool, OPERATOR_VOICE) for key in keys]
        self.assertEqual(picked, [pool[int(hashlib.sha256(key.encode()).hexdigest(), 16) % len(pool)] for key in keys])
        self.assertEqual(picked, [speech.voice_of(key) for key in keys])
        self.assertEqual(picked, [engines.voice_of(key, list(pool), OPERATOR_VOICE) for key in keys])
        self.assertEqual(set(picked), set(pool))
        self.assertEqual(speech.voice_of("Operator"), OPERATOR_VOICE)
        self.assertEqual(engines.voice_of("s1", [], OPERATOR_VOICE), OPERATOR_VOICE)
        self.assertEqual(engines.voice_of("s1", [], ""), "")
        with self.assertRaises(server.ToolError):
            engines.Speech(dataclasses.replace(self.engines, operator_voice="en_US-test-high:4"), self.state / "other")
        silent = engines.Speech(dataclasses.replace(self.engines, voices=self.outside, operator_voice="anything"), self.state / "silent")
        self.assertEqual((silent.voice_of("s1"), silent.describe()["operator"], silent.describe()["tts"]), ("", "", False))
        deaf = engines.Speech(dataclasses.replace(self.engines, whisper=self.outside / "missing"), self.state / "deaf")
        self.assertFalse(deaf.describe()["stt"])

    @unittest.skipIf(os.geteuid() == 0, "root searches every directory")
    def test_the_off_state_names_the_missing_part_with_its_path(self):
        self.assertEqual({key: self.httpd.hub.speech.describe()[key] for key in ("tts", "stt", "tts_off", "stt_off")}, {"tts": True, "stt": True, "tts_off": "", "stt_off": ""})
        lone = self.outside / "lone"
        lone.mkdir()
        (lone / "solo.onnx").write_bytes(b"onnx")
        cases = (
            ({"piper": self.outside / "piper"}, "tts_off", f"the Piper executable {self.outside / 'piper'} is missing or not executable"),
            ({"voices": self.outside}, "tts_off", f"the voice directory {self.outside} holds no <model>.onnx voice"),
            ({"voices": lone}, "tts_off", f"the voice config {lone / 'solo.onnx'}.json is missing, unreadable or names no 1 to {engines.SPEAKER_LIMIT} speakers"),
            ({"whisper": self.outside / "whisper-cli"}, "stt_off", f"the whisper.cpp executable {self.outside / 'whisper-cli'} is missing or not executable{ROW}"),
            ({"whisper_model": self.outside / "model.bin"}, "stt_off", f"the whisper.cpp model {self.outside / 'model.bin'} is missing or not readable{ROW}"),
            ({"whisper_model": self.outside}, "stt_off", f"the whisper.cpp model {self.outside} is not a file{ROW}"),
        )
        for number, (change, field, message) in enumerate(cases):
            with self.subTest(change=change):
                state = engines.Speech(dataclasses.replace(self.engines, **change), self.state / f"case-{number}").describe()
                self.assertEqual((state[field[:3]], state[field]), (False, message))
        voices = self.engines.voices
        whisper = self.outside / "whisper" / "whisper-cli"
        whisper.parent.mkdir()
        whisper.write_bytes(self.engines.whisper.read_bytes())
        whisper.chmod(0o755)
        for folder in (voices, whisper.parent):
            folder.chmod(0o644)
            self.addCleanup(folder.chmod, 0o755)
        image = engines.Speech(dataclasses.replace(self.engines, whisper=whisper), self.state / "image").describe()
        self.assertEqual({key: image[key] for key in ("tts", "voices", "operator", "tts_off")}, {"tts": False, "voices": 0, "operator": "", "tts_off": f"the voice directory {voices} is missing or not searchable"})
        self.assertEqual((image["stt"], image["stt_off"]), (False, f"the whisper.cpp executable {whisper} lies under {whisper.parent}, which the hub may not search{ROW}"))
        status, _, body = self.post_json("/api/tts", {"text": "radio check", "voice": OPERATOR_VOICE}, self.guard(self.host))
        self.assertEqual((status, body.decode()), (503, f"speech output is off: the voice directory {voices} is missing or not searchable\n"))

    def test_speech_output_is_guarded_whitelisted_capped_and_cached(self):
        self.host_cpu(10.0, 5)
        good = self.guard(self.host)
        calls = self.engines.scratch / "piper.jsonl"
        cache = self.state / "tts"
        request = {"text": "all stations, this is Docs, board, out", "voice": "en_US-test-high:2"}
        self.hand_out(request["voice"])
        self.hand_out("de_DE-solo-medium:0")
        for headers in ({k: v for k, v in good.items() if k != "X-Kvb-Orchestrator"}, {k: v for k, v in good.items() if k != "Origin"}, {**good, "Origin": "http://evil.example"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.post_json("/api/tts", request, headers)[0], 403)
        for broken in (
            {**request, "voice": "en_US-test-high:4"},
            {**request, "voice": "en_US-test-high:3"},
            {**request, "voice": "zero:0"},
            {**request, "voice": "bad name!:0"},
            {**request, "voice": "broken:0"},
            {**request, "voice": ["en_US-test-high:2"]},
            {**request, "text": "x" * (phrasing.SPEECH_LIMIT + 1)},
            {**request, "text": " \n\t "},
            {**request, "text": "bell \x07 here"},
            {**request, "text": 7},
            {**request, "extra": 1},
            {"text": request["text"]},
        ):
            with self.subTest(broken=broken):
                self.assertEqual(self.post_json("/api/tts", broken, good)[0], 400)
        self.assertEqual(log_rows(calls), [])
        status, headers, body = self.post_json("/api/tts", request, good)
        self.assertEqual((status, headers["content-type"], headers["content-security-policy"]), (200, "audio/wav", exchange.PLAIN_CSP), body)
        with wave.open(io.BytesIO(body)) as reader:
            self.assertEqual((reader.getnchannels(), reader.getframerate(), reader.getnframes()), (1, 22050, len(request["text"]) + 1))
        key = hashlib.sha256(f"{request['voice']}\n{request['text']}".encode()).hexdigest()
        self.assertEqual(sorted(path.name for path in cache.iterdir()), [f"{key}.wav"])
        self.assertEqual(self.post_json("/api/tts", {**request, "text": "  all stations,\nthis is Docs, board, out "}, good)[2], body)
        self.assertEqual(self.post_json("/api/tts", {**request, "text": "x" * phrasing.SPEECH_LIMIT}, good)[0], 200)
        rows = log_rows(calls)
        model = self.engines.voices / "en_US-test-high.onnx"
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["argv"][:5], ["--model", str(model), "--config", f"{model}.json", "--output-file"])
        self.assertEqual(rows[0]["argv"][6:], ["--speaker", "2"])
        self.assertTrue(rows[0]["argv"][5].startswith(f"{cache}/.{key}-"))
        self.assertEqual((rows[0]["text"], rows[0]["tmp"], rows[0]["cwd"]), (f"{request['text']}\n", str(self.engines.scratch), str(self.engines.scratch)))
        self.assertEqual(rows[0]["cores"], sorted(os.sched_getaffinity(0))[-engines.TTS_CORES:])
        self.assertEqual(rows[0]["nice"], 19)
        self.assertEqual(self.post_json("/api/tts", {"text": "solo", "voice": "de_DE-solo-medium:0"}, good)[0], 200)
        self.assertNotIn("--speaker", log_rows(calls)[-1]["argv"])
        status, _, body = self.post_json("/api/tts", {**request, "text": "FAIL now"}, good)
        self.assertEqual(status, 502, body)
        self.assertIn(b"exit code 3", body)
        self.assertEqual([path.name for path in cache.iterdir() if path.name.startswith(".")], [])
        with mock.patch.object(engines, "TTS_KEEP", 2):
            for number in range(3):
                self.assertEqual(self.post_json("/api/tts", {**request, "text": f"line {number}"}, good)[0], 200)
        kept = {hashlib.sha256(f"{request['voice']}\nline {number}".encode()).hexdigest() + ".wav" for number in (1, 2)}
        self.assertEqual({path.name for path in cache.iterdir()}, kept)
        with mock.patch.object(self.httpd.hub.speech, "voices", {}):
            self.assertEqual(self.post_json("/api/tts", request, good)[0], 503)
        self.assertEqual(self.scripts.calls, [])

    def test_speech_input_checks_the_guard_type_size_and_format(self):
        good = self.guard(self.host)
        calls = self.engines.scratch / "whisper.jsonl"
        clip = wav_bytes(1, 2, engines.STT_RATE, b"\x01\x00" * engines.STT_RATE)

        def post(body: bytes, headers: dict[str, str]) -> tuple[int, dict, bytes]:
            return self.call("POST", "/api/stt", body, {**headers, "Content-Type": "audio/wav"})

        for headers in ({k: v for k, v in good.items() if k != "X-Kvb-Orchestrator"}, {k: v for k, v in good.items() if k != "Origin"}, {**good, "Origin": "http://evil.example"}):
            with self.subTest(headers=headers):
                self.assertEqual(post(clip, headers)[0], 403)
        for content_type in ("application/octet-stream", "audio/x-wav", "text/plain", "application/json"):
            with self.subTest(content_type=content_type):
                self.assertEqual(self.call("POST", "/api/stt", clip, {**good, "Content-Type": content_type})[0], 415)
        self.assertEqual(self.call("POST", "/api/stt", clip, good)[0], 415)
        self.assertEqual(self.call("POST", "/api/stt", b"RIFF", {**good, "Content-Type": "audio/wav", "Content-Length": str(engines.INPUT_LIMIT + 1)})[0], 413)
        for broken in (
            b"not a wav",
            wav_bytes(1, 2, 44100, b"\x00\x00" * 100),
            wav_bytes(2, 2, engines.STT_RATE, b"\x00\x00" * 200),
            wav_bytes(1, 1, engines.STT_RATE, b"\x00" * 100),
            wav_bytes(1, 2, engines.STT_RATE, b""),
        ):
            with self.subTest(broken=broken[:40]):
                self.assertEqual(post(broken, good)[0], 400)
        with mock.patch.object(engines, "INPUT_SECONDS", 1):
            self.assertEqual(post(wav_bytes(1, 2, engines.STT_RATE, b"\x00\x00" * (engines.STT_RATE + 1)), good)[0], 400)
        self.assertEqual(log_rows(calls), [])
        status, headers, body = post(clip, good)
        self.assertEqual((status, headers["content-type"]), (200, "application/json"), body)
        self.assertEqual(json.loads(body), {"text": "hello from the mic second line", "language": "en"})
        [row] = log_rows(calls)
        target = PurePosixPath(row["argv"][row["argv"].index("--output-file") + 1])
        argv = ["--model", str(self.engines.whisper_model), "--file", "-", "--output-json", "--output-json-full", "--output-file", str(target), "--language", "auto", "--no-prints", "--suppress-nst"]
        self.assertEqual(row, {"argv": argv, "sha256": hashlib.sha256(clip).hexdigest()})
        self.assertEqual((target.name, str(target.parent.parent)), ("auto", str(self.engines.scratch)))
        long = wav_bytes(1, 2, engines.STT_RATE, b"\x00\x00" * engines.STT_RATE * 40)
        self.assertGreater(len(long), handler.BODY_LIMIT)
        self.assertEqual(post(long, good)[0], 200)
        status, _, body = post(wav_bytes(1, 2, engines.STT_RATE, b"FAIL" * 100), good)
        self.assertEqual(status, 502, body)
        with mock.patch.object(self.httpd.hub.speech, "input_gap", return_value="the whisper.cpp model m is missing or not readable"):
            self.assertEqual(post(clip, good), (503, mock.ANY, b"speech input is off: the whisper.cpp model m is missing or not readable\n"))
        self.assertEqual(self.scripts.calls, [])
        self.assertEqual(self.get("/api/stt")[0], 405)

    def test_the_server_requires_every_engine_argument(self):
        args = {
            "--bind": "127.0.0.1", "--listen-port": "0", "--principal-port": "0", "--public-port": "1", "--council": str(self.council), "--pages": str(self.pages), "--state": str(self.state),
            "--host-state": str(HOST_STATE), "--skills": str(self.outside), "--transcripts": str(self.projects), "--templates": str(HUB / "templates"),
            "--tree-file": str(self.tree_file), "--timers": str(self.timers), "--kept": str(self.kept), "--vendor": str(HUB / "vendor"), "--cleanup": str(self.cleanup), "--offices": str(self.offices),
            "--llm-key-file": os.devnull, "--llm-url": "", "--llm-model": "",
            "--piper": str(self.engines.piper), "--voices": str(self.engines.voices), "--operator-voice": "en_US-test-high:9", "--whisper": str(self.engines.whisper),
            "--whisper-model": str(self.engines.whisper_model), "--scratch": str(self.engines.scratch), "--approvers": str(self.approvers),
            "--speech-url": "", "--speech-key-file": os.devnull,
        }

        def run(given: dict[str, str]) -> subprocess.CompletedProcess:
            argv = [part for pair in given.items() for part in pair]
            return subprocess.run([sys.executable, str(HUB / "server.py"), *argv], capture_output=True, text=True, timeout=60, check=False)

        for name in ("--piper", "--voices", "--operator-voice", "--whisper", "--whisper-model", "--scratch", "--approvers", "--vendor", "--cleanup", "--offices", "--speech-url", "--speech-key-file"):
            with self.subTest(name=name):
                done = run({key: value for key, value in args.items() if key != name})
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn(f"required: {name}", done.stderr)
        done = run(args)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("the operator voice 'en_US-test-high:9' is not installed", done.stderr)
        secret = "op:hunter2"
        done = run({**args, "--operator-voice": OPERATOR_VOICE, "--speech-url": f"https://{secret}@speech.example/v1"})
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("the speech service URL must be http or https with a host and without userinfo", done.stderr)
        self.assertNotIn(secret, done.stderr + done.stdout)
        key_file = self.outside / "speech.key"
        key_file.write_text("sk-plain-http-0123456789\n", encoding="utf-8")
        done = run({**args, "--operator-voice": OPERATOR_VOICE, "--speech-url": "http://svc-ai-speech:8000/v1", "--speech-key-file": str(key_file)})
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("the speech service key travels only over https or to 127.0.0.1, localhost or ::1", done.stderr)
        self.assertNotIn("sk-plain-http", done.stderr + done.stdout)
        done = run({**args, "--operator-voice": OPERATOR_VOICE, "--llm-url": "http://host.docker.internal:4000/v1", "--llm-model": "m", "--llm-key-file": str(key_file)})
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("the model endpoint key travels only over https or to 127.0.0.1, localhost or ::1", done.stderr)
        self.assertNotIn("sk-plain-http", done.stderr + done.stdout)
        key_file.write_text("sk-SECRET-0123\n# rotated 2026-11-13\n", encoding="utf-8")
        for key_path, message in ((key_file, "the speech service key must be printable ASCII without whitespace"), (self.outside, f"the speech service key file {self.outside} is unreadable")):
            with self.subTest(key_path=key_path):
                done = run({**args, "--operator-voice": OPERATOR_VOICE, "--speech-url": "https://speech.example/v1", "--speech-key-file": str(key_path)})
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn(message, done.stderr)
                self.assertNotIn("SECRET", done.stderr + done.stdout)
        for key_path, message in ((key_file, "the model endpoint key must be printable ASCII without whitespace"), (self.outside, f"the model endpoint key file {self.outside} is unreadable")):
            with self.subTest(llm_key_path=key_path):
                done = run({**args, "--operator-voice": OPERATOR_VOICE, "--llm-url": "https://llm.example/v1", "--llm-model": "m", "--llm-key-file": str(key_path)})
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn(message, done.stderr)
                self.assertNotIn("SECRET", done.stderr + done.stdout)


class TestSpeechImage(unittest.TestCase):
    def test_the_hub_never_swaps(self):
        service = yaml.safe_load((HUB / "compose.yml").read_text(encoding="utf-8"))["services"]["hub"]
        self.assertEqual(service["memswap_limit"], service["mem_limit"])

    def test_every_directory_a_chmod_without_search_bit_creates_is_opened_again(self):
        text = (HUB / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
        steps = [" ".join(step.split()) for step in text.splitlines() if step.strip() and not step.lstrip().startswith("#")]
        closed = closed_folders(steps)
        self.assertTrue(closed, "no ADD or COPY step sets a mode without the search bit")
        for folder, number in closed.items():
            with self.subTest(folder=folder):
                opened = (f"RUN find {folder} -type d -exec chmod 0755 {{}} +",)
                self.assertTrue(any(step.startswith(opened) or step.startswith("RUN chmod 0755 ") and folder in step.split()[3:] for step in steps[number + 1 :]), steps[number])


class TestPhraseology(unittest.TestCase):
    def test_every_class_speaks_in_maritime_phraseology(self):
        cases = (
            (("mayday", "Docs", [], "MAYDAY disk full"), "MAYDAY MAYDAY MAYDAY, this is Docs Docs Docs, disk full, over"),
            (("mayday", "Docs", ["Skills"], "mayday, mayday: disk full"), "MAYDAY MAYDAY MAYDAY, this is Docs Docs Docs, disk full, over"),
            (("pan-pan", "Docs", ["Skills"], "PAN-PAN: slow"), "PAN-PAN PAN-PAN PAN-PAN, all stations, this is Docs, slow, over"),
            (("security", "Maintainer", ["Skills", "Docs"], "SECURITE rotate"), "say-cure-ee-tay say-cure-ee-tay say-cure-ee-tay, all stations, this is Maintainer, rotate, over"),
            (("call", "Skills", ["Maintainer"], "ready"), "Maintainer, Maintainer, this is Skills, ready, over"),
            (("post", "Skills", ["Alpha", "Beta"], "ready"), "Alpha and Beta, Alpha and Beta, this is Skills, ready, over"),
            (("call", "Docs", ["Ops"], "MAYDAY is only a word here"), "Ops, Ops, this is Docs, MAYDAY is only a word here, over"),
            (("post", "Skills", [], "lost target"), "all stations, this is Skills, lost target, out"),
            (("newsletter", "Maintainer", [], "board"), "all stations, this is Maintainer, board, out"),
            (("broadcast", "Operator", [], "[kvb-orchestrator msg 0123456789abcdef] deploy now file: /home/op/x.txt"), "all stations, this is Operator, deploy now, out"),
            (("broadcast", "Docs", [], "  two\n lines\t here "), "all stations, this is Docs, two lines here, out"),
            (("broadcast", "", [], "-"), "all stations, this is unknown station, out"),
        )
        for arguments, expected in cases:
            with self.subTest(arguments=arguments):
                self.assertEqual(phrasing.phrase(*arguments), expected)

    def assertSpoken(self, cases: tuple[tuple[str, str], ...]) -> None:
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(phrasing.phrase("broadcast", "Docs", [], text), f"all stations, this is Docs, {expected}, out")

    def test_hashes_spell_in_nato_and_digits_in_icao_only_when_spoken(self):
        self.assertSpoken((
            ("8e180be", "Eight Echo One Eight Ze-ro Bravo Echo"),
            ("42305", "Fow-er Two Tree Ze-ro Fife"),
            ("0123456789", "Ze-ro One Two Tree Fow-er Fife Six Seven Eight Ni-ner"),
            ("fix 8E180BE, PR #1326", "fix Eight Echo One Eight Ze-ro Bravo Echo, PR #One Tree Two Six"),
            ("8e180b decade deadbeef abcdef0", "Eight e One Eight Ze-ro b decade deadbeef Alfa Bravo Charlie Delta Echo Foxtrot Ze-ro"),
        ))
        self.assertEqual(phrasing.pronounced(phrasing.pronounced("8e180be 42305")), phrasing.pronounced("8e180be 42305"))

    def test_times_are_four_digits_and_utc_ends_in_zulu(self):
        self.assertSpoken((
            ("08:15 UTC", "Ze-ro Eight One Fife Zulu"),
            ("23:00 UTC", "Two Tree Ze-ro Ze-ro Zulu"),
            ("08:15Z", "Ze-ro Eight One Fife Zulu"),
            ("0815Z", "Ze-ro Eight One Fife Zulu"),
            ("08:15 Zulu", "Ze-ro Eight One Fife Zulu"),
            ("08:15:30 utc", "Ze-ro Eight One Fife Tree Ze-ro Zulu"),
            ("standup at 14:30", "standup at One Fow-er Tree Ze-ro"),
            ("restart at 9:05.", "restart at Ze-ro Ni-ner Ze-ro Fife."),
            ("08:15 CET", "Ze-ro Eight One Fife CET"),
            ("25:00 later", "Two Fife:Ze-ro Ze-ro later"),
        ))

    def test_dates_and_date_time_groups_speak_as_dtg_in_zulu(self):
        dtg = "One Ze-ro One Fow-er Tree Ze-ro Zulu November Two Six"
        self.assertSpoken((
            ("2026-11-10T14:30Z", dtg),
            ("2026-11-10T14:30:00+00:00", dtg),
            ("2026-11-10T14:30:00.123456+00:00", dtg),
            ("2026-11-10 14:30 UTC", dtg),
            ("10 November 2026, 14:30 UTC", dtg),
            ("2026-11-10T15:30+01:00", dtg),
            ("2026-11-10T09:30-0500", dtg),
            ("2026-11-10T00:30+01:00", "Ze-ro Ni-ner Two Tree Tree Ze-ro Zulu November Two Six"),
            ("2026-01-01T00:30+01:00", "Tree One Two Tree Tree Ze-ro Zulu December Two Fife"),
            ("2026-11-10T14:30", "One Ze-ro One Fow-er Tree Ze-ro November Two Six"),
            ("2026-11-10 14:30 CET", "One Ze-ro One Fow-er Tree Ze-ro November Two Six CET"),
            ("since 2026-11-10.", "since One Ze-ro November Two Six."),
            ("10 November 2026", "One Ze-ro November Two Six"),
            ("1st Nov 2026", "Ze-ro One November Two Six"),
        ))

    def test_a_dot_between_digits_is_decimal(self):
        self.assertSpoken((
            ("release v17.0.0", "release One Seven Decimal Ze-ro Decimal Ze-ro"),
            ("load 3.5.", "load Tree Decimal Fife."),
            ("python3.12", "python Tree Decimal One Two"),
        ))

    def test_paths_speak_as_file_or_folder_in_their_parent(self):
        self.assertSpoken((
            ("/home/k/Repositories/x/skills/kvb-org-radio/scripts/radio.py", "file radio dot py in scripts"),
            ("/tmp/make-test-3.log", "file make test Tree dot log in temp"),
            ("/etc/docker/certs.d/", "folder certs dot d in docker"),
            ("/tmp/gui-playwright-bump", "folder gui playwright bump in temp"),
            ("/tmp", "folder temp"),
            ("/var/tmp/cache_dir", "folder cache dir in tmp"),
            ("(/x.log)", "(file x dot log)"),
            ("~/notes.md", "file notes dot md in home"),
            ("~/a/b", "folder b in a"),
            ("see skills/kvb-org-radio/SKILL.md.", "see file SKILL dot md in kvb org radio."),
            ("/tmp/worktree-8e180be", "folder worktree Eight Echo One Eight Ze-ro Bravo Echo in temp"),
            ("/tmp/report-2026-11-10.md", "file report Two Ze-ro Two Six One One One Ze-ro dot md in temp"),
            ("and/or", "and/or"),
            ("https://example.com/a/b.py", "https://example.com/a/b.py"),
            ("https://github.com/infinito-nexus/core/pull/1326", "https://github.com/infinito-nexus/core/pull/One Tree Two Six"),
        ))

    def test_a_row_with_a_path_and_a_utc_time_reads_in_radio_phraseology(self):
        text = "log /tmp/make-test-3.log since 08:15 UTC, fix 8e180be"
        self.assertEqual(
            phrasing.phrase("call", "Docs", ["Skills"], text),
            "Skills, Skills, this is Docs, log file make test Tree dot log in temp since Ze-ro Eight One Fife Zulu, fix Eight Echo One Eight Ze-ro Bravo Echo, over",
        )
        self.assertEqual(phrasing.pronounced(phrasing.pronounced(text)), phrasing.pronounced(text))

    def test_a_long_row_of_digits_does_not_hold_the_hub(self):
        begin = time.process_time()
        found = phrasing.SPELLED.findall("1" * 40000)
        self.assertEqual(len(found), 40000)
        self.assertLess(time.process_time() - begin, 2)

    def test_a_long_gap_in_a_row_of_the_hub_does_not_hold_the_hub(self):
        begin = time.process_time()
        mark = f"[kvb-orchestrator msg {'0' * 16}]"
        spoken = phrasing.phrase("post", "Docs", [], f"{mark} left{' ' * 200000}{f'{mark} ' * 20000}right file: /tmp/a.md")
        self.assertTrue(spoken.endswith("left right, out"), spoken)
        self.assertEqual(council.agent(f"Docs{' ' * 200000}x"), f"Docs{' ' * 200000}x")
        self.assertEqual(council.agent("Docs  (reviewer)"), "Docs")
        self.assertLess(time.process_time() - begin, 2)

    def test_a_phrase_fits_the_speech_limit_on_one_line(self):
        for cls in council.CLASSES:
            with self.subTest(cls=cls):
                spoken = phrasing.phrase(cls, "n" * 900, ["a\nb " * 300] * 9, "word\n" * 9000)
                self.assertLessEqual(len(spoken), phrasing.SPEECH_LIMIT)
                self.assertTrue(phrasing.SPOKEN_LINE.fullmatch(spoken))
        self.assertTrue(phrasing.phrase("broadcast", "Docs", [], "word " * 300).endswith("word, out"))


if __name__ == "__main__":
    unittest.main()

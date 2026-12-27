from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import docker_support as fixture
from docker_support import docker_policy
from hub_support import signing

DIGEST = "c" * 64


class PolicyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.workspace = self.base / "workspaces" / "jobs" / fixture.JOB_ID
        self.workspace.mkdir(parents=True)
        self.cache = self.base / "cache"
        self.cache.mkdir()
        self.path = fixture.write_policy(self.base / "etc" / "docker-policy.json", ["@workspace", str(self.cache)], [fixture.IMAGE, f"docker.io/library/nginx@sha256:{DIGEST}"])
        self.policy = docker_policy.load(self.path, os.getuid())

    def problem(self, config: dict) -> str | None:
        return docker_policy.config_problem(config, self.policy, self.workspace)


class TestEntries(PolicyCase):
    def test_an_allowed_an_outside_and_an_unpinned_entry(self):
        self.assertIsNone(self.problem(fixture.compose([str(self.workspace / "data"), str(self.cache / "pip")], fixture.IMAGE)))
        self.assertEqual(self.problem(fixture.compose([str(self.workspace), "/var/run/docker.sock"], fixture.IMAGE)),
                         f"service app: bind source /var/run/docker.sock lies outside Quality's allowlist in {self.path}")
        self.assertEqual(self.problem(fixture.compose([], fixture.UNPINNED)), "service app: image 'postgres:16' is not pinned by a sha256 digest")
        self.assertEqual(self.problem(fixture.compose([], fixture.UNLISTED)), f"service app: image {fixture.UNLISTED} is not digest-pinned on Quality's list in {self.path}")

    def test_one_docker_hub_image_compares_equal_in_every_spelling(self):
        for image in (f"nginx@sha256:{DIGEST}", f"nginx:1.27@sha256:{DIGEST}", f"docker.io/library/nginx@sha256:{DIGEST}", f"library/nginx:latest@sha256:{DIGEST}"):
            with self.subTest(image=image):
                self.assertIsNone(self.problem(fixture.compose([], image)))
        self.assertIn("not digest-pinned", self.problem(fixture.compose([], f"ghcr.io/x/nginx@sha256:{DIGEST}")))
        self.assertIn("not digest-pinned", self.problem(fixture.compose([], f"nginx@sha256:{'d' * 64}")))

    def test_a_symlink_in_the_checkout_does_not_carry_a_bind_out_of_the_allowlist(self):
        (self.workspace / "escape").symlink_to("/etc")
        self.assertEqual(self.problem(fixture.compose([str(self.workspace / "escape")], fixture.IMAGE)),
                         f"service app: bind source {self.workspace / 'escape'} lies outside Quality's allowlist in {self.path}")
        self.assertIn("is no absolute path", self.problem(fixture.compose(["relative/data"], fixture.IMAGE)))

    def test_binds_hidden_in_named_volumes_secrets_and_configs_are_checked(self):
        config = {"services": {"app": {"image": fixture.IMAGE}}, "volumes": {"data": {"driver_opts": {"type": "none", "o": "bind", "device": "/home"}}}}
        self.assertEqual(self.problem(config), f"volume data: bind source /home lies outside Quality's allowlist in {self.path}")
        self.assertIsNone(self.problem({**config, "volumes": {"data": {"driver_opts": {"type": "none", "o": "bind", "device": str(self.cache)}}}}))
        for kind in ("secrets", "configs"):
            with self.subTest(kind=kind):
                self.assertEqual(self.problem({"services": {}, kind: {"token": {"file": "/root/.netrc"}}}), f"{kind[:-1]} token: bind source /root/.netrc lies outside Quality's allowlist in {self.path}")

    def test_a_service_built_from_the_signed_checkout_needs_no_pinned_image_but_its_binds_are_checked(self):
        built = {"services": {"app": {"build": {"context": str(self.workspace)}, "image": "job-app"}}}
        self.assertIsNone(self.problem(built))
        built["services"]["app"]["volumes"] = [{"type": "bind", "source": "/", "target": "/host"}]
        self.assertIn("bind source / lies outside", self.problem(built))


class TestFile(PolicyCase):
    def test_a_missing_loose_symlinked_or_malformed_file_refuses_every_job(self):
        cases = []
        missing = self.base / "none" / "docker-policy.json"
        cases.append((missing, "cannot be read"))
        loose = fixture.write_policy(self.base / "loose" / "docker-policy.json", [], [])
        loose.chmod(0o666)
        cases.append((loose, "writable by others"))
        link = self.base / "link" / "docker-policy.json"
        link.parent.mkdir()
        link.symlink_to(self.path)
        cases.append((link, "is a symlink"))
        for name, body in (("keys", '{"version": 1, "bind_sources": [], "images": [], "extra": 1}'), ("version", '{"version": 2, "bind_sources": [], "images": []}'),
                           ("relative", '{"version": 1, "bind_sources": ["data"], "images": []}'), ("tag", '{"version": 1, "bind_sources": [], "images": ["postgres:16"]}'),
                           ("json", "{")):
            bad = self.base / name / "docker-policy.json"
            bad.parent.mkdir()
            bad.write_text(body, encoding="utf-8")
            cases.append((bad, "Quality's Docker policy"))
        for path, words in cases:
            with self.subTest(path=str(path)), self.assertRaisesRegex(signing.Refused, words):
                docker_policy.load(path, os.getuid())

    def test_a_file_of_another_owner_is_refused(self):
        with self.assertRaisesRegex(signing.Refused, f"not owned by uid {os.getuid() + 1}"):
            docker_policy.load(self.path, os.getuid() + 1)


if __name__ == "__main__":
    unittest.main()

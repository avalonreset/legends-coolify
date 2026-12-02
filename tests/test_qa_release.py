"""Independent QA boundaries: transport edges, malformed shapes, output safety.

Probes failure modes the primary suite does not pin, plus regression cover
for the release-checker enhancements. Fixtures that must trip the residue
scanner are assembled at runtime so this file itself stays clean.
"""
import argparse
from contextlib import redirect_stderr
from io import StringIO
import importlib.util
import json
import os
import struct
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from legends_coolify.cli import main, run
from legends_coolify.client import (
    Client, CoolifyError, allowed_path, records, status_summary,
)

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "qa_check_release", ROOT / "scripts" / "check_release.py")
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


def args(command, **kwargs):
    params = {"command": command, "live": False, "uuid": "demo-app", "out": None}
    params.update(kwargs)
    return argparse.Namespace(**params)


def sk_live_fixture():
    return "sk_" + "live_" + "a" * 12


def tailnet_fixture():
    # Synthetic tailnet-style hostname; never a real fingerprint.
    return "node.tail" + "abc123" + ".ts.net"


class TransportEdges(unittest.TestCase):
    def test_token_with_whitespace_rejected(self):
        for token in ("a b", "a\nb", "a\tb", "a\rb", ""):
            with self.assertRaises(CoolifyError, msg=repr(token)):
                Client("https://example.org", token)

    def test_valid_origins_accepted(self):
        for origin in ("https://example.org", "https://example.org/",
                       "https://example.org:8443", "https://coolify.example.com"):
            client = Client(origin, "test-token")
            self.assertEqual(client.timeout, 20)
            self.assertFalse(client.base_url.endswith("/"))

    def test_oversize_body_rejected(self):
        client = Client("https://example.org", "test-token")
        with patch.object(client._opener, "open") as network:
            network.return_value.__enter__.return_value.read.return_value = (
                b"x" * (8 * 1024 * 1024 + 1))
            with self.assertRaisesRegex(CoolifyError, "8 MiB"):
                client.get("/applications")

    def test_non_utf8_body_rejected_without_leak(self):
        client = Client("https://example.org", "test-token")
        with patch.object(client._opener, "open") as network:
            network.return_value.__enter__.return_value.read.return_value = (
                b"\xff\xfe\x00secret-bytes")
            with self.assertRaises(CoolifyError) as caught:
                client.get("/applications")
            self.assertNotIn("secret", str(caught.exception))

    def test_f05_deeply_nested_json_raises_coolify_error_no_traceback(self):
        nested = b"[" * 2000 + b"]" * 2000
        client = Client("https://example.org", "test-token")
        with patch.object(client._opener, "open") as network:
            network.return_value.__enter__.return_value.read.return_value = nested
            with patch(
                "legends_coolify.client.json.loads",
                side_effect=RecursionError("maximum recursion depth exceeded"),
            ):
                with self.assertRaises(CoolifyError):
                    client.get("/applications")
                # /health falls back to text on ValueError/RecursionError rather than crashing.
                health = client.get("/health")
                self.assertIsInstance(health, str)

        err_buf = StringIO()
        fake_opener = MagicMock()
        fake_opener.open.return_value.__enter__.return_value.read.return_value = nested
        fake_opener.open.return_value.__enter__.return_value.headers = {}
        with patch.dict(
            os.environ,
            {"COOLIFY_BASE_URL": "https://example.org", "COOLIFY_API_TOKEN": "test-token"},
        ), patch("legends_coolify.client.build_opener", return_value=fake_opener), patch(
            "legends_coolify.client.json.loads",
            side_effect=RecursionError("maximum recursion depth exceeded"),
        ):
            with redirect_stderr(err_buf):
                code = main(["env", "--uuid", "demo-app"])
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err_buf.getvalue())
        parsed_err = json.loads(err_buf.getvalue())
        self.assertEqual(parsed_err["status"], "error")

    def test_http_error_code_reported_body_omitted(self):
        client = Client("https://example.org", "test-token")
        for code in (401, 403, 404, 500):
            error = HTTPError("https://example.org", code, "reason",
                              {}, StringIO("body-secret"))
            with patch.object(client._opener, "open", side_effect=error):
                with self.assertRaises(CoolifyError) as caught:
                    client.get("/servers")
                self.assertIn(str(code), str(caught.exception))
                self.assertNotIn("secret", str(caught.exception))


class ShapeEdges(unittest.TestCase):
    def test_data_envelope_must_hold_list(self):
        for value in ({"data": {"uuid": "x"}}, {"data": None},
                      {"data": "x"}, {"data": (1, 2)}):
            with self.assertRaises(CoolifyError, msg=repr(value)):
                records(value)

    def test_blank_identifiers_rejected(self):
        from legends_coolify.client import backup_summary, env_summary, summary
        for func, row in ((summary, {"uuid": ""}),
                          (summary, {"uuid": None}),
                          (env_summary, {"key": ""}),
                          (backup_summary, {"uuid": ""})):
            with self.assertRaises(CoolifyError, msg=repr(row)):
                func(row)

    def test_non_string_status_is_unknown_not_crash(self):
        for value in (123, ["running"], {"status": "running"}, True):
            result = status_summary(value)
            self.assertEqual(result["health"], "unknown")
            self.assertFalse(result["running"])
            self.assertFalse(result["stopped"])

    def test_path_case_and_slash_variants_rejected(self):
        for path in ("/health/", "/version/", "/APPLICATIONS",
                     "/Applications", "/SERVERS", "/Health"):
            self.assertFalse(allowed_path(path), repr(path))

    def test_live_doctor_accepts_ok_shapes_only(self):
        from legends_coolify.client import records as _records

        class Fake:
            def __init__(self, health):
                self.health = health

            def get(self, path):
                if path == "/health":
                    return self.health
                return []

        for health in ("OK", "ok", "  OK  ", {"status": "ok"}, {"status": "OK"}):
            options = args("doctor", live=True)
            report = run(options, Fake(health))
            self.assertTrue(report["live_access_verified"], repr(health))
        for health in ("FAIL", "", {}, {"status": "bad"}, {"other": 1}, None, []):
            with self.assertRaises(CoolifyError, msg=repr(health)):
                run(args("doctor", live=True), Fake(health))
        self.assertEqual(_records([]), [])


class OutputSafety(unittest.TestCase):
    def test_missing_parent_dir_is_generic_error(self):
        output = StringIO()
        missing = Path("qa-missing-dir-7f3a") / "report.json"
        self.assertFalse(missing.parent.exists())
        with patch.dict(os.environ, {"COOLIFY_API_TOKEN": "secret-sentinel"}):
            with redirect_stderr(output):
                code = main(["doctor", "--out", str(missing)])
        self.assertEqual(code, 1)
        self.assertNotIn("secret-sentinel", output.getvalue())
        self.assertNotIn("qa-missing-dir", output.getvalue())

    def test_error_message_with_reflected_token_is_scrubbed(self):
        output = StringIO()
        with patch.dict(os.environ, {"COOLIFY_API_TOKEN": "secret-sentinel"}):
            with patch("legends_coolify.cli.run",
                       side_effect=CoolifyError("denied for secret-sentinel")):
                with redirect_stderr(output):
                    code = main(["inventory"])
        self.assertEqual(code, 1)
        self.assertNotIn("secret-sentinel", output.getvalue())

    def test_parent_symlink_and_cfa_refused_on_out(self):
        import tempfile
        from legends_coolify.cli import check_no_symlink_chain, check_not_cfa_protected, preflight_out

        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            sub = base / "parent" / "child"
            sub.mkdir(parents=True)
            report = sub / "report.json"
            orig_islink = os.path.islink

            def fake_islink(p):
                if Path(p).name == "parent":
                    return True
                return orig_islink(p)

            with patch("legends_coolify.cli.os.path.islink", side_effect=fake_islink):
                with self.assertRaisesRegex(CoolifyError, "symlink"):
                    check_no_symlink_chain(report)
                with self.assertRaisesRegex(CoolifyError, "symlink"):
                    preflight_out(report)

            fake_home = base / "home"
            desktop = fake_home / "Desktop"
            desktop.mkdir(parents=True)
            with patch.dict(os.environ, {"USERPROFILE": str(fake_home), "HOME": str(fake_home)}):
                with self.assertRaisesRegex(CoolifyError, "Controlled Folder Access"):
                    check_not_cfa_protected(desktop / "report.json")

    def test_ssrf_and_private_host_guards(self):
        import socket
        from legends_coolify.client import resolve_and_validate_host, validate_target_ip

        # Loopback, unspecified, and link-local metadata are always rejected, even with allow_private_host=True.
        for always_bad in (
            "https://localhost",
            "https://sub.localhost",
            "https://127.0.0.1",
            "https://[::1]",
            "https://0.0.0.0",
            "https://169.254.169.254",
            "https://[fe80::1]",
        ):
            with self.subTest(origin=always_bad):
                with self.assertRaisesRegex(CoolifyError, "loopback|unspecified|link-local"):
                    Client(always_bad, "test-token", allow_private_host=False)
                with self.assertRaisesRegex(CoolifyError, "loopback|unspecified|link-local"):
                    Client(always_bad, "test-token", allow_private_host=True)

        # Private RFC1918, ULA, and Tailscale/CGNAT require allow_private_host=True.
        for private_origin in (
            "https://10.0.0.5",
            "https://172.16.0.10",
            "https://192.168.1.20",
            "https://100.64.1.2",
            "https://[fd00::1]",
            "https://coolify.example.ts.net",
        ):
            with self.subTest(origin=private_origin):
                with self.assertRaisesRegex(CoolifyError, "allow-private-host|COOLIFY_ALLOW_PRIVATE_HOST"):
                    Client(private_origin, "test-token", allow_private_host=False)
                c = Client(private_origin, "test-token", allow_private_host=True)
                self.assertTrue(c.allow_private_host)

        # DNS resolution pinning blocks loopback/link-local always and private unless opted in.
        with patch("legends_coolify.client.socket.getaddrinfo", return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))
        ]):
            with self.assertRaisesRegex(CoolifyError, "link-local"):
                resolve_and_validate_host("coolify.example.com", 443, allow_private_host=True)

        with patch("legends_coolify.client.socket.getaddrinfo", return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.10.0.5", 443))
        ]):
            with self.assertRaisesRegex(CoolifyError, "allow-private-host"):
                resolve_and_validate_host("coolify.example.com", 443, allow_private_host=False)
            infos = resolve_and_validate_host("coolify.example.com", 443, allow_private_host=True)
            self.assertEqual(infos[0][4][0], "10.10.0.5")
        self.assertEqual(str(validate_target_ip("93.184.216.34", allow_private_host=False)), "93.184.216.34")

    def test_f04_ssrf_ipv6_transition_and_broadcast_guards(self):
        from legends_coolify.client import validate_target_ip

        # 6to4, Teredo, NAT64 embedding loopback/link-local, and limited broadcast are always blocked.
        always_blocked = (
            "2002:7f00:0001::1",                       # 6to4 -> 127.0.0.1
            "2002:a9fe:a9fe::1",                       # 6to4 -> 169.254.169.254
            "2001:0000:4136:e378:8000:63bf:80ff:fffe", # Teredo -> client 127.0.0.1
            "2001:0000:a9fe:a9fe:8000:63bf:3fff:fdd2", # Teredo -> server 169.254.169.254
            "64:ff9b::127.0.0.1",                      # NAT64 well-known -> 127.0.0.1
            "64:ff9b::169.254.169.254",                # NAT64 well-known -> 169.254.169.254
            "64:ff9b:1::127.0.0.1",                    # NAT64 local-use -> 127.0.0.1
            "64:ff9b:1::169.254.169.254",              # NAT64 local-use -> 169.254.169.254
            "255.255.255.255",                         # IPv4 limited broadcast
            "::ffff:255.255.255.255",                  # IPv4-mapped broadcast
        )
        for ip_text in always_blocked:
            with self.subTest(ip=ip_text):
                with self.assertRaisesRegex(CoolifyError, "loopback|unspecified|broadcast|link-local"):
                    validate_target_ip(ip_text, allow_private_host=False)
                with self.assertRaisesRegex(CoolifyError, "loopback|unspecified|broadcast|link-local"):
                    validate_target_ip(ip_text, allow_private_host=True)

        # 6to4, NAT64 embedding RFC1918, and local-use NAT64 require allow_private_host=True.
        for private_transition in (
            "2002:0a00:0001::1",        # 6to4 -> 10.0.0.1
            "2002:5db8:d822::1",        # 6to4 -> 93.184.216.34 (deprecated 2002::/16)
            "64:ff9b::10.0.0.1",        # NAT64 -> 10.0.0.1
            "64:ff9b:1::10.0.0.1",      # NAT64 local-use -> 10.0.0.1
        ):
            with self.subTest(ip=private_transition):
                with self.assertRaisesRegex(CoolifyError, "allow-private-host|COOLIFY_ALLOW_PRIVATE_HOST"):
                    validate_target_ip(private_transition, allow_private_host=False)

    def test_f06_gitattributes_enforces_lf_and_binary_images(self):
        raw = (ROOT / ".gitattributes").read_bytes()
        self.assertNotIn(b"\r\n", raw)
        lines = [line.strip() for line in raw.decode("utf-8").splitlines()]
        self.assertIn("* text=auto eol=lf", lines)
        self.assertIn("*.png binary", lines)
        self.assertIn("*.webp binary", lines)


def _clean_png_bytes():
    import zlib

    def chunk(kind, payload):
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", b"\x00" * 13)
        + chunk(b"IDAT", b"\x00")
        + chunk(b"IEND", b"")
    )


def _clean_webp_bytes():
    return b"RIFF\x0c\x00\x00\x00WEBPVP8L\x04\x00\x00\x00\x00\x00\x00\x00"


def minimal_tree(root):
    import hashlib
    skill_bytes = b"# fixture\n"
    skill_sha = hashlib.sha256(skill_bytes).hexdigest()
    for name in CHECK.REQUIRED:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith(".png"):
            target.write_bytes(_clean_png_bytes())
        elif name.endswith(".webp"):
            target.write_bytes(_clean_webp_bytes())
        elif name == "assets/manifest.json":
            target.write_text('{"files": []}\n', encoding="utf-8")
        elif name == "docs/router-provenance.json":
            target.write_text(
                json.dumps({"sha256": skill_sha}) + "\n", encoding="utf-8"
            )
        elif name == "knowledge/coolify/pack.json":
            target.write_text('{"files": []}\n', encoding="utf-8")
        elif name == "routes.json":
            target.write_text('{"read_only": true, "cost_tag": "$0", "routes": []}\n', encoding="utf-8")
        else:
            target.write_bytes(skill_bytes)


class CheckerEnhancements(unittest.TestCase):
    def test_clean_tree_passes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            minimal_tree(root)
            self.assertEqual(CHECK.check(root), [])

    def test_root_flag_scopes_check(self):
        import subprocess
        import sys
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            minimal_tree(root)
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "check_release.py"),
                 "--root", str(root)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("PASS", proc.stdout)

    def test_key_material_files_rejected(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            minimal_tree(root)
            (root / "deploy.key").write_text("key", encoding="utf-8")
            (root / "notes.txt").write_text("plain\n", encoding="utf-8")
            errors = CHECK.check(root)
            self.assertTrue(any("deploy.key" in e for e in errors), errors)
            nested = root / ".integration" / "empire"
            nested.mkdir(parents=True)
            (nested / "pinned.pem").write_text("key", encoding="utf-8")
            self.assertEqual(CHECK.check(root), errors)

    def test_text_suffix_residue_scanned(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            minimal_tree(root)
            (root / "notes.txt").write_text(
                "token " + sk_live_fixture() + "\n", encoding="utf-8")
            (root / "box.tailnet").write_text(tailnet_fixture() + "\n",
                                              encoding="utf-8")
            errors = CHECK.check(root)
            self.assertTrue(any("notes.txt" in e for e in errors), errors)
            # Unknown suffixes stay out of the text scan.
            self.assertFalse(any("box.tailnet" in e for e in errors), errors)

    def test_manifest_mismatch_rejected(self):
        import hashlib
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            minimal_tree(root)
            assets = root / "assets"
            assets.mkdir(exist_ok=True)
            (assets / "a.bin").write_bytes(b"raw-bytes")
            good = {"files": [{"name": "a.bin", "bytes": 9,
                               "sha256": hashlib.sha256(b"raw-bytes").hexdigest()}]}
            (assets / "manifest.json").write_text(json.dumps(good), encoding="utf-8")
            self.assertEqual(CHECK.check(root), [])
            bad = {"files": [{"name": "a.bin", "bytes": 9, "sha256": "0" * 64}]}
            (assets / "manifest.json").write_text(json.dumps(bad), encoding="utf-8")
            errors = CHECK.check(root)
            self.assertTrue(any("hash mismatch" in e for e in errors), errors)

    def test_png_text_chunk_rejected(self):
        import tempfile
        import zlib

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload)))

        clean = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", b"\x00" * 13)
                 + chunk(b"IDAT", b"\x00") + chunk(b"IEND", b""))
        dirty = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", b"\x00" * 13)
                 + chunk(b"tEXt", b"Author\x00someone") + chunk(b"IDAT", b"\x00")
                 + chunk(b"IEND", b""))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            minimal_tree(root)
            (root / "clean.png").write_bytes(clean)
            (root / "dirty.png").write_bytes(dirty)
            self.assertEqual(CHECK.image_metadata_issues(root / "clean.png"), [])
            direct = CHECK.image_metadata_issues(root / "dirty.png")
            self.assertTrue(any("tEXt" in e for e in direct), direct)
            (root / "dirty.png").unlink()
            self.assertEqual(CHECK.check(root), [])
            (root / "dirty.png").write_bytes(dirty)
            errors = CHECK.check(root)
            self.assertTrue(any("tEXt" in e for e in errors), errors)

    def test_webp_exif_rejected(self):
        import tempfile
        clean = b"RIFF\x0c\x00\x00\x00WEBPVP8L\x04\x00\x00\x00\x00\x00\x00\x00"
        exif_payload = b"II*\x00" + b"\x00" * 8
        exif = (b"RIFF" + struct.pack("<I", 4 + 8 + len(exif_payload) + 8 + 4)
                + b"WEBPVP8L\x04\x00\x00\x00\x00\x00\x00\x00"
                + b"EXIF" + struct.pack("<I", len(exif_payload)) + exif_payload)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            minimal_tree(root)
            (root / "clean.webp").write_bytes(clean)
            self.assertEqual(CHECK.check(root), [])
            (root / "dirty.webp").write_bytes(exif)
            errors = CHECK.check(root)
            self.assertTrue(any("EXIF" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()

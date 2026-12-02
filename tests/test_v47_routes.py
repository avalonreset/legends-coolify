"""Hermetic tests for Coolify v4.7.10 / v4.8.0-rc.1 read-only routes, parser, and routes.json."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from legends_coolify import __version__, resources
from legends_coolify.cli import main, run
from legends_coolify.client import (
    Client,
    CoolifyError,
    allowed_path,
    dns_summary,
    extract_collection,
    image_scanning_summary,
    validated_params,
    vulnerability_summary,
)

ROOT = Path(__file__).resolve().parents[1]


class FakeMetaClient:
    def __init__(self, replies, headers=None):
        self.replies = replies
        self.headers = headers or {}
        self.calls = []
        self.params = []

    def get_with_meta(self, path, params=None):
        self.calls.append(path)
        self.params.append(params or {})
        reply = self.replies[path]
        if isinstance(reply, Exception):
            raise reply
        return reply, self.headers.get(path, {})

    def get(self, path, params=None):
        payload, _ = self.get_with_meta(path, params=params)
        return payload


def ns(command, **kwargs):
    base = {
        "command": command,
        "live": False,
        "uuid": None,
        "deployment_uuid": None,
        "application": None,
        "database": None,
        "service": None,
        "page": None,
        "per_page": None,
        "limit": 10,
        "skip": 0,
        "out": None,
    }
    base.update(kwargs)
    return argparse.Namespace(**base)


class V47AllowlistAndParams(unittest.TestCase):
    def test_new_readonly_paths_allowed(self):
        for path in (
            "/vulnerabilities",
            "/applications/app-1/vulnerabilities",
            "/databases/db-1/vulnerabilities",
            "/services/svc-1/vulnerabilities",
            "/servers/srv-1/image-scanning",
            "/dns/zones",
            "/applications/app-1/dns",
            "/services/svc-1/dns",
        ):
            self.assertTrue(allowed_path(path), path)

    def test_mutating_and_unreviewed_siblings_rejected(self):
        for path in (
            "/servers/srv-1/vulnerabilities",
            "/databases/db-1/dns",
            "/applications/app-1/image-scanning",
            "/servers/srv-1/image-scanning/scan",
            "/dns/zones/zone-1",
            "/dns/records",
            "/vulnerabilities/scan",
            "/applications/app-1/exec",
            "/applications/app-1/logs",
            "/services/svc-1/envs",
            "/servers/srv-1",
            "/services/svc-1",
        ):
            self.assertFalse(allowed_path(path), repr(path))

    def test_vulnerability_pagination_params_validated(self):
        self.assertEqual(
            validated_params("/vulnerabilities", {"page": 2, "per_page": 25}),
            {"page": 2, "per_page": 25},
        )
        self.assertEqual(
            validated_params("/applications/app-1/vulnerabilities", {"page": 1}),
            {"page": 1},
        )
        for bad in (
            {"page": 0},
            {"page": -1},
            {"page": True},
            {"per_page": 0},
            {"per_page": 101},
            {"unknown": 1},
        ):
            with self.assertRaises(CoolifyError, msg=repr(bad)):
                validated_params("/vulnerabilities", bad)
        with self.assertRaises(CoolifyError):
            validated_params("/dns/zones", {"page": 1})
        with self.assertRaises(CoolifyError):
            validated_params("/servers/srv-1/image-scanning", {"page": 1})


class ForwardCompatCollectionParser(unittest.TestCase):
    def test_v47_wrapped_data_envelope(self):
        payload = {
            "data": [{"uuid": "v1", "cve": "CVE-2026-0001"}],
            "meta": {"total": 12, "current_page": 1, "last_page": 2},
        }
        parsed = extract_collection(payload)
        self.assertEqual(parsed["envelope_format"], "wrapped:data")
        self.assertEqual(parsed["pagination_source"], "envelope")
        self.assertEqual(parsed["total_count"], 12)
        self.assertTrue(parsed["has_more"])
        self.assertEqual(len(parsed["items"]), 1)

    def test_v47_wrapped_resources_envelope(self):
        payload = {
            "resources": [{"uuid": "app-1", "name": "web", "critical": 0, "high": 1}],
            "total": 1,
        }
        parsed = extract_collection(payload)
        self.assertEqual(parsed["envelope_format"], "wrapped:resources")
        self.assertEqual(parsed["total_count"], 1)
        self.assertFalse(parsed["has_more"])

    def test_v47_wrapped_links_next_marks_has_more(self):
        payload = {
            "data": [{"uuid": "v1"}],
            "links": {"next": "https://coolify.example.com/api/v1/vulnerabilities?page=2"},
        }
        parsed = extract_collection(payload)
        self.assertTrue(parsed["has_more"])
        self.assertIsNone(parsed["total_count"])

    def test_v48_plain_array_with_x_total_count_header(self):
        payload = [{"id": 1, "cve": "CVE-2026-1000"}, {"id": 2, "cve": "CVE-2026-2000"}]
        parsed = extract_collection(payload, headers={"X-Total-Count": "25"})
        self.assertEqual(parsed["envelope_format"], "array")
        self.assertEqual(parsed["pagination_source"], "X-Total-Count")
        self.assertEqual(parsed["total_count"], 25)
        self.assertTrue(parsed["has_more"])
        self.assertEqual(len(parsed["items"]), 2)

    def test_v48_plain_array_final_page_and_missing_or_bad_header(self):
        payload = [{"id": 1}, {"id": 2}]
        done = extract_collection(payload, headers={"x-total-count": "2"})
        self.assertFalse(done["has_more"])
        self.assertEqual(done["total_count"], 2)

        no_hdr = extract_collection(payload, headers={})
        self.assertIsNone(no_hdr["total_count"])
        self.assertFalse(no_hdr["has_more"])
        self.assertIsNone(no_hdr["pagination_source"])

        bad_hdr = extract_collection(payload, headers={"X-Total-Count": "not-a-number"})
        self.assertIsNone(bad_hdr["total_count"])
        self.assertFalse(bad_hdr["has_more"])

    def test_f01_pagination_final_and_past_end_pages_wrapped_findings(self):
        page1 = extract_collection(
            {"findings": [{"id": "f1"}], "pagination": {"page": 1, "per_page": 1, "total": 2}},
            page=1,
            per_page=1,
        )
        self.assertTrue(page1["has_more"])

        page2 = extract_collection(
            {"findings": [{"id": "f2"}], "pagination": {"page": 2, "per_page": 1, "total": 2}},
            page=2,
            per_page=1,
        )
        self.assertEqual(page2["total_count"], 2)
        self.assertFalse(page2["has_more"])

        page3 = extract_collection(
            {"findings": [], "pagination": {"page": 3, "per_page": 1, "total": 2}},
            page=3,
            per_page=1,
        )
        self.assertEqual(page3["total_count"], 2)
        self.assertFalse(page3["has_more"])

        # Empty items must always force has_more=False even with links.next.
        empty_next = extract_collection(
            {"findings": [], "links": {"next": "https://example.org/api/v1/vulnerabilities?page=4"}}
        )
        self.assertFalse(empty_next["has_more"])

    def test_f01_pagination_final_and_past_end_pages_x_total_count(self):
        # Plain array (v4.8.0-rc.1 global route)
        last_arr = extract_collection(
            [{"id": i} for i in range(5)],
            headers={"X-Total-Count": "25"},
            page=2,
            per_page=20,
        )
        self.assertEqual(last_arr["total_count"], 25)
        self.assertFalse(last_arr["has_more"])

        past_arr = extract_collection(
            [],
            headers={"X-Total-Count": "25"},
            page=3,
            per_page=20,
        )
        self.assertEqual(past_arr["total_count"], 25)
        self.assertFalse(past_arr["has_more"])

        # Default per_page=50 when page > 1 and per_page omitted
        default_per_page = extract_collection(
            [{"id": i} for i in range(10)],
            headers={"X-Total-Count": "60"},
            page=2,
        )
        self.assertFalse(default_per_page["has_more"])

        # wrapped:findings + X-Total-Count (v4.8.0-rc.1 scoped route)
        last_wrapped = extract_collection(
            {"findings": [{"id": i} for i in range(5)]},
            headers={"X-Total-Count": "25"},
            page=2,
            per_page=20,
        )
        self.assertEqual(last_wrapped["envelope_format"], "wrapped:findings")
        self.assertEqual(last_wrapped["pagination_source"], "X-Total-Count")
        self.assertFalse(last_wrapped["has_more"])

        past_wrapped = extract_collection(
            {"findings": []},
            headers={"X-Total-Count": "25"},
            page=3,
            per_page=20,
        )
        self.assertFalse(past_wrapped["has_more"])

    def test_invalid_shapes_fail_closed(self):
        for bad in (
            None,
            "error",
            123,
            {},
            {"message": "unauthorized"},
            ["not-a-dict"],
            {"data": "not-a-list"},
            {"resources": ["bad"]},
        ):
            with self.assertRaises(CoolifyError, msg=repr(bad)):
                extract_collection(bad)

    def test_client_get_with_meta_captures_x_total_count(self):
        client = Client("https://example.org", "test-token")
        fake_response = MagicMock()
        fake_response.read.return_value = b'[{"id": "v1", "cve": "CVE-2026-9999"}]'
        fake_response.headers = {"X-Total-Count": "42", "Content-Type": "application/json"}
        fake_ctx = MagicMock()
        fake_ctx.__enter__.return_value = fake_response
        with patch.object(client._opener, "open", return_value=fake_ctx) as network:
            payload, headers = client.get_with_meta("/vulnerabilities", {"page": 1, "per_page": 10})
            req = network.call_args.args[0]
            self.assertEqual(req.method, "GET")
            self.assertEqual(
                req.full_url,
                "https://example.org/api/v1/vulnerabilities?page=1&per_page=10",
            )
            self.assertEqual(req.get_header("User-agent"), "legends-coolify/" + __version__)
        self.assertEqual(payload, [{"id": "v1", "cve": "CVE-2026-9999"}])
        self.assertEqual(headers["x-total-count"], "42")
        self.assertEqual(client.last_headers["x-total-count"], "42")


class VulnerabilitiesCommand(unittest.TestCase):
    def test_unscoped_wrapped_resources_and_secret_stripping(self):
        fake = FakeMetaClient(
            {
                "/vulnerabilities": {
                    "resources": [
                        {
                            "uuid": "app-1",
                            "name": "api",
                            "type": "application",
                            "critical": 1,
                            "high": 3,
                            "password": "secret-sentinel",
                            "logs": "secret-sentinel",
                        }
                    ],
                    "total": 1,
                }
            }
        )
        report = run(ns("vulnerabilities"), fake)
        self.assertEqual(report["scope"], "all")
        self.assertEqual(report["envelope_format"], "wrapped:resources")
        self.assertEqual(report["total_count"], 1)
        self.assertFalse(report["has_more"])
        self.assertEqual(report["vulnerabilities"][0]["counts"], {"critical": 1, "high": 3})
        self.assertIn("v4.6+", report["scope_note"])
        self.assertNotIn("secret-sentinel", json.dumps(report))

    def test_scoped_application_v48_plain_array_with_header(self):
        fake = FakeMetaClient(
            {
                "/applications/app-1/vulnerabilities": [
                    {
                        "id": 99,
                        "cve": "CVE-2026-4242",
                        "severity": "HIGH",
                        "package_name": "openssl",
                        "installed_version": "3.0.1",
                        "fixed_version": "3.0.2",
                        "token": "secret-sentinel",
                    }
                ]
            },
            headers={"/applications/app-1/vulnerabilities": {"X-Total-Count": "15"}},
        )
        report = run(ns("vulnerabilities", application="app-1", page=1, per_page=1), fake)
        self.assertEqual(report["scope"], "application")
        self.assertEqual(report["uuid"], "app-1")
        self.assertEqual(report["envelope_format"], "array")
        self.assertEqual(report["pagination_source"], "X-Total-Count")
        self.assertEqual(report["total_count"], 15)
        self.assertTrue(report["has_more"])
        self.assertEqual(report["vulnerabilities"][0]["cve"], "CVE-2026-4242")
        self.assertEqual(fake.params, [{"page": 1, "per_page": 1}])
        self.assertNotIn("secret-sentinel", json.dumps(report))

    def test_scoped_database_and_service_routes(self):
        fake = FakeMetaClient(
            {
                "/databases/db-1/vulnerabilities": {"data": [{"uuid": "f1", "cve": "CVE-2026-01"}]},
                "/services/svc-1/vulnerabilities": [{"uuid": "f2", "cve": "CVE-2026-02"}],
            }
        )
        db_report = run(ns("vulnerabilities", database="db-1"), fake)
        svc_report = run(ns("vulnerabilities", service="svc-1"), fake)
        self.assertEqual(db_report["scope"], "database")
        self.assertEqual(db_report["uuid"], "db-1")
        self.assertEqual(svc_report["scope"], "service")
        self.assertEqual(svc_report["uuid"], "svc-1")
        self.assertEqual(
            fake.calls,
            ["/databases/db-1/vulnerabilities", "/services/svc-1/vulnerabilities"],
        )

    def test_v473_scoped_findings_envelope_application_and_database(self):
        """BUG-1 regression: live Coolify v4.7.3 scoped vulnerabilities wrapped:findings schema."""
        fake = FakeMetaClient(
            {
                "/applications/app-live-1/vulnerabilities": {
                    "uuid": "app-live-1",
                    "type": "application",
                    "off_reason": "server",
                    "security": None,
                    "images": [],
                    "findings": [],
                    "pagination": {"page": 1, "per_page": 50, "total": 0},
                    "internal_secret": "secret-sentinel",
                },
                "/databases/db-live-1/vulnerabilities": {
                    "uuid": "db-live-1",
                    "type": "database",
                    "off_reason": None,
                    "security": {
                        "status": "vulnerable",
                        "label": "Vulnerable",
                        "action": "Upgrade base image.",
                        "check_reason": None,
                        "problem_count": 2,
                        "exploited_count": 1,
                        "any_exploited": True,
                        "critical_count": 1,
                        "high_count": 1,
                        "medium_count": 0,
                        "eol": False,
                        "checked_at": "2026-12-02T12:00:00Z",
                        "secret_note": "secret-sentinel",
                    },
                    "images": [{"name": "postgres:16"}],
                    "findings": [
                        {
                            "id": "find-1",
                            "cve": "CVE-2026-7777",
                            "severity": "CRITICAL",
                            "package": "libssl3",
                            "installed_version": "3.0.10",
                            "fixed_version": "3.0.15",
                            "raw_log": "secret-sentinel",
                        }
                    ],
                    "pagination": {"page": 1, "per_page": 1, "total": 2},
                },
            }
        )
        app_report = run(ns("vulnerabilities", application="app-live-1"), fake)
        self.assertEqual(app_report["status"], "pass")
        self.assertEqual(app_report["scope"], "application")
        self.assertEqual(app_report["uuid"], "app-live-1")
        self.assertEqual(app_report["envelope_format"], "wrapped:findings")
        self.assertEqual(app_report["pagination_source"], "envelope")
        self.assertEqual(app_report["total_count"], 0)
        self.assertEqual(app_report["returned_count"], 0)
        self.assertFalse(app_report["has_more"])
        self.assertEqual(app_report["off_reason"], "server")
        self.assertIsNone(app_report["security"])
        self.assertEqual(app_report["images_count"], 0)
        self.assertEqual(app_report["pagination"], {"page": 1, "per_page": 50, "total": 0})
        self.assertEqual(app_report["vulnerabilities"], [])
        self.assertNotIn("secret-sentinel", json.dumps(app_report))

        db_report = run(ns("vulnerabilities", database="db-live-1", page=1, per_page=1), fake)
        self.assertEqual(db_report["status"], "pass")
        self.assertEqual(db_report["envelope_format"], "wrapped:findings")
        self.assertEqual(db_report["total_count"], 2)
        self.assertEqual(db_report["returned_count"], 1)
        self.assertTrue(db_report["has_more"])
        self.assertIsNone(db_report["off_reason"])
        self.assertEqual(db_report["images_count"], 1)
        self.assertEqual(db_report["security"]["status"], "vulnerable")
        self.assertEqual(db_report["security"]["critical_count"], 1)
        self.assertTrue(db_report["security"]["any_exploited"])
        self.assertEqual(db_report["vulnerabilities"][0]["cve"], "CVE-2026-7777")
        self.assertNotIn("secret-sentinel", json.dumps(db_report))

    def test_v473_global_vulnerabilities_nested_security_metadata(self):
        """BUG-2 regression: live Coolify v4.7.3 nested security object in /vulnerabilities."""
        fake = FakeMetaClient(
            {
                "/vulnerabilities": {
                    "resources": [
                        {
                            "uuid": "res-db-1",
                            "name": "primary-db",
                            "type": "database",
                            "project_uuid": "proj-1",
                            "environment_uuid": "env-1",
                            "server_uuid": "srv-1",
                            "images": {"update": 0, "total": 1},
                            "security": {
                                "status": "not_checked",
                                "label": "Not checked",
                                "action": "Image scanning is off for this server.",
                                "check_reason": "server",
                                "problem_count": 0,
                                "exploited_count": 0,
                                "any_exploited": False,
                                "critical_count": 0,
                                "high_count": 0,
                                "medium_count": 0,
                                "eol": None,
                                "checked_at": None,
                                "actions": [{"token": "secret-sentinel"}],
                            },
                        },
                        {
                            "uuid": "res-app-2",
                            "name": "web-app",
                            "type": "application",
                            "images": {"update": 1, "total": 2},
                            "security": {
                                "status": "warning",
                                "label": "High issues found",
                                "action": "Rebuild image.",
                                "check_reason": None,
                                "problem_count": 4,
                                "exploited_count": 1,
                                "any_exploited": True,
                                "critical_count": 1,
                                "high_count": 2,
                                "medium_count": 1,
                                "eol": "2026-06-01",
                                "checked_at": "2026-12-02T10:15:00Z",
                            },
                        },
                    ]
                }
            }
        )
        report = run(ns("vulnerabilities"), fake)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["envelope_format"], "wrapped:resources")
        self.assertEqual(report["returned_count"], 2)
        first, second = report["vulnerabilities"]
        self.assertEqual(first["resource_uuid"], "res-db-1")
        self.assertEqual(first["status"], "not_checked")
        self.assertIsNone(first["scanned_at"])
        self.assertEqual(first["security"]["label"], "Not checked")
        self.assertEqual(first["security"]["action"], "Image scanning is off for this server.")
        self.assertEqual(first["security"]["check_reason"], "server")
        self.assertFalse(first["security"]["any_exploited"])
        self.assertEqual(first["counts"], {"critical": 0, "high": 0, "medium": 0, "exploited": 0, "total": 0})
        self.assertEqual(first["images"], {"total": 1, "update": 0})

        self.assertEqual(second["status"], "warning")
        self.assertEqual(second["scanned_at"], "2026-12-02T10:15:00Z")
        self.assertEqual(second["security"]["eol"], "2026-06-01")
        self.assertTrue(second["security"]["any_exploited"])
        self.assertEqual(second["counts"], {"critical": 1, "high": 2, "medium": 1, "exploited": 1, "total": 4})
        self.assertNotIn("secret-sentinel", json.dumps(report))

    def test_vulnerability_missing_identifier_fails(self):
        with self.assertRaises(CoolifyError):
            vulnerability_summary({"severity": "HIGH"})

    def test_f01_cli_passes_page_and_per_page_to_extract_collection(self):
        fake = FakeMetaClient(
            {
                "/applications/app-1/vulnerabilities": {
                    "findings": [{"id": "f21", "display_id": "CVE-2026-0021"}] * 5,
                }
            },
            headers={"/applications/app-1/vulnerabilities": {"X-Total-Count": "25"}},
        )
        report = run(ns("vulnerabilities", application="app-1", page=2, per_page=20), fake)
        self.assertEqual(report["total_count"], 25)
        self.assertEqual(report["returned_count"], 5)
        self.assertFalse(report["has_more"])

    def test_f02_upstream_finding_schema_and_fallbacks(self):
        upstream_finding = {
            "id": "GHSA-xxxx-yyyy-zzzz",
            "display_id": "CVE-2026-12345",
            "aliases": ["CVE-2026-12345", "GHSA-xxxx-yyyy-zzzz"],
            "title": "Out-of-bounds read in libssl",
            "severity": "Critical",
            "package": "libssl3",
            "version": "3.0.11-1~deb12u2",
            "package_type": "deb",
            "fixed_in": "3.0.15-1~deb12u1",
            "state": "fixed",
            "ignore": False,
            "kev": True,
            "epss": 0.91,
            "risk": 9.5,
            "cvss_score": 9.8,
            "advisory_url": "https://nvd.nist.gov/vuln/detail/CVE-2026-12345",
            "image_ref": "ghcr.io/example/app:sha-abc123",
            "owner_uuid": "app-owner-1",
            "raw_scanner_env": "secret-sentinel",
        }
        parsed = vulnerability_summary(upstream_finding)
        self.assertEqual(parsed["id"], "GHSA-xxxx-yyyy-zzzz")
        self.assertEqual(parsed["cve"], "CVE-2026-12345")
        self.assertEqual(parsed["severity"], "Critical")
        self.assertEqual(parsed["package"], "libssl3")
        self.assertEqual(parsed["installed_version"], "3.0.11-1~deb12u2")
        self.assertEqual(parsed["fixed_version"], "3.0.15-1~deb12u1")
        self.assertEqual(parsed["status"], "fixed")
        self.assertEqual(parsed["image"], "ghcr.io/example/app:sha-abc123")
        self.assertEqual(parsed["resource_uuid"], "app-owner-1")
        self.assertTrue(parsed["kev"])
        self.assertEqual(parsed["cvss_score"], 9.8)
        self.assertEqual(parsed["package_type"], "deb")
        self.assertEqual(parsed["title"], "Out-of-bounds read in libssl")
        self.assertEqual(parsed["advisory_url"], "https://nvd.nist.gov/vuln/detail/CVE-2026-12345")
        self.assertNotIn("secret-sentinel", json.dumps(parsed))

        camel = vulnerability_summary(
            {
                "id": "adv-2",
                "displayId": "CVE-2026-22222",
                "package": "curl",
                "version": "8.4.0",
                "fixedIn": "8.5.0",
                "fixState": "not-fixed",
                "kev": False,
                "cvssScore": 7.5,
            }
        )
        self.assertEqual(camel["cve"], "CVE-2026-22222")
        self.assertEqual(camel["fixed_version"], "8.5.0")
        self.assertEqual(camel["status"], "not-fixed")
        self.assertFalse(camel["kev"])
        self.assertEqual(camel["cvss_score"], 7.5)

        via_aliases = vulnerability_summary(
            {"id": "GHSA-9999", "aliases": ["GHSA-9999", "CVE-2026-33333"], "package": "zlib"}
        )
        self.assertEqual(via_aliases["cve"], "CVE-2026-33333")

        via_id = vulnerability_summary({"id": "CVE-2026-44444", "package": "expat"})
        self.assertEqual(via_id["cve"], "CVE-2026-44444")

    def test_cli_mutually_exclusive_and_bounds(self):
        for argv in (
            ["vulnerabilities", "--application", "a", "--database", "b"],
            ["vulnerabilities", "--page", "0"],
            ["vulnerabilities", "--per-page", "101"],
        ):
            with redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    main(argv)
            self.assertEqual(caught.exception.code, 2)


class ImageScanningCommand(unittest.TestCase):
    def test_server_config_object_and_secret_stripping(self):
        fake = FakeMetaClient(
            {
                "/servers/srv-1/image-scanning": {
                    "enabled": True,
                    "scanner": "trivy",
                    "schedule": "0 3 * * *",
                    "status": "ok",
                    "summary": {"critical": 0, "high": 2, "medium": 5},
                    "scans": [{"id": "s1", "image": "nginx:1.27", "status": "completed", "critical": 0}],
                    "registry_password": "secret-sentinel",
                    "logs": "secret-sentinel",
                }
            }
        )
        report = run(ns("image-scanning", uuid="srv-1"), fake)
        self.assertEqual(report["server_uuid"], "srv-1")
        self.assertTrue(report["image_scanning"]["enabled"])
        self.assertEqual(report["image_scanning"]["scanner"], "trivy")
        self.assertEqual(report["image_scanning"]["counts"], {"critical": 0, "high": 2, "medium": 5})
        self.assertEqual(len(report["image_scanning"]["scans"]), 1)
        self.assertNotIn("secret-sentinel", json.dumps(report))

    def test_wrapped_and_v48_array_shapes(self):
        wrapped = image_scanning_summary({"data": {"is_image_scanning_enabled": False, "status": "disabled"}})
        self.assertEqual(wrapped["envelope_format"], "wrapped:data")
        self.assertFalse(wrapped["enabled"])

        arr = image_scanning_summary(
            [{"id": "s1", "image": "app:1", "status": "finished"}],
            headers={"X-Total-Count": "5"},
        )
        self.assertEqual(arr["envelope_format"], "array")
        self.assertEqual(arr["total_count"], 5)
        self.assertTrue(arr["has_more"])
        self.assertEqual(arr["scans"][0]["image"], "app:1")

    def test_v473_syft_grype_image_scanning_schema(self):
        """BUG-3 regression: live Coolify v4.7.3 Syft+Grype image-scanning payload."""
        live_disabled = {
            "is_image_scan_enabled": False,
            "image_scan_memory_mb": 1024,
            "image_scan_syft_timeout": 600,
            "image_scan_grype_timeout": 600,
            "image_scan_cpus": 1,
            "scanner_state": None,
            "scanner_failed_step": None,
            "scanner_built_at": None,
            "scanner_disk_used_bytes": None,
            "registry_token": "secret-sentinel",
        }
        fake = FakeMetaClient({"/servers/srv-live/image-scanning": live_disabled})
        report = run(ns("image-scanning", uuid="srv-live"), fake)
        self.assertEqual(report["status"], "pass")
        scan = report["image_scanning"]
        self.assertEqual(scan["envelope_format"], "object")
        self.assertFalse(scan["enabled"])
        self.assertIsNone(scan["status"])
        self.assertEqual(scan["image_scan_memory_mb"], 1024)
        self.assertEqual(scan["image_scan_cpus"], 1)
        self.assertEqual(scan["image_scan_syft_timeout"], 600)
        self.assertEqual(scan["image_scan_grype_timeout"], 600)
        self.assertIsNone(scan["scanner_state"])
        self.assertIsNone(scan["scanner_failed_step"])
        self.assertIsNone(scan["scanner_built_at"])
        self.assertIsNone(scan["scanner_disk_used_bytes"])
        self.assertNotIn("secret-sentinel", json.dumps(report))

        live_enabled = image_scanning_summary(
            {
                "is_image_scan_enabled": True,
                "image_scan_memory_mb": 2048,
                "image_scan_syft_timeout": 900,
                "image_scan_grype_timeout": 900,
                "image_scan_cpus": 1.5,
                "scanner_state": "ready",
                "scanner_failed_step": None,
                "scanner_built_at": "2026-12-01T08:00:00Z",
                "scanner_disk_used_bytes": 524288000,
                "ssh_private_key": "secret-sentinel",
            }
        )
        self.assertTrue(live_enabled["enabled"])
        self.assertEqual(live_enabled["status"], "ready")
        self.assertEqual(live_enabled["scanner_state"], "ready")
        self.assertEqual(live_enabled["image_scan_cpus"], 1.5)
        self.assertEqual(live_enabled["scanner_built_at"], "2026-12-01T08:00:00Z")
        self.assertEqual(live_enabled["scanner_disk_used_bytes"], 524288000)
        self.assertNotIn("secret-sentinel", json.dumps(live_enabled))

    def test_f07_image_rescan_days_whitelisted(self):
        v48 = image_scanning_summary(
            {
                "is_image_scan_enabled": True,
                "image_rescan_days": 7,
                "scanner_state": "ready",
                "secret_token": "secret-sentinel",
            }
        )
        self.assertEqual(v48["image_rescan_days"], 7)
        self.assertNotIn("secret-sentinel", json.dumps(v48))

        disabled_rescan = image_scanning_summary({"image_rescan_days": 0})
        self.assertEqual(disabled_rescan["image_rescan_days"], 0)

    def test_unexpected_image_scanning_shape_fails(self):
        for bad in ({}, {"message": "not found"}, None, "ok", {"data": "bad"}):
            with self.assertRaises(CoolifyError, msg=repr(bad)):
                image_scanning_summary(bad)

    def test_cli_accepts_server_alias(self):
        out = StringIO()
        with patch("legends_coolify.cli.run", return_value={"status": "pass", "server_uuid": "srv-9"}) as mock_run:
            with redirect_stdout(out):
                code = main(["image-scanning", "--server", "srv-9"])
        self.assertEqual(code, 0)
        self.assertEqual(mock_run.call_args.args[0].uuid, "srv-9")


class DnsCommand(unittest.TestCase):
    def test_dns_zones_wrapped_and_single_writer_boundary(self):
        fake = FakeMetaClient(
            {
                "/dns/zones": {
                    "zones": [
                        {
                            "id": "z1",
                            "name": "example.com",
                            "provider": "cloudflare",
                            "status": "active",
                            "api_token": "secret-sentinel",
                        }
                    ],
                    "total": 1,
                }
            }
        )
        report = run(ns("dns"), fake)
        self.assertEqual(report["scope"], "zones")
        self.assertEqual(report["envelope_format"], "wrapped:zones")
        self.assertEqual(report["dns"][0]["name"], "example.com")
        self.assertIn("legends-cloudflare", report["single_writer_boundary"])
        self.assertNotIn("secret-sentinel", json.dumps(report))

    def test_dns_v48_plain_array_with_header(self):
        fake = FakeMetaClient(
            {
                "/dns/zones": [{"id": "z1", "name": "a.example.com", "provider": "cloudflare"}],
            },
            headers={"/dns/zones": {"X-Total-Count": "3"}},
        )
        report = run(ns("dns"), fake)
        self.assertEqual(report["envelope_format"], "array")
        self.assertEqual(report["total_count"], 3)
        self.assertTrue(report["has_more"])

    def test_dns_application_object_and_service_records(self):
        fake = FakeMetaClient(
            {
                "/applications/app-1/dns": {
                    "fqdn": "app.example.com",
                    "status": "verified",
                    "provider": "cloudflare",
                    "proxied": True,
                    "secret": "secret-sentinel",
                },
                "/services/svc-1/dns": {
                    "records": [
                        {"id": "r1", "name": "svc.example.com", "type": "CNAME", "target": "edge.example.com", "ttl": 300}
                    ]
                },
            }
        )
        app_report = run(ns("dns", application="app-1"), fake)
        svc_report = run(ns("dns", service="svc-1"), fake)
        self.assertEqual(app_report["scope"], "application")
        self.assertEqual(app_report["envelope_format"], "object")
        self.assertEqual(app_report["dns"][0]["name"], "app.example.com")
        self.assertTrue(app_report["dns"][0]["proxied"])
        self.assertNotIn("secret-sentinel", json.dumps(app_report))
        self.assertEqual(svc_report["scope"], "service")
        self.assertEqual(svc_report["envelope_format"], "wrapped:records")
        self.assertEqual(svc_report["dns"][0]["ttl"], 300)

    def test_v473_dns_hostnames_envelope_application_and_service(self):
        """BUG-4 regression: live Coolify v4.7.3 /applications/{uuid}/dns hostnames schema."""
        fake = FakeMetaClient(
            {
                "/applications/app-live/dns": {
                    "default_address": "198.51.100.10",
                    "public_addresses": ["198.51.100.10", "198.51.100.11"],
                    "hostnames": [
                        {
                            "hostname": "app.example.com",
                            "providers": [],
                            "records": [],
                        }
                    ],
                    "provider_api_token": "secret-sentinel",
                },
                "/services/svc-live/dns": {
                    "default_address": "198.51.100.20",
                    "public_addresses": ["198.51.100.20"],
                    "hostnames": [
                        {
                            "hostname": "svc.example.com",
                            "providers": [
                                {"id": "p1", "name": "cf-main", "provider": "cloudflare", "api_token": "secret-sentinel"}
                            ],
                            "records": [
                                {
                                    "id": "r1",
                                    "name": "svc.example.com",
                                    "type": "A",
                                    "target": "198.51.100.20",
                                    "proxied": True,
                                    "ttl": 300,
                                    "auth_key": "secret-sentinel",
                                }
                            ],
                        }
                    ],
                },
            }
        )
        app_report = run(ns("dns", application="app-live"), fake)
        self.assertEqual(app_report["status"], "pass")
        self.assertEqual(app_report["scope"], "application")
        self.assertEqual(app_report["uuid"], "app-live")
        self.assertEqual(app_report["envelope_format"], "wrapped:hostnames")
        self.assertEqual(app_report["default_address"], "198.51.100.10")
        self.assertEqual(app_report["public_addresses"], ["198.51.100.10", "198.51.100.11"])
        self.assertEqual(app_report["returned_count"], 1)
        self.assertEqual(app_report["dns"][0]["name"], "app.example.com")
        self.assertEqual(app_report["dns"][0]["providers"], [])
        self.assertEqual(app_report["dns"][0]["records"], [])
        self.assertNotIn("secret-sentinel", json.dumps(app_report))

        svc_report = run(ns("dns", service="svc-live"), fake)
        self.assertEqual(svc_report["status"], "pass")
        self.assertEqual(svc_report["envelope_format"], "wrapped:hostnames")
        self.assertEqual(svc_report["dns"][0]["name"], "svc.example.com")
        self.assertEqual(
            svc_report["dns"][0]["providers"],
            [{"id": "p1", "name": "cf-main", "provider": "cloudflare"}],
        )
        self.assertEqual(svc_report["dns"][0]["records"][0]["target"], "198.51.100.20")
        self.assertTrue(svc_report["dns"][0]["records"][0]["proxied"])
        self.assertNotIn("secret-sentinel", json.dumps(svc_report))

    def test_dns_missing_identifier_fails(self):
        with self.assertRaises(CoolifyError):
            dns_summary({"status": "active"})

    def test_f03_upstream_dns_zones_and_resource_status_schemas(self):
        fake = FakeMetaClient(
            {
                "/dns/zones": [
                    {
                        "zone": "example.com",
                        "account_name": "Acme Cloud",
                        "integration_token_uuid": "tok-uuid-1",
                        "integration_token_name": "Prod Cloudflare",
                        "managed_records_count": 3,
                        "api_token": "secret-sentinel",
                    },
                    {
                        "zone": "staging.example.com",
                        "account_name": None,
                        "integration_token_uuid": "tok-uuid-2",
                        "integration_token_name": "Staging Cloudflare",
                        "managed_records_count": 0,
                    },
                ],
                "/applications/app-cf/dns": {
                    "default_address": "198.51.100.42",
                    "public_addresses": ["198.51.100.42"],
                    "hostnames": [
                        {
                            "hostname": "app.example.com",
                            "providers": [
                                {
                                    "integration_token_uuid": "tok-uuid-1",
                                    "integration_token_name": "Prod Cloudflare",
                                    "zone": "example.com",
                                    "automatic_dns": True,
                                    "proxied_dns": False,
                                    "secret_token": "secret-sentinel",
                                }
                            ],
                            "records": [
                                {
                                    "uuid": "rec-uuid-1",
                                    "hostname": "app.example.com",
                                    "type": "A",
                                    "address": "198.51.100.42",
                                    "owned": True,
                                    "integration_token_uuid": "tok-uuid-1",
                                    "api_key": "secret-sentinel",
                                }
                            ],
                        }
                    ],
                },
            }
        )
        zones_report = run(ns("dns"), fake)
        self.assertEqual(zones_report["envelope_format"], "array")
        z0, z1 = zones_report["dns"]
        self.assertEqual(z0["name"], "example.com")
        self.assertEqual(z0["account_name"], "Acme Cloud")
        self.assertEqual(z0["integration_token_uuid"], "tok-uuid-1")
        self.assertEqual(z0["integration_token_name"], "Prod Cloudflare")
        self.assertEqual(z0["managed_records_count"], 3)
        self.assertIn("account_name", z1)
        self.assertIsNone(z1["account_name"])
        self.assertEqual(z1["managed_records_count"], 0)
        self.assertNotIn("secret-sentinel", json.dumps(zones_report))

        app_report = run(ns("dns", application="app-cf"), fake)
        host = app_report["dns"][0]
        self.assertEqual(host["name"], "app.example.com")
        self.assertEqual(
            host["providers"],
            [
                {
                    "zone": "example.com",
                    "integration_token_uuid": "tok-uuid-1",
                    "integration_token_name": "Prod Cloudflare",
                    "automatic_dns": True,
                    "proxied_dns": False,
                }
            ],
        )
        rec = host["records"][0]
        self.assertEqual(rec["id"], "rec-uuid-1")
        self.assertEqual(rec["name"], "app.example.com")
        self.assertEqual(rec["type"], "A")
        self.assertEqual(rec["target"], "198.51.100.42")
        self.assertTrue(rec["owned"])
        self.assertEqual(rec["integration_token_uuid"], "tok-uuid-1")
        self.assertNotIn("secret-sentinel", json.dumps(app_report))

        # Direct dns_summary with address and owned
        direct = dns_summary(
            {
                "uuid": "rec-2",
                "hostname": "direct.example.com",
                "type": "A",
                "address": "203.0.113.5",
                "owned": False,
                "integration_token_uuid": "tok-uuid-9",
            }
        )
        self.assertEqual(direct["target"], "203.0.113.5")
        self.assertFalse(direct["owned"])
        self.assertEqual(direct["integration_token_uuid"], "tok-uuid-9")

    def test_cli_dns_targets_mutually_exclusive(self):
        with redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as caught:
                main(["dns", "--application", "a", "--service", "b"])
        self.assertEqual(caught.exception.code, 2)


class RoutesCatalogAndPackIntegrity(unittest.TestCase):
    def test_routes_json_contract_and_allowlist_alignment(self):
        routes_path = ROOT / "routes.json"
        self.assertTrue(routes_path.is_file())
        data = json.loads(routes_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], "legends.routes/v1")
        self.assertEqual(data["module"], "legends-coolify")
        self.assertEqual(data["version"], __version__)
        self.assertTrue(data["read_only"])
        self.assertEqual(data["cost_tag"], "$0")
        self.assertEqual(data["cost_usd"], 0)
        self.assertEqual(data["upstream_coolify_target"], "v4.7.10")
        self.assertIn("v4.8.0-rc.1", data["forward_compatible_with"])

        commands = {entry["command"] for entry in data["routes"]}
        for required_cmd in (
            "doctor",
            "resources",
            "inventory",
            "health",
            "env --uuid <uuid>",
            "backups --uuid <uuid>",
            "plan --uuid <uuid>",
            "deployments",
            "vulnerabilities",
            "vulnerabilities --application <uuid>",
            "vulnerabilities --database <uuid>",
            "vulnerabilities --service <uuid>",
            "image-scanning --uuid <server-uuid>",
            "dns",
            "dns --application <uuid>",
            "dns --service <uuid>",
        ):
            self.assertIn(required_cmd, commands)

        for entry in data["routes"]:
            self.assertTrue(entry["read_only"], entry)
            self.assertEqual(entry["cost_tag"], "$0", entry)
            self.assertEqual(entry["cost_usd"], 0, entry)
            self.assertIn(entry["method"], ("GET", "OFFLINE"), entry)
            self.assertIn(entry["required_ability"], ("none", "read"), entry)
            self.assertFalse(entry["sensitive_ability_required"], entry)
            endpoint = entry["endpoint"]
            if endpoint is None or "|" in endpoint:
                continue
            rel = endpoint.removeprefix("/api/v1") if endpoint.startswith("/api/v1") else endpoint.removeprefix("/api")
            sample = rel.replace("{uuid}", "demo-uuid")
            self.assertTrue(allowed_path(sample), f"routes.json endpoint not in allowlist: {endpoint} -> {sample}")

        by_cmd = {entry["command"]: entry for entry in data["routes"]}
        self.assertIn("pagination_notes", by_cmd["vulnerabilities"])
        for scoped_vuln in (
            "vulnerabilities --application <uuid>",
            "vulnerabilities --database <uuid>",
            "vulnerabilities --service <uuid>",
        ):
            self.assertIn("wrapped:findings", by_cmd[scoped_vuln]["response_formats"])
            self.assertIn("wrapped:findings+X-Total-Count", by_cmd[scoped_vuln]["response_formats"])
        for scoped_dns in ("dns --application <uuid>", "dns --service <uuid>"):
            self.assertIn("wrapped:hostnames", by_cmd[scoped_dns]["response_formats"])
        self.assertEqual(by_cmd["dns"]["required_role"], "admin_or_owner")
        self.assertIn("admin or owner", by_cmd["dns"]["description"])
        self.assertEqual(by_cmd["image-scanning --uuid <server-uuid>"]["required_role"], "admin_or_owner")
        self.assertIn("admin or owner", by_cmd["image-scanning --uuid <server-uuid>"]["description"])
        self.assertIn("image_rescan_days", by_cmd["image-scanning --uuid <server-uuid>"]["description"])

    def test_knowledge_pack_checkout_resolves_and_matches_version(self):
        found = resources.resolve()
        self.assertTrue(found["complete"], found.get("note"))
        self.assertEqual(found["manifest"]["version"], __version__)
        self.assertEqual(found["verified_files"], len(found["manifest"]["files"]))


if __name__ == "__main__":
    unittest.main()

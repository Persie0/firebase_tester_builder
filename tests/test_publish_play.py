"""Exercise the actual shared uploader using a mocked Google Play service."""

import importlib.util
import json
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import httplib2
from google.auth.credentials import AnonymousCredentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("publish_play", REPO / ".github/scripts/publish_play.py")
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


def error(message, status=400):
    return HttpError(httplib2.Response({"status": str(status)}),
                     json.dumps({"error": {"message": message}}).encode())


class PublishPlayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bundle = Path(temp.name) / "app.aab"
        self.bundle.write_bytes(b"bundle")
        self.service = Mock()
        self.edits = self.service.edits.return_value
        self.edits.insert.return_value.execute.return_value = {"id": "test-edit"}
        self.edits.bundles.return_value.upload.return_value.next_chunk.return_value = (
            None, {"versionCode": 12},
        )
        self.edits.commit.return_value.execute.return_value = {"id": "test-edit"}

    def publish(self, track="internal"):
        publisher.publish(self.service, "com.example", self.bundle, track)

    def test_automatic_review_omits_parameter_and_preserves_track(self):
        self.publish()
        self.edits.commit.assert_called_once_with(packageName="com.example", editId="test-edit")
        self.edits.tracks.return_value.update.assert_called_once_with(
            packageName="com.example", editId="test-edit", track="internal",
            body={"track": "internal", "releases": [
                {"status": "completed", "versionCodes": ["12"]},
            ]},
        )

    def test_manual_review_only_for_explicit_requirement_same_edit(self):
        self.edits.commit.return_value.execute.side_effect = [
            error("Changes cannot be sent for review automatically. Please set the query parameter changesNotSentForReview to true."),
            {"id": "test-edit"},
        ]
        self.publish()
        self.assertEqual(self.edits.commit.call_count, 2)
        self.assertEqual(self.edits.commit.call_args.kwargs, {
            "packageName": "com.example", "editId": "test-edit", "changesNotSentForReview": True,
        })
        self.edits.bundles.return_value.upload.assert_called_once()
        self.edits.tracks.return_value.update.assert_called_once()

    def test_other_commit_errors_do_not_retry(self):
        for message in (
            "Changes are sent for review automatically. The query parameter changesNotSentForReview must not be set.",
            "Invalid app signing key", "You already have changes in review.",
        ):
            self.edits.commit.reset_mock()
            self.edits.commit.return_value.execute.side_effect = error(message)
            with self.assertRaises(HttpError):
                self.publish()
            self.edits.commit.assert_called_once()

    def test_internal_sharing_does_not_create_track_edit(self):
        sharing = self.service.internalappsharingartifacts.return_value
        sharing.uploadbundle.return_value.next_chunk.return_value = (
            None, {"downloadUrl": "https://example.com/artifact"},
        )
        self.publish("internalsharing")
        self.service.edits.assert_not_called()
        sharing.uploadbundle.assert_called_once()

    def test_google_client_really_omits_query_parameter(self):
        client = build("androidpublisher", "v3", credentials=AnonymousCredentials(), cache_discovery=False)
        request = client.edits().commit(packageName="com.example", editId="test-edit")
        self.assertNotIn("changesNotSentForReview", parse_qs(urlparse(request.uri).query))
        manual = client.edits().commit(packageName="com.example", editId="test-edit",
                                       changesNotSentForReview=True)
        self.assertEqual(parse_qs(urlparse(manual.uri).query)["changesNotSentForReview"], ["true"])
        # Also validate the discovery resource and resumable upload support.
        media = publisher.MediaFileUpload(str(self.bundle), resumable=True, mimetype="application/octet-stream")
        client.internalappsharingartifacts().uploadbundle(packageName="com.example", media_body=media)
        client.edits().bundles().upload(packageName="com.example", editId="test-edit", media_body=media)

    def test_play_transport_allows_slow_bundle_processing(self):
        client = publisher.build_service(AnonymousCredentials())
        self.assertEqual(client._http.http.timeout, 300)
        self.assertNotIn(308, client._http.http.redirect_codes)
        self.assertIn(302, client._http.http.redirect_codes)

    def test_real_transport_handles_308_without_location(self):
        # Exercise the real httplib2 redirect logic, not a mock of its
        # request() method: a normal non-final upload has no Location header.
        received = []

        class UploadHandler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                self.send_response(200)
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/session")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_PUT(self):
                data = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((self.headers["Content-Range"], data))
                if len(received) == 1:
                    self.send_response(308)
                    self.send_header("Range", "bytes=0-2")
                    body = b""
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    body = b'{"versionCode": 12}'
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with ThreadingHTTPServer(("127.0.0.1", 0), UploadHandler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                client = publisher.build_service(AnonymousCredentials())
                media = publisher.MediaFileUpload(
                    str(self.bundle), resumable=True, mimetype="application/octet-stream",
                    chunksize=3,
                )
                request = client.edits().bundles().upload(packageName="com.example",
                                                          editId="test-edit", media_body=media)
                request.uri = f"http://127.0.0.1:{server.server_port}/upload"
                # Bypass any environment proxy for this loopback-only test.
                request.http.http.proxy_info = None
                self.assertEqual(publisher.upload(request), {"versionCode": 12})
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(received, [("bytes 0-2/6", b"bun"), ("bytes 3-5/6", b"dle")])

    def test_interrupted_final_chunk_queries_same_session_without_reupload(self):
        client = publisher.build_service(AnonymousCredentials())
        media = publisher.MediaFileUpload(
            str(self.bundle), resumable=True, mimetype="application/octet-stream",
        )
        request = client.edits().bundles().upload(packageName="com.example",
                                                  editId="test-edit", media_body=media)
        session = "https://example.com/resumable"
        with patch.object(request.http.http, "request", side_effect=[
            (httplib2.Response({"status": "200", "location": session}), b""),
            TimeoutError("The read operation timed out"),
            (httplib2.Response({"status": "200"}), b'{"versionCode": 12}'),
        ]) as send, patch.object(publisher.time, "sleep"):
            self.assertEqual(publisher.upload(request), {"versionCode": 12})
        self.assertEqual(send.call_count, 3)
        # One session initialization, one data PUT, then an empty status PUT.
        probe = send.call_args_list[-1]
        self.assertEqual(probe.args[:2], (session, "PUT"))
        self.assertEqual(probe.kwargs["headers"]["Content-Range"], "bytes */6")
        self.assertEqual(probe.kwargs["headers"]["content-length"], "0")

    def test_interrupted_chunk_resumes_server_reported_offset(self):
        client = publisher.build_service(AnonymousCredentials())
        media = publisher.MediaFileUpload(
            str(self.bundle), resumable=True, mimetype="application/octet-stream", chunksize=3,
        )
        request = client.edits().bundles().upload(packageName="com.example",
                                                  editId="test-edit", media_body=media)
        session = "https://example.com/resumable"
        with patch.object(request.http.http, "request", side_effect=[
            (httplib2.Response({"status": "200", "location": session}), b""),
            ConnectionResetError("connection reset"),
            (httplib2.Response({"status": "308", "range": "bytes=0-2"}), b""),
            (httplib2.Response({"status": "200"}), b'{"versionCode": 12}'),
        ]) as send, patch.object(publisher.time, "sleep"):
            self.assertEqual(publisher.upload(request), {"versionCode": 12})
        self.assertEqual(send.call_count, 4)
        self.assertEqual(send.call_args.kwargs["headers"]["Content-Range"], "bytes 3-5/6")

    def test_transient_http_error_resumes_existing_session(self):
        client = publisher.build_service(AnonymousCredentials())
        media = publisher.MediaFileUpload(
            str(self.bundle), resumable=True, mimetype="application/octet-stream",
        )
        request = client.edits().bundles().upload(packageName="com.example",
                                                  editId="test-edit", media_body=media)
        session = "https://example.com/resumable"
        with patch.object(request.http.http, "request", side_effect=[
            (httplib2.Response({"status": "200", "location": session}), b""),
            (httplib2.Response({"status": "503"}), b'{"error":{"message":"Unavailable"}}'),
            (httplib2.Response({"status": "200"}), b'{"versionCode": 12}'),
        ]) as send, patch.object(publisher.time, "sleep"):
            self.assertEqual(publisher.upload(request), {"versionCode": 12})
        self.assertEqual(send.call_count, 3)
        self.assertEqual(send.call_args.kwargs["headers"]["Content-Range"], "bytes */6")

    def test_upload_recovery_is_bounded_and_only_for_transient_errors(self):
        request = Mock()
        request.resumable_uri = "https://example.com/resumable"
        request.next_chunk.side_effect = TimeoutError("timeout")
        with patch.object(publisher.time, "sleep"):
            with self.assertRaises(TimeoutError):
                publisher.upload(request)
        self.assertEqual(request.next_chunk.call_count, 4)

        request.reset_mock()
        request.next_chunk.side_effect = error("Invalid bundle")
        with self.assertRaises(HttpError):
            publisher.upload(request)
        request.next_chunk.assert_called_once()

    def test_every_central_play_upload_uses_the_helper(self):
        for name, count in (("play_auto.yml", 2), ("play_kotlin_auto.yml", 1)):
            text = (REPO / ".github/workflows" / name).read_text()
            self.assertNotIn("r0adkll/upload-google-play", text)
            self.assertEqual(text.count("/publish_play.py \\"), count)
            self.assertNotIn("changesNotSentForReview:", text)


if __name__ == "__main__":
    unittest.main()

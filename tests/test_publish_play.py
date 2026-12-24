"""Exercise the actual shared uploader using a mocked Google Play service."""

import importlib.util
import json
import tempfile
import unittest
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

    def test_every_central_play_upload_uses_the_helper(self):
        for name, count in (("play_auto.yml", 2), ("play_kotlin_auto.yml", 1)):
            text = (REPO / ".github/workflows" / name).read_text()
            self.assertNotIn("r0adkll/upload-google-play", text)
            self.assertEqual(text.count("/publish_play.py \\"), count)
            self.assertNotIn("changesNotSentForReview:", text)


if __name__ == "__main__":
    unittest.main()

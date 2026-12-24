"""Publish one verified AAB to the selected Google Play testing target.

The upload action always serializes changesNotSentForReview, including false.
Google Play requires the parameter to be absent for automatic-review apps.
"""
import argparse
import json
import os
from pathlib import Path

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPE = "https://www.googleapis.com/auth/androidpublisher"


def upload(request):
    """Resume the same upload rather than retrying the whole release."""
    result = None
    while result is None:
        progress, result = request.next_chunk(num_retries=3)
        if progress:
            print(f"Bundle upload: {progress.progress():.0%}", flush=True)
    return result


def needs_manual_review(error):
    # Only the explicit Play rejection of automatic submission permits retry.
    message = str(error).lower()
    return (
        error.resp.status == 400
        and "changes cannot be sent for review automatically" in message
        and "changesnotsentforreview" in message
        and "true" in message
    )


def publish(service, package, bundle, track):
    media = MediaFileUpload(
        str(bundle), mimetype="application/octet-stream",
        chunksize=8 * 1024 * 1024, resumable=True,
    )
    if track == "internalsharing":
        artifact = upload(service.internalappsharingartifacts().uploadbundle(
            packageName=package, media_body=media,
        ))
        print(f"Internal app sharing upload: {artifact['downloadUrl']}")
        return
    if track != "internal":
        raise ValueError(f"Unsupported testing track: {track}")

    edits = service.edits()
    edit = edits.insert(packageName=package, body={}).execute()
    args = {"packageName": package, "editId": edit["id"]}
    # Validate that the requested track is available before sending the AAB.
    edits.tracks().get(**args, track=track).execute()
    bundle_info = upload(edits.bundles().upload(**args, media_body=media))
    version = str(bundle_info["versionCode"])
    edits.tracks().update(
        **args, track=track,
        body={"track": track, "releases": [
            {"status": "completed", "versionCodes": [version]},
        ]},
    ).execute()
    try:
        # Deliberately omit the query parameter altogether, not false.
        result = edits.commit(**args).execute()
    except HttpError as error:
        if not needs_manual_review(error):
            raise
        # Same edit and uploaded bundle; no second upload or broad retries.
        result = edits.commit(**args, changesNotSentForReview=True).execute()
        print("::notice::Google Play requires manual review submission for this app. "
              "Send the changes for review in Play Console.")
    else:
        print("Google Play accepted automatic review handling.")
    if not result.get("id"):
        raise RuntimeError("Google Play did not confirm the edit commit")
    print(f"Committed versionCode {version} to {track}: {result['id']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--track", choices=("internal", "internalsharing"), required=True)
    args = parser.parse_args()
    if not args.bundle.is_file():
        parser.error(f"Bundle not found: {args.bundle}")
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["SERVICE_ACCOUNT_JSON"]), scopes=[SCOPE],
    )
    service = build("androidpublisher", "v3", credentials=credentials,
                    cache_discovery=False)
    publish(service, args.package, args.bundle, args.track)


if __name__ == "__main__":
    main()

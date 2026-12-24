# Shared Play testing releases

Both central Android release workflows use `.github/scripts/publish_play.py`.
Internal testing creates a Play edit, uploads the AAB (resumably), updates the
internal track, then commits the edit. The Play HTTP timeout is five minutes
so large bundles can finish server-side validation; interrupted uploads resume
the same session (up to three recoveries) instead of restarting the release. The automatic review commit omits
`changesNotSentForReview` completely. If Play explicitly requires a manual
review submission, it retries only the commit on the same edit with that
parameter set to true and logs a notice. Other upload and commit errors remain
failures. Internal app sharing uses its own upload API, not a Play edit.
These workflows do not select a production track.

The shared native symbol helper enables `SYMBOL_TABLE` where no existing
`FULL` or `SYMBOL_TABLE` setting exists. It checks both .sym and .dbg metadata in
the signed AAB. If metadata is missing, it examines the merged native libraries
from the release build: already-stripped inputs cannot yield missing symbols and
produce a notice, while recoverable or unverifiable inputs produce warnings.
Matching unstripped libraries must be provided by the original native library
supplier; the pipeline never invents or substitutes debug symbols.

Segma is dispatched to its own repository's release workflow; it does not
execute the central Android build or upload steps.

Run the shared regression suite without releasing any app:

```bash
python -m pip install google-api-python-client==2.204.1
python -m unittest discover -s tests -v
```

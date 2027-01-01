#!/usr/bin/env python3
"""Read the single Sentry ProGuard UUID embedded in a release AAB."""
import re
import sys
import uuid
from zipfile import ZipFile


def bundle_uuid(path):
    with ZipFile(path) as bundle:
        names = [name for name in bundle.namelist()
                 if name.endswith('/sentry-debug-meta.properties')]
        if len(names) != 1:
            raise ValueError('Expected exactly one sentry-debug-meta.properties in the AAB')
        contents = bundle.read(names[0]).decode('utf-8')
    values = re.findall(r'^\s*io\.sentry\.ProguardUuids\s*[:=]\s*(.*?)\s*$', contents, re.MULTILINE)
    if len(values) != 1:
        raise ValueError('Expected exactly one ProGuard UUID property in the AAB')
    value = values[0]
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:
        raise ValueError('Invalid or multiple ProGuard UUIDs in the AAB') from exc
    if str(parsed) != value.lower():
        raise ValueError('ProGuard UUID must use canonical format')
    return str(parsed)


if __name__ == '__main__':
    try:
        print(bundle_uuid(sys.argv[1]))
    except (ValueError, IndexError, OSError) as exc:
        sys.exit(f'::error::{exc}')

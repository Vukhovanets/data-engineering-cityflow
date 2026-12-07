"""Ваші три функції. Дописуйте тут; решта коду — готова інфраструктура.
Порядок: read_file_batch → request_page → fetch_pages.
Контракти функцій та критерії приймання наведені у завданні й tests/lab04/.
"""
import csv
import hashlib
import io
import json
import logging
import time
import zipfile
from pathlib import Path
from typing import Any, Callable
import requests
from support import CSV_COLUMNS, save_response

LOG = logging.getLogger('lab04')


def _parse_csv_bytes(raw_bytes: bytes, expected_columns: list[str] | tuple[str, ...]) -> list[dict[str, str]]:
    text = raw_bytes.decode('utf-8-sig')
    reader = csv.reader(io.StringIO(text), delimiter=',')
    try:
        header = next(reader)
    except StopIteration:
        raise ValueError('EMPTY_CSV')

    expected_list = list(expected_columns)
    if header != expected_list:
        raise ValueError('INVALID_CSV_HEADER')

    rows: list[dict[str, str]] = []
    for line_no, row in enumerate(reader, start=2):
        if len(row) != len(expected_list):
            raise ValueError(f'INVALID_CSV_ROW_LENGTH_AT_{line_no}')
        rows.append(dict(zip(expected_list, row)))
    return rows


def read_file_batch(package_path: Path, student_id: str) -> dict[str, list[dict[str, str]]]:
    with zipfile.ZipFile(package_path, 'r') as zf:
        names = set(zf.namelist())
        if 'PACKAGE_INFO.json' not in names:
            raise ValueError('MISSING_PACKAGE_INFO')

        manifest = json.loads(zf.read('PACKAGE_INFO.json').decode('utf-8'))
        if manifest.get('student_id') != student_id:
            raise ValueError('STUDENT_ID_MISMATCH')

        files_meta = manifest.get('files')
        if not isinstance(files_meta, list) or not files_meta:
            raise ValueError('INVALID_MANIFEST_FILES')

        manifest_by_name: dict[str, dict[str, Any]] = {}
        for item in files_meta:
            fname = item.get('name') or item.get('filename') or item.get('path')
            if not fname or fname in manifest_by_name:
                raise ValueError('INVALID_MANIFEST_ENTRY')
            manifest_by_name[fname] = item

        for required in ('orders.csv', 'order_items.csv'):
            if required not in manifest_by_name:
                raise ValueError(f'MISSING_IN_MANIFEST_{required}')

        extracted_bytes: dict[str, bytes] = {}
        for fname, info in manifest_by_name.items():
            if fname not in names:
                raise ValueError(f'MISSING_FILE_{fname}')
            file_bytes = zf.read(fname)
            if len(file_bytes) != info.get('size_bytes'):
                raise ValueError(f'INVALID_SIZE_{fname}')
            actual_sha = hashlib.sha256(file_bytes).hexdigest()
            if actual_sha != info.get('sha256'):
                raise ValueError(f'INVALID_CHECKSUM_{fname}')
            extracted_bytes[fname] = file_bytes

    orders = _parse_csv_bytes(extracted_bytes['orders.csv'], CSV_COLUMNS['orders'])
    order_items = _parse_csv_bytes(extracted_bytes['order_items.csv'], CSV_COLUMNS['order_items'])
    return {'orders': orders, 'order_items': order_items}


def request_page(
    session: requests.Session,
    url: str,
    *,
    params: dict,
    headers: dict,
    timeout: tuple[float, float] = (3, 10),
    max_attempts: int = 4,
    sleep: Callable[[float], None] = time.sleep,
) -> requests.Response:
    retryable_statuses = {429, 500, 502, 503, 504}
    last_exc: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            response = session.get(
                url,
                params=params,
                headers=headers,
                timeout=timeout,
                allow_redirects=False,
            )
        except requests.exceptions.SSLError:
            raise
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            last_exc = exc
            if attempt >= max_attempts:
                raise
            delay = float(2 ** (attempt - 1))
            LOG.warning('attempt=%s error=%s sleep=%s', attempt, type(exc).__name__, delay)
            sleep(delay)
            continue

        status = response.status_code
        if status == 200:
            return response

        if 300 <= status < 400:
            raise RuntimeError(f'REDIRECT_NOT_ALLOWED_{status}')

        if status not in retryable_statuses:
            response.raise_for_status()
            raise RuntimeError(f'HTTP_ERROR_{status}')

        if attempt >= max_attempts:
            response.raise_for_status()
            raise RuntimeError(f'MAX_ATTEMPTS_EXCEEDED_{status}')

        backoff = float(2 ** (attempt - 1))
        delay = backoff
        if status == 429:
            retry_after_raw = response.headers.get('Retry-After')
            if retry_after_raw is not None:
                try:
                    retry_after = float(int(str(retry_after_raw).strip()))
                except ValueError:
                    raise ValueError('INVALID_RETRY_AFTER')
                delay = max(backoff, retry_after)
            if delay > 30:
                raise RuntimeError(f'RETRY_AFTER_TOO_LONG_{delay}')

        LOG.warning('attempt=%s status=%s sleep=%s', attempt, status, delay)
        sleep(delay)

    if last_exc is not None:
        raise last_exc
    raise RuntimeError('REQUEST_FAILED')


def fetch_pages(
    session: requests.Session,
    base_url: str,
    api_key: str,
    student_id: str,
    params: dict,
    raw_dir: Path,
    request_fn: Callable | None = None,
) -> dict[str, Any]:
    request_fn = request_fn or request_page
    url = f"{base_url.rstrip('/')}/api/v1/delivery-events"
    headers = {'X-API-Key': api_key}

    current_params = dict(params)
    current_params.pop('cursor', None)

    all_events: list[dict[str, Any]] = []
    seen_cursors: set[str] = set()
    expected_total: int | None = None
    page_no = 1

    while True:
        if page_no > 10000:
            raise ValueError('MAX_PAGES_EXCEEDED')

        response = request_fn(session, url, params=dict(current_params), headers=headers)
        save_response(response, raw_dir, page_no, dict(current_params))

        try:
            body = response.json()
        except Exception as exc:
            raise ValueError('INVALID_JSON') from exc

        if not isinstance(body, dict):
            raise ValueError('BODY_NOT_OBJECT')

        if body.get('student_id') != student_id:
            raise ValueError('STUDENT_ID_MISMATCH')

        schema_version = body.get('schema_version')
        if isinstance(schema_version, bool) or schema_version not in (1, 2):
            raise ValueError('UNSUPPORTED_SCHEMA_VERSION')

        data = body.get('data')
        if not isinstance(data, list):
            raise ValueError('DATA_NOT_LIST')

        for event in data:
            if not isinstance(event, dict):
                raise ValueError('EVENT_NOT_OBJECT')
            event_id = event.get('event_id')
            if not isinstance(event_id, str) or not event_id.strip():
                raise ValueError('INVALID_EVENT_ID')

        count = body.get('count')
        if isinstance(count, bool) or not isinstance(count, int) or count < 0 or count != len(data):
            raise ValueError('INVALID_COUNT')

        total_count = body.get('total_count')
        if isinstance(total_count, bool) or not isinstance(total_count, int) or total_count < 0:
            raise ValueError('INVALID_TOTAL_COUNT')

        if expected_total is None:
            expected_total = total_count
        elif total_count != expected_total:
            raise ValueError('INCONSISTENT_TOTAL_COUNT')

        if 'next_cursor' not in body:
            raise ValueError('MISSING_NEXT_CURSOR')

        next_cursor = body['next_cursor']
        if next_cursor is not None:
            if not isinstance(next_cursor, str) or not next_cursor.strip():
                raise ValueError('INVALID_NEXT_CURSOR')
            if next_cursor in seen_cursors:
                raise ValueError('DUPLICATE_CURSOR')
            seen_cursors.add(next_cursor)

        all_events.extend(data)

        if next_cursor is None:
            break

        current_params['cursor'] = next_cursor
        page_no += 1

    if expected_total is None or len(all_events) != expected_total:
        raise ValueError('TOTAL_COUNT_MISMATCH')

    return {
        'events': all_events,
        'page_count': page_no,
        'total_count': expected_total,
    }
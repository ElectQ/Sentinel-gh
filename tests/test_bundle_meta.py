"""Day-bundle metadata: Beijing day boundaries, partial days, honest history."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sentinel.analyzers import bundle


def _write(store, date, *, built_at, collected_at=None, items=None):
    return store.write(
        date,
        items or [],
        window_start=f"{date}T00:00:00+00:00",
        window_end=f"{date}T01:00:00+00:00",
        collected_at=collected_at,
        built_at=built_at,
        merge=False,
    )


def test_beijing_midnight_crossing_changes_day_status(tmp_path):
    store = bundle.BundleStore(tmp_path)
    before = datetime(2026, 12, 25, 15, 59, tzinfo=timezone.utc)  # Beijing 23:59 Dec 25
    after = datetime(2026, 12, 25, 16, 1, tzinfo=timezone.utc)   # Beijing 00:01 Dec 26

    day25 = json.loads(_write(store, "2026-12-25", built_at=before, collected_at=before).read_text())
    assert day25["timezone"] == "Asia/Shanghai"
    assert day25["utc_offset"] == "+08:00"
    assert day25["day_start"] == "2026-12-24T16:00:00+00:00"
    assert day25["day_end"] == "2026-12-25T16:00:00+00:00"
    assert day25["status"] == "ongoing"
    assert day25["partial"] is True
    assert day25["complete"] is False
    assert day25["revisable"] is True
    assert day25["collected_at"] == "2026-12-25T15:59:00+00:00"
    assert day25["built_at"] == "2026-12-25T15:59:00+00:00"

    day26 = json.loads(_write(store, "2026-12-26", built_at=after, collected_at=after).read_text())
    assert day26["day_start"] == "2026-12-25T16:00:00+00:00"
    assert day26["day_end"] == "2026-12-26T16:00:00+00:00"
    assert day26["status"] == "ongoing"
    assert day26["partial"] is True

    index = json.loads(store.rebuild_index(as_of=after).read_text())
    by_date = {d["date"]: d for d in index["days"]}
    assert index["timezone"] == "Asia/Shanghai"
    assert index["latest"] == "2026-12-26"
    assert index["latest_status"] == "ongoing"
    assert index["latest_partial"] is True
    assert by_date["2026-12-26"]["status"] == "ongoing"
    assert by_date["2026-12-25"]["status"] == "provisional"
    assert by_date["2026-12-25"]["partial"] is False
    assert by_date["2026-12-25"]["complete"] is False
    assert by_date["2026-12-25"]["revisable"] is True
    assert by_date["2026-12-25"]["completeness"] == "not_guaranteed"
    assert by_date["2026-12-25"]["timezone"] == "Asia/Shanghai"


def test_write_from_feed_records_run_time_build_time_and_item_window(tmp_path):
    store = bundle.BundleStore(tmp_path)
    feed = {
        "date": "2026-12-26",
        "followee_count": 1,
        "summary": {"push_events_excluded": 2},
        "items": [
            {
                "id": "e1",
                "kind": "star",
                "actor": "alice",
                "repo": "acme/widget",
                "created_at": "2026-12-25T16:30:00+00:00",  # Beijing Dec 26 00:30
                "html_url": "https://github.com/acme/widget",
                "text": "alice starred acme/widget",
            }
        ],
    }
    collected = datetime(2026, 12, 25, 20, 58, tzinfo=timezone.utc)
    built = datetime(2026, 12, 25, 21, 0, tzinfo=timezone.utc)
    path = store.write_from_feed(
        feed, collect_date="2026-12-26", collected_at=collected, built_at=built, merge=False
    )
    data = json.loads(path.read_text())
    assert data["status"] == "ongoing"
    assert data["collected_at"] == "2026-12-25T20:58:00+00:00"
    assert data["built_at"] == "2026-12-25T21:00:00+00:00"
    assert data["collect_window"]["start"] == "2026-12-25T16:30:00+00:00"
    assert data["collect_window"]["end"] == "2026-12-25T16:30:00+00:00"
    assert data["collect_window_semantics"] == "item_timestamps"

    index = json.loads((tmp_path / "index.json").read_text())
    entry = index["days"][0]
    assert entry["date"] == "2026-12-26"
    assert entry["status"] == "ongoing"
    assert entry["partial"] is True
    assert entry["collected_at"] == "2026-12-25T20:58:00+00:00"
    assert entry["built_at"] == "2026-12-25T21:00:00+00:00"
    assert index["built_at"] == "2026-12-25T21:00:00+00:00"


def test_old_bundle_without_metadata_is_compatible_and_never_marked_complete(tmp_path):
    old = {
        "schema_version": 1,
        "source_id": "github_followee_feed",
        "collect_date": "2026-12-23",
        "collect_window": {
            "start": "2026-12-23T01:00:00+00:00",
            "end": "2026-12-23T15:00:00+00:00",
            "hours": 14,
        },
        "producer": {"name": "sentinel-gh", "version": "0.1.0", "run_id": "", "commit": ""},
        "stats": {"total": 1, "by_kind": {"star": 1}, "failed_lists": []},
        "items": [],
    }
    (tmp_path / "2026-12-23.json").write_text(json.dumps(old) + "\n")
    store = bundle.BundleStore(tmp_path)
    index_path = store.rebuild_index(as_of=datetime(2026, 12, 26, 1, 0, tzinfo=timezone.utc))
    index = json.loads(index_path.read_text())
    entry = index["days"][0]

    assert entry["date"] == "2026-12-23"
    assert entry["count"] == 1
    assert entry["window_end"] == "2026-12-23T15:00:00+00:00"
    assert entry["status"] == "provisional"
    assert entry["partial"] is False
    assert entry["complete"] is False
    assert entry["revisable"] is True
    assert entry["completeness"] == "not_guaranteed"
    assert entry["collected_at"] == ""
    assert entry["built_at"] == ""

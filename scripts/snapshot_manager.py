"""
Snapshot management for Kyoto Decoded data pipeline.

Archives complete copies of data files before and after each pipeline run,
enabling historical comparison, trend detection, and rollback.

Usage:
    python scripts/snapshot_manager.py create                # Create snapshot
    python scripts/snapshot_manager.py create --label "pre-run"
    python scripts/snapshot_manager.py list                  # List snapshots
    python scripts/snapshot_manager.py restore 2026-02-15T14-30-00
    python scripts/snapshot_manager.py prune --keep 10       # Keep last 10
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

from pipeline_config import DATA_DIR, SNAPSHOTS_DIR, SNAPSHOT_FILES


def md5_file(path):
    """Compute MD5 checksum of a file."""
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def create_snapshot(label=None):
    """Create a timestamped snapshot of all data files."""
    ts = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    snap_dir = os.path.join(SNAPSHOTS_DIR, ts)
    os.makedirs(snap_dir, exist_ok=True)

    manifest = {
        "snapshot_id": ts,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "label": label or "",
        "files": {},
    }

    copied = 0
    skipped = 0
    for filename in SNAPSHOT_FILES:
        src = os.path.join(DATA_DIR, filename)
        if not os.path.exists(src):
            skipped += 1
            continue

        dst = os.path.join(snap_dir, filename)
        try:
            shutil.copy2(src, dst)
            manifest["files"][filename] = {
                "size_bytes": os.path.getsize(src),
                "md5": md5_file(src),
                "mtime": datetime.fromtimestamp(
                    os.path.getmtime(src)
                ).isoformat(timespec="seconds"),
            }
            copied += 1
        except (OSError, PermissionError) as e:
            print(f"  WARNING: Could not copy {filename}: {e}")
            skipped += 1

    manifest_path = os.path.join(snap_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"  Snapshot created: {ts}")
    print(f"  Files: {copied} copied, {skipped} skipped (not found)")
    print(f"  Location: {snap_dir}")
    return ts


def list_snapshots():
    """List all existing snapshots sorted by date."""
    if not os.path.isdir(SNAPSHOTS_DIR):
        print("  No snapshots directory found.")
        return []

    snapshots = []
    for entry in sorted(os.listdir(SNAPSHOTS_DIR)):
        manifest_path = os.path.join(SNAPSHOTS_DIR, entry, "manifest.json")
        if os.path.isfile(manifest_path):
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
            total_size = sum(
                info["size_bytes"]
                for info in manifest.get("files", {}).values()
            )
            snapshots.append({
                "id": manifest["snapshot_id"],
                "created_at": manifest["created_at"],
                "label": manifest.get("label", ""),
                "file_count": len(manifest.get("files", {})),
                "total_size_mb": round(total_size / (1024 * 1024), 1),
            })

    if not snapshots:
        print("  No snapshots found.")
        return []

    print(f"  {'ID':<24} {'Created':<22} {'Files':>5} {'Size MB':>8}  Label")
    print(f"  {'─' * 24} {'─' * 22} {'─' * 5} {'─' * 8}  {'─' * 15}")
    for s in snapshots:
        print(
            f"  {s['id']:<24} {s['created_at']:<22} "
            f"{s['file_count']:>5} {s['total_size_mb']:>8.1f}  {s['label']}"
        )

    return snapshots


def get_snapshot_ids(n=None):
    """Return list of snapshot IDs, most recent first. If n, return last n."""
    if not os.path.isdir(SNAPSHOTS_DIR):
        return []
    entries = sorted(
        [e for e in os.listdir(SNAPSHOTS_DIR)
         if os.path.isfile(os.path.join(SNAPSHOTS_DIR, e, "manifest.json"))],
        reverse=True,
    )
    return entries[:n] if n else entries


def get_latest_snapshot_id():
    """Return the most recent snapshot ID, or None."""
    ids = get_snapshot_ids(1)
    return ids[0] if ids else None


def get_previous_snapshot_id():
    """Return the second most recent snapshot ID, or None."""
    ids = get_snapshot_ids(2)
    return ids[1] if len(ids) >= 2 else None


def restore_snapshot(snapshot_id):
    """Restore data files from a snapshot."""
    snap_dir = os.path.join(SNAPSHOTS_DIR, snapshot_id)
    manifest_path = os.path.join(snap_dir, "manifest.json")

    if not os.path.isfile(manifest_path):
        print(f"  ERROR: Snapshot '{snapshot_id}' not found.")
        return False

    # Safety: create a pre-restore snapshot
    print("  Creating safety snapshot before restore...")
    create_snapshot(label="pre-restore")

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    restored = 0
    for filename in manifest.get("files", {}):
        src = os.path.join(snap_dir, filename)
        dst = os.path.join(DATA_DIR, filename)
        if os.path.isfile(src):
            shutil.copy2(src, dst)
            restored += 1

    print(f"  Restored {restored} files from snapshot '{snapshot_id}'.")
    return True


def prune_snapshots(keep=10):
    """Delete all but the N most recent snapshots."""
    if not os.path.isdir(SNAPSHOTS_DIR):
        print("  No snapshots directory found.")
        return

    entries = sorted(
        [e for e in os.listdir(SNAPSHOTS_DIR)
         if os.path.isfile(os.path.join(SNAPSHOTS_DIR, e, "manifest.json"))],
    )

    to_delete = entries[:-keep] if len(entries) > keep else []

    if not to_delete:
        print(f"  Nothing to prune ({len(entries)} snapshots, keeping {keep}).")
        return

    for entry in to_delete:
        path = os.path.join(SNAPSHOTS_DIR, entry)
        shutil.rmtree(path)
        print(f"  Deleted: {entry}")

    print(f"  Pruned {len(to_delete)} snapshot(s). {len(entries) - len(to_delete)} remaining.")


def main():
    parser = argparse.ArgumentParser(
        description="Kyoto Decoded snapshot manager"
    )
    sub = parser.add_subparsers(dest="command")

    p_create = sub.add_parser("create", help="Create a new snapshot")
    p_create.add_argument("--label", default="", help="Optional label")

    sub.add_parser("list", help="List all snapshots")

    p_restore = sub.add_parser("restore", help="Restore a snapshot")
    p_restore.add_argument("snapshot_id", help="Snapshot ID to restore")

    p_prune = sub.add_parser("prune", help="Delete old snapshots")
    p_prune.add_argument("--keep", type=int, default=10,
                          help="Number of snapshots to keep (default: 10)")

    args = parser.parse_args()

    print("=" * 70)
    print("KYOTO DECODED — SNAPSHOT MANAGER")
    print("=" * 70)

    if args.command == "create":
        create_snapshot(label=args.label)
    elif args.command == "list":
        list_snapshots()
    elif args.command == "restore":
        restore_snapshot(args.snapshot_id)
    elif args.command == "prune":
        prune_snapshots(keep=args.keep)
    else:
        parser.print_help()

    print("=" * 70)


if __name__ == "__main__":
    main()

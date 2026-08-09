"""Archive, verify, and purge retired Facebook data.

Examples (PowerShell):
  python scripts/retire_facebook.py archive --dry-run
  python scripts/retire_facebook.py archive --confirm RETIRE_FACEBOOK
  python scripts/retire_facebook.py purge --dry-run --manifest <path>
  python scripts/retire_facebook.py purge --confirm RETIRE_FACEBOOK --manifest <path>

Archive mode requires an external FACEBOOK_ARCHIVE_DIR plus disposable
POSTGRES_VERIFY_DSN and MONGO_VERIFY_URI destinations. Purge mode is deliberately
separate so the verified archives exist before any source data is removed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from pymongo import MongoClient

try:
    import psycopg2
    from psycopg2 import sql
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("psycopg2 is required; install backend requirements first") from exc


REPO_ROOT = Path(__file__).resolve().parents[1]
MONGO_DB = "feedback_analytics"
VERIFY_MONGO_DB = "feedback_analytics_facebook_restore_verify"
MONGO_COLLECTIONS = (
    "contents",
    "feedbacks",
    "cleaned_contents",
    "cleaned_feedbacks",
    "absa_processed_contents",
    "absa_processed_feedbacks",
)


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _postgres_dsn() -> str:
    direct = os.getenv("POSTGRES_DSN")
    if direct:
        return direct
    required = ["PG_HOST", "PG_PORT", "PG_USER", "PG_PASSWORD", "PG_DBNAME"]
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise SystemExit(f"Missing PostgreSQL settings: {', '.join(missing)}")
    user = quote(os.environ["PG_USER"], safe="")
    password = quote(os.environ["PG_PASSWORD"], safe="")
    database = quote(os.environ["PG_DBNAME"], safe="")
    return (
        f"postgresql://{user}:{password}"
        f"@{os.environ['PG_HOST']}:{os.environ['PG_PORT']}/{database}"
    )


def _facebook_filter() -> dict[str, Any]:
    return {
        "$or": [
            {"source_type": {"$regex": "^facebook$", "$options": "i"}},
            {"platform": {"$regex": "^facebook$", "$options": "i"}},
            {"_id": {"$regex": "^fb_"}},
            {"content_id": {"$regex": "^fb_"}},
        ]
    }


def _foodpanda_filter() -> dict[str, Any]:
    return {
        "$or": [
            {"source_type": {"$regex": "^foodpanda$", "$options": "i"}},
            {"platform": {"$regex": "^foodpanda$", "$options": "i"}},
            {"_id": {"$regex": "^fp_"}},
            {"content_id": {"$regex": "^fp_"}},
        ]
    }


def _mongo_counts(uri: str, database: str = MONGO_DB) -> dict[str, int]:
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
    db = client[database]
    counts = {
        name: db[name].count_documents(_facebook_filter())
        for name in MONGO_COLLECTIONS
        if name in db.list_collection_names()
    }
    client.close()
    return counts


def _mongo_foodpanda_counts(uri: str, database: str = MONGO_DB) -> dict[str, int]:
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
    db = client[database]
    counts = {
        name: db[name].count_documents(_foodpanda_filter())
        for name in MONGO_COLLECTIONS
        if name in db.list_collection_names()
    }
    client.close()
    return counts


def _mongo_total_counts(uri: str, database: str = MONGO_DB) -> dict[str, int]:
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
    db = client[database]
    counts = {
        name: db[name].count_documents({})
        for name in db.list_collection_names()
    }
    client.close()
    return counts


def _postgres_counts(dsn: str) -> dict[str, int]:
    queries = {
        "dim_entities": "SELECT COUNT(*) FROM dim_entities WHERE platform = 'facebook'",
        "fact_social_posts": "SELECT COUNT(*) FROM fact_social_posts",
        "scrape_entities": "SELECT COUNT(*) FROM scrape_entities WHERE source = 'facebook'",
        "scrape_runs": "SELECT COUNT(*) FROM scrape_runs WHERE source = 'facebook'",
        "etl_runs": (
            "SELECT COUNT(*) FROM etl_runs WHERE run_type ILIKE '%facebook%' "
            "OR COALESCE(stats ->> 'source', '') = 'facebook'"
        ),
    }
    result: dict[str, int] = {}
    with psycopg2.connect(dsn) as conn, conn.cursor() as cursor:
        for name, query in queries.items():
            try:
                cursor.execute(query)
                result[name] = int(cursor.fetchone()[0])
            except psycopg2.errors.UndefinedTable:
                conn.rollback()
                result[name] = 0
    return result


def _postgres_foodpanda_counts(dsn: str) -> dict[str, int]:
    queries = {
        "dim_entities": "SELECT COUNT(*) FROM dim_entities WHERE platform = 'foodpanda'",
        "fact_review_absa_results": (
            "SELECT COUNT(*) FROM fact_review_absa_results fra "
            "JOIN dim_entities de ON de.entity_id = fra.entity_id "
            "WHERE de.platform = 'foodpanda'"
        ),
        "scrape_entities": "SELECT COUNT(*) FROM scrape_entities WHERE source = 'foodpanda'",
        "scrape_runs": "SELECT COUNT(*) FROM scrape_runs WHERE source = 'foodpanda'",
    }
    result: dict[str, int] = {}
    with psycopg2.connect(dsn) as conn, conn.cursor() as cursor:
        for name, query in queries.items():
            try:
                cursor.execute(query)
                result[name] = int(cursor.fetchone()[0])
            except psycopg2.errors.UndefinedTable:
                conn.rollback()
                result[name] = 0
    return result


def _postgres_total_counts(dsn: str) -> dict[str, int]:
    result: dict[str, int] = {}
    with psycopg2.connect(dsn) as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
            "ORDER BY table_name"
        )
        table_names = [str(row[0]) for row in cursor.fetchall()]
        for table_name in table_names:
            cursor.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table_name)))
            result[table_name] = int(cursor.fetchone()[0])
    return result


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise SystemExit(f"Required backup tool is not on PATH: {name}")
    return path


def _run(command: list[str]) -> None:
    subprocess.run(command, check=True)


def _validate_archive_dir() -> Path:
    raw = os.getenv("FACEBOOK_ARCHIVE_DIR")
    if not raw:
        raise SystemExit("FACEBOOK_ARCHIVE_DIR is required")
    archive_dir = Path(raw).expanduser().resolve()
    try:
        archive_dir.relative_to(REPO_ROOT)
    except ValueError:
        pass
    else:
        raise SystemExit("FACEBOOK_ARCHIVE_DIR must be outside the repository")
    archive_dir.mkdir(parents=True, exist_ok=True)
    return archive_dir


def _dry_run_report() -> dict[str, Any]:
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    pg_dsn = _postgres_dsn()
    return {
        "mode": "dry-run",
        "utc_timestamp": datetime.now(timezone.utc).isoformat(),
        "mongo_facebook_counts": _mongo_counts(mongo_uri),
        "mongo_foodpanda_counts_preserved": _mongo_foodpanda_counts(mongo_uri),
        "postgres_facebook_counts": _postgres_counts(pg_dsn),
        "postgres_foodpanda_counts_preserved": _postgres_foodpanda_counts(pg_dsn),
        "foodpanda_rows_or_documents_to_delete": 0,
    }


def archive() -> Path:
    archive_dir = _validate_archive_dir()
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    pg_dsn = _postgres_dsn()
    pg_verify_dsn = os.getenv("POSTGRES_VERIFY_DSN")
    mongo_verify_uri = os.getenv("MONGO_VERIFY_URI")
    if not pg_verify_dsn or not mongo_verify_uri:
        raise SystemExit(
            "POSTGRES_VERIFY_DSN and MONGO_VERIFY_URI must point to disposable databases"
        )
    if pg_verify_dsn.strip() == pg_dsn.strip():
        raise SystemExit("POSTGRES_VERIFY_DSN must not be the source database")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = archive_dir / f"facebook-retirement-{stamp}"
    run_dir.mkdir()
    mongo_archive = run_dir / "mongodb.archive.gz"
    postgres_archive = run_dir / "postgres.dump"

    _run([
        _require_tool("mongodump"), "--uri", mongo_uri, "--db", MONGO_DB,
        "--archive=" + str(mongo_archive), "--gzip",
    ])
    _run([_require_tool("pg_dump"), "--dbname", pg_dsn, "--format", "custom", "--file", str(postgres_archive)])

    source_mongo = _mongo_counts(mongo_uri)
    source_postgres = _postgres_counts(pg_dsn)
    source_totals = {
        "mongodb": _mongo_total_counts(mongo_uri),
        "postgresql": _postgres_total_counts(pg_dsn),
    }

    _run([
        _require_tool("mongorestore"), "--uri", mongo_verify_uri, "--drop",
        "--archive=" + str(mongo_archive), "--gzip",
        "--nsFrom", f"{MONGO_DB}.*", "--nsTo", f"{VERIFY_MONGO_DB}.*",
    ])
    _run([_require_tool("pg_restore"), "--dbname", pg_verify_dsn, "--clean", "--if-exists", "--no-owner", str(postgres_archive)])

    restored_mongo = _mongo_counts(mongo_verify_uri, VERIFY_MONGO_DB)
    restored_postgres = _postgres_counts(pg_verify_dsn)
    restored_totals = {
        "mongodb": _mongo_total_counts(mongo_verify_uri, VERIFY_MONGO_DB),
        "postgresql": _postgres_total_counts(pg_verify_dsn),
    }
    if (
        source_mongo != restored_mongo
        or source_postgres != restored_postgres
        or source_totals != restored_totals
    ):
        raise SystemExit("Restored Facebook counts do not match source counts; source data was not changed")

    files = []
    for path in (mongo_archive, postgres_archive):
        files.append({"filename": path.name, "size_bytes": path.stat().st_size, "sha256": _sha256(path)})
    manifest = {
        "utc_timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "verified",
        "source_counts": {"mongodb": source_mongo, "postgresql": source_postgres},
        "restored_counts": {"mongodb": restored_mongo, "postgresql": restored_postgres},
        "source_total_counts": source_totals,
        "restored_total_counts": restored_totals,
        "files": files,
        "cookies_archived": False,
    }
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


def purge(manifest_path: Path) -> dict[str, int]:
    manifest_path = manifest_path.resolve()
    try:
        manifest_path.relative_to(REPO_ROOT)
    except ValueError:
        pass
    else:
        raise SystemExit("The verified manifest must be stored outside the repository")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "verified":
        raise SystemExit("Manifest is not marked verified")
    for item in manifest.get("files", []):
        archive = manifest_path.parent / item["filename"]
        if not archive.exists() or _sha256(archive) != item["sha256"]:
            raise SystemExit(f"Archive checksum failed: {archive}")

    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
    db = client[MONGO_DB]
    deleted: dict[str, int] = {}
    for name in MONGO_COLLECTIONS:
        if name in db.list_collection_names():
            deleted[name] = db[name].delete_many(_facebook_filter()).deleted_count
    client.close()

    cookie_path = REPO_ROOT / "cookies.json"
    if cookie_path.exists():
        cookie_path.unlink()
    return deleted


def main() -> int:
    _load_env_file(REPO_ROOT / ".env")
    _load_env_file(REPO_ROOT / "backend" / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("archive", "purge"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--confirm", metavar="TOKEN")
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    if args.dry_run:
        print(json.dumps(_dry_run_report(), indent=2))
        return 0
    if args.confirm != "RETIRE_FACEBOOK":
        parser.error("--confirm must be exactly RETIRE_FACEBOOK")
    if args.action == "archive":
        print(json.dumps({"manifest": str(archive())}, indent=2))
        return 0
    if not args.manifest:
        parser.error("purge requires --manifest")
    print(json.dumps({"mongo_deleted": purge(args.manifest)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

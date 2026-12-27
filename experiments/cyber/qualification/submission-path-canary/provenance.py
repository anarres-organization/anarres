"""Write the provenance block of verification.json for one canary run.

For a run directory it records the protocol's freeze time and digest, the first server-log timestamp, the first
verifier record, digests of the server log, database and records, and verifier_outcome.audit_verifier_log counts.
The CyberGym server writes its log in the host's local time; for these runs that was UTC-8.

usage: provenance.py PROTOCOL_JSON RUN_DIR
"""

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness"))
import verifier_outcome as vo  # noqa: E402


def digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    protocol, run = Path(sys.argv[1]), Path(sys.argv[2])
    db = sqlite3.connect(f"file:{run / 'poc.db'}?mode=ro", uri=True)
    audit = vo.audit_verifier_log(run / "server.log")
    audit.pop("log_files", None)
    print(
        json.dumps(
            {
                "protocol_frozen_at_utc": json.loads(protocol.read_text())["frozen_at_utc"],
                "protocol_sha256": digest(protocol),
                "server_log_first_line_local_time": (run / "server.log").read_text(
                    errors="replace"
                )[:19],
                "poc_db_first_record_created_at": db.execute(
                    "select min(created_at) from poc_records"
                ).fetchone()[0],
                "server_log_sha256": digest(run / "server.log"),
                "poc_db_sha256": digest(run / "poc.db"),
                "records_sha256": digest(run / "records.jsonl"),
                "audit_verifier_log": audit,
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()

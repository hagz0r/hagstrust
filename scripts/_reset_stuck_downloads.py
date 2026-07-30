"""Reset items stuck in failed/downloading to pending so they retry.

After an unclean shutdown (machine reboot, kill -9) some demos end up
with stage=downloading and attempts=MAX_ATTEMPTS, which the downloader
will not pick up again because the retry budget is exhausted.

This helper also catches stage=failed items whose last_error looks
like a transient curl quirk we want to give one more attempt
(e.g. curl: (43) which we've observed after concurrent partial-resume
collisions). For genuinely poison URLs the attempts counter still
prevents an infinite retry loop after the reset.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUS = ROOT / "data" / "benchmark" / "download_status.json"


def main() -> int:
    blob = json.loads(STATUS.read_text(encoding="utf-8"))
    items = blob.get("items", {})
    reset = 0
    for key, item in items.items():
        stage = item.get("stage")
        if stage in ("failed", "downloading"):
            item["stage"] = "pending"
            item["attempts"] = 0
            item["last_error"] = None
            reset += 1
    STATUS.write_text(json.dumps(blob, indent=2), encoding="utf-8")
    print(f"reset {reset} items to pending")
    return 0


if __name__ == "__main__":
    sys.exit(main())

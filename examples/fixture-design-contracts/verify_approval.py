"""Simulate a project approval service over the verifier's JSON interface."""

import json
import re
import sys

request = json.load(sys.stdin)
accepted = (
    request["step_id"] == "approve-design"
    and re.fullmatch(r"[0-9a-f]{64}", request["artifact_set_sha256"]) is not None
    and request["approver_identity"] == "fixture-reviewer"
    and request["decision"] in {"approve", "reject"}
)
print(json.dumps({"accepted": accepted, "request": request}))

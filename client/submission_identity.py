"""Define pure data rules for submission identity independent of HTTP, database, and GPU execution."""
import hashlib
import json


def fingerprint(kind: str, mode: str, params: dict) -> str:
    """Sign the pre-enqueue snapshot while excluding the request number from generation parameters because it only identifies retransmissions."""
    body = {key: value for key, value in params.items()
            if key not in ("client_request_id", "_submission_fingerprint")}
    encoded = json.dumps({"kind": kind, "mode": mode, "params": body},
                         ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def check_existing(existing: dict, digest: str) -> None:
    """Require one request number to map to the same snapshot and never silently reuse another task on conflict."""
    if existing.get("params", {}).get("_submission_fingerprint") != digest:
        raise ValueError("此请求号已用于不同的生成参数，请重新提交")

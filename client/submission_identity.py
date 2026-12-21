"""提交身份的纯数据规则，与 HTTP、数据库和 GPU 执行相互独立。"""
import hashlib
import json


def fingerprint(kind: str, mode: str, params: dict) -> str:
    """对入队前快照签名；请求号只标识重传，不属于生成参数。"""
    body = {key: value for key, value in params.items()
            if key not in ("client_request_id", "_submission_fingerprint")}
    encoded = json.dumps({"kind": kind, "mode": mode, "params": body},
                         ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def check_existing(existing: dict, digest: str) -> None:
    """同一请求号只能对应同一份快照，冲突时不能静默复用别的任务。"""
    if existing.get("params", {}).get("_submission_fingerprint") != digest:
        raise ValueError("此请求号已用于不同的生成参数，请重新提交")

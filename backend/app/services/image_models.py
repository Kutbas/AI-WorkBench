"""GPT 生图模型列表：从 DMXAPI 拉取 → 过滤 → 按出现先后排序。

中转站（new-api 系）的 GET /v1/models 不提供真实上架时间：每个模型的 created 都是写死的
占位值（1626777600），列表按供应商分组返回。所以"新出的排前面"由本应用自己记：每个模型
首次出现在列表里的时间持久化到 data/imagegen_models.json，按首次出现时间倒序；同一批出现
的按版本号降序。若中转站将来给出真实的 created，则优先按 created 倒序。
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from ..settings import DATA_DIR, atomic_write_json
from ..taskmanager import beijing_now

# 只列 GPT 生图模型（gpt-image-*，兼容 gpt-4o-image* 别名）；日后要加别的族改这一行
GPT_IMAGE_RE = re.compile(r"^gpt-(image|4o-image)", re.IGNORECASE)
CACHE_TTL = 600.0  # 秒：展开下拉时每次都会请求后端，但不必每次都打中转站
NEW_WINDOW = timedelta(days=14)  # 基线之后首次出现、且在此窗口内的标"新"
REGISTRY_PATH = DATA_DIR / "imagegen_models.json"
TIMEOUT = httpx.Timeout(20.0, connect=10.0)

_lock = asyncio.Lock()
_cache: dict = {}  # {"cred": (base_url, api_key), "ts": epoch, "result": {...}}


class ImageModelsError(RuntimeError):
    pass


class _Desc:
    """版本号元组的降序包装（2.10 > 2.5 > 2），供 tuple 排序键使用。"""

    __slots__ = ("v",)

    def __init__(self, v: tuple[int, ...]) -> None:
        self.v = v

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Desc) and self.v == other.v

    def __lt__(self, other: _Desc) -> bool:
        return self.v > other.v


def _version_key(model_id: str) -> tuple:
    """同批内的稳定顺序：版本号降序（逐段按数值比较，2.10 > 2.5 > 2）+ 其余后缀升序。"""
    m = re.match(r"(.*?)(\d+(?:\.\d+)*)(.*)", model_id)
    if not m:  # 名字里没有数字：排最后，按字母序
        return (1, model_id, _Desc(()), "")
    prefix, ver, suffix = m.groups()
    return (0, prefix, _Desc(tuple(int(x) for x in ver.split("."))), suffix)


def _parse_ts(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _load_registry(path: Path) -> tuple[dict, bool]:
    """读首次出现记录；返回 (记录, 是否完整有效)，无效则从零开始重建。"""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}, False
    if not isinstance(raw, dict) or not isinstance(raw.get("first_seen"), dict) or not _parse_ts(raw.get("baseline")):
        return {}, False
    seen = {k: v for k, v in raw["first_seen"].items() if isinstance(k, str) and _parse_ts(v)}
    return {"baseline": raw["baseline"], "first_seen": seen}, True


def _sort_key(m: dict, by_created: bool) -> tuple:
    """首次出现时间倒序 → 同批内版本号降序；中转站给了真实 created 时 created 优先。"""
    return (
        -(m["created"] or 0) if by_created else 0,
        -datetime.fromisoformat(m["first_seen"]).timestamp(),
        _version_key(m["id"]),
    )


def _record_and_sort(ids: list[str], created: dict, now: datetime, path: Path = REGISTRY_PATH) -> dict:
    """登记首次出现时间并排序，返回接口响应体（不含 cached）。

    ids: 本次筛出的 GPT 生图模型；created: {模型名: 中转站给的 created}
    """
    registry, valid = _load_registry(path)
    seen: dict = registry.setdefault("first_seen", {})
    baseline = registry.get("baseline") or now.isoformat(timespec="seconds")
    registry["baseline"] = baseline
    stamp = now.isoformat(timespec="seconds")
    added = False
    for model_id in ids:
        if model_id not in seen:
            seen[model_id] = stamp  # 只增不删：模型临时下线再回来不算"新"
            added = True
    if added or not valid:
        atomic_write_json(path, registry)

    # created 互不相同才说明中转站给了真实时间（否则是 new-api 系的固定占位值）
    by_created = len({c for c in (created.get(i) for i in ids) if isinstance(c, int)}) > 1
    base_t = datetime.fromisoformat(baseline)
    models = []
    for model_id in ids:
        first_seen = seen[model_id]
        t = datetime.fromisoformat(first_seen)
        models.append(
            {
                "id": model_id,
                "created": created.get(model_id),
                "first_seen": first_seen,
                "is_new": t > base_t and now - t < NEW_WINDOW,
            }
        )
    models.sort(key=lambda m: _sort_key(m, by_created))
    return {"models": models, "ordered_by": "created" if by_created else "first_seen", "fetched_at": stamp}


async def _fetch(base_url: str, api_key: str) -> list[dict]:
    """GET {base}/v1/models（Bearer 认证），返回 data 列表。"""
    if not api_key:
        raise ImageModelsError("尚未配置 DMXAPI API Key（可在设置页填写）")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            resp = await client.get(
                f"{base_url.rstrip('/')}/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
    except httpx.HTTPError as e:
        raise ImageModelsError(f"连接中转站失败: {e}") from e
    if resp.status_code != 200:
        raise ImageModelsError(f"接口返回 {resp.status_code}: {resp.text[:300]}")
    try:
        data = resp.json().get("data")
    except ValueError as e:
        raise ImageModelsError(f"非 JSON 响应: {resp.text[:300]}") from e
    if not isinstance(data, list):
        raise ImageModelsError(f"响应缺少 data 列表: {resp.text[:300]}")
    return [m for m in data if isinstance(m, dict) and isinstance(m.get("id"), str)]


async def list_models(base_url: str, api_key: str, *, force: bool = False) -> dict:
    """返回 {models: [{id, created, first_seen, is_new}], ordered_by, fetched_at, cached}。

    CACHE_TTL 内的重复请求走缓存；force=True 跳过缓存（下拉的"刷新"）。
    """
    cred = (base_url, api_key)
    async with _lock:  # 串行化：并发请求不会重复打中转站、重复写记录
        if not force and _cache.get("cred") == cred and time.time() - _cache.get("ts", 0) < CACHE_TTL:
            return {**_cache["result"], "cached": True}
        raw = await _fetch(base_url, api_key)
        ids = sorted({m["id"] for m in raw if GPT_IMAGE_RE.match(m["id"])})
        result = _record_and_sort(ids, {m["id"]: m.get("created") for m in raw}, beijing_now())
        _cache.update(cred=cred, ts=time.time(), result=result)
        return {**result, "cached": False}

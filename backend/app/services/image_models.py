"""生图模型列表：从 DMXAPI 拉取 → 过滤 → 按出现先后排序。

列两族：GPT 生图（gpt-image-*）与 Gemini 生图（gemini-*image* / gemini-nano-banana*）。
中转站（new-api 系）的 GET /v1/models 不提供真实上架时间：每个模型的 created 都是写死的
占位值（1626777600），列表按供应商分组返回。所以"新出的排前面"由本应用自己记：每个模型
首次出现在列表里的时间持久化到 data/imagegen_models.json，按首次出现时间倒序；同一批出现
的按上架先后（Gemini 用能力表里的 order）、版本号降序。若中转站将来给出真实的 created，
则优先按 created 倒序。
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

# 模型族 → 识别规则。要再加别的族：这里加一行，并补一份能力表（见 GEMINI_CAPS）
FAMILY_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("gpt-image", re.compile(r"^gpt-(image|4o-image)", re.IGNORECASE)),
    ("gemini", re.compile(r"^(gemini-[\w.-]*image|gemini-nano-banana|nano-banana)", re.IGNORECASE)),
]

CACHE_TTL = 600.0  # 秒：展开下拉时每次都会请求后端，但不必每次都打中转站
NEW_WINDOW = timedelta(days=14)  # 本族基线之后首次出现、且在此窗口内的标"新"
FREQUENT_DAYS = 90  # "常用"看最近这么多天的任务
FREQUENT_MAX = 5  # "常用"最多列几个
REGISTRY_PATH = DATA_DIR / "imagegen_models.json"
TIMEOUT = httpx.Timeout(20.0, connect=10.0)

# 宽高比取自官方文档：Gemini 3 Pro / 2.5 Flash 支持 10 种，Nano Banana 2 起（含 2.1 / 3、3.1 Flash 系）另有 1:4 / 4:1 / 1:8 / 8:1
_GEMINI_RATIOS_BASE = ["1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "21:9", "4:5", "5:4"]
_GEMINI_RATIOS_WIDE = [*_GEMINI_RATIOS_BASE, "1:4", "4:1", "1:8", "8:1"]
_GEMINI_THINK_3 = ["minimal", "medium", "high"]
_GEMINI_THINK_2 = ["minimal", "high"]

# Gemini 生图模型的能力表（取自官方文档；标"实测"的项 2026-12-12 用真实调用验证过）。
# order：同一批模型里的展示顺序（新出的在前），未列出的模型排最后。
GEMINI_CAPS: dict[str, dict] = {
    "gemini-nano-banana-3": {
        "order": 0,
        "aspect_ratios": _GEMINI_RATIOS_WIDE,
        "resolutions": ["1K", "2K", "4K", "8K"],  # 实测 1K / 2K / 8K
        "thinking_levels": _GEMINI_THINK_3,  # 实测 high
        "search": True,  # 实测
        "background": True,  # 实测 transparent
    },
    "gemini-nano-banana-2.1": {
        "order": 1,
        "aspect_ratios": _GEMINI_RATIOS_WIDE,
        "resolutions": ["1K", "2K", "4K"],
        "thinking_levels": _GEMINI_THINK_3,
        "search": True,
        "background": False,
    },
    "gemini-3-pro-image": {
        "order": 2,
        "aspect_ratios": _GEMINI_RATIOS_BASE,
        "resolutions": ["1K", "2K", "4K"],
        "thinking_levels": [],  # 思考常开，不可调
        "search": True,
        "background": False,
    },
    "gemini-3.1-flash-image": {
        "order": 3,
        "aspect_ratios": _GEMINI_RATIOS_WIDE,
        "resolutions": ["1K", "2K", "4K"],
        "thinking_levels": _GEMINI_THINK_2,
        "search": True,
        "background": False,
    },
    "gemini-3.1-flash-lite-image": {
        "order": 4,
        "aspect_ratios": _GEMINI_RATIOS_WIDE,  # 实测 1:4
        "resolutions": ["1K"],  # 实测：请求 2K 被拒（Image size 2K is not supported for this model）
        "thinking_levels": _GEMINI_THINK_2,  # 实测 high
        "search": False,
        "background": False,
    },
}
# 名单里没登记的 Gemini 生图模型（含手输的）：只给官方各代都支持的保守取值
GEMINI_DEFAULT_CAPS: dict = {
    "order": 99,
    "aspect_ratios": _GEMINI_RATIOS_BASE,
    "resolutions": ["1K", "2K", "4K"],
    "thinking_levels": [],
    "search": False,
    "background": False,
}
GEMINI_DEFAULT_RATIO = "16:9"

# 中转站的渠道后缀（同名模型的不同线路），不影响模型能力
_RELAY_SUFFIX_RE = re.compile(r"-(ssvip|cdx)$")

_lock = asyncio.Lock()
_cache: dict = {}  # {"cred": (base_url, api_key), "ts": epoch, "result": {...}}


class ImageModelsError(RuntimeError):
    pass


def model_family(model_id: str) -> str | None:
    for family, pattern in FAMILY_RULES:
        if pattern.match(model_id):
            return family
    return None


def gemini_caps(model_id: str) -> dict:
    """按模型名取 Gemini 能力表；去掉渠道后缀再找（如 gemini-nano-banana-3-ssvip）。"""
    key = model_id
    for _ in range(3):
        if key in GEMINI_CAPS:
            return GEMINI_CAPS[key]
        key = _RELAY_SUFFIX_RE.sub("", key)
    return GEMINI_DEFAULT_CAPS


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
    fam_raw = raw.get("family_baseline")
    fam_base = {k: v for k, v in fam_raw.items() if _parse_ts(v)} if isinstance(fam_raw, dict) else {}
    return {"baseline": raw["baseline"], "family_baseline": fam_base, "first_seen": seen}, True


def _sort_key(m: dict, by_created: bool, order: int) -> tuple:
    """首次出现时间倒序 → 同批内上架先后 → 版本号降序；中转站给了真实 created 时 created 优先。"""
    return (
        -(m["created"] or 0) if by_created else 0,
        -datetime.fromisoformat(m["first_seen"]).timestamp(),
        order,
        _version_key(m["id"]),
    )


def _record_and_sort(ids: list[str], created: dict, now: datetime, path: Path = REGISTRY_PATH) -> dict:
    """登记首次出现时间并排序，返回接口响应体（不含 cached）。

    ids: 本次筛出的生图模型；created: {模型名: 中转站给的 created}
    """
    registry, valid = _load_registry(path)
    dirty = not valid or "family_baseline" not in registry
    seen: dict = registry.setdefault("first_seen", {})
    fam_base: dict = registry.setdefault("family_baseline", {})
    baseline = registry.get("baseline") or now.isoformat(timespec="seconds")
    registry["baseline"] = baseline
    stamp = now.isoformat(timespec="seconds")
    # 已经有记录的模型族沿用最早的全局基线（旧版记录文件没有分族基线）
    for family in {model_family(k) for k in seen} - {None}:
        fam_base.setdefault(family, baseline)

    for model_id in ids:
        family = model_family(model_id) or "other"
        # 每族一个基线：某族第一次被纳入列表的那批不算"新"（例如日后放宽过滤规则、新加一族时）
        if family not in fam_base:
            fam_base[family] = stamp
            dirty = True
        if model_id not in seen:
            seen[model_id] = stamp  # 只增不删：模型临时下线再回来不算"新"
            dirty = True
    if dirty:
        atomic_write_json(path, registry)

    # created 互不相同才说明中转站给了真实时间（否则是 new-api 系的固定占位值）
    by_created = len({c for c in (created.get(i) for i in ids) if isinstance(c, int)}) > 1
    rows = []
    for model_id in ids:
        family = model_family(model_id) or "other"
        caps = gemini_caps(model_id) if family == "gemini" else None
        first_seen = seen[model_id]
        t = datetime.fromisoformat(first_seen)
        row = {
            "id": model_id,
            "family": family,
            "created": created.get(model_id),
            "first_seen": first_seen,
            "is_new": t > datetime.fromisoformat(fam_base[family]) and now - t < NEW_WINDOW,
        }
        if caps:
            row["caps"] = caps
        rows.append((caps["order"] if caps else 0, row))
    rows.sort(key=lambda r: _sort_key(r[1], by_created, r[0]))
    return {
        "models": [r[1] for r in rows],
        "gemini_defaults": GEMINI_DEFAULT_CAPS,
        "ordered_by": "created" if by_created else "first_seen",
        "fetched_at": stamp,
    }


def with_usage(result: dict, usage: dict) -> dict:
    """给模型列表叠加使用统计与"常用"名单；不改缓存里的对象。

    usage: {模型名: {count, last_used}}，由 TaskManager.model_usage 从任务历史统计。
    """
    models = [{**m, "use_count": int((usage.get(m["id"]) or {}).get("count", 0)), "last_used": (usage.get(m["id"]) or {}).get("last_used")} for m in result["models"]]
    used = [m for m in models if m["use_count"]]
    used.sort(key=lambda m: (-m["use_count"], -datetime.fromisoformat(m["last_used"]).timestamp()))
    return {**result, "models": models, "frequent_ids": [m["id"] for m in used[:FREQUENT_MAX]]}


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
    """返回 {models: [{id, family, caps?, created, first_seen, is_new}], gemini_defaults, ordered_by, fetched_at, cached}。

    CACHE_TTL 内的重复请求走缓存；force=True 跳过缓存（下拉的"刷新"）。
    """
    cred = (base_url, api_key)
    async with _lock:  # 串行化：并发请求不会重复打中转站、重复写记录
        if not force and _cache.get("cred") == cred and time.time() - _cache.get("ts", 0) < CACHE_TTL:
            return {**_cache["result"], "cached": True}
        raw = await _fetch(base_url, api_key)
        ids = sorted({m["id"] for m in raw if model_family(m["id"])})
        result = _record_and_sort(ids, {m["id"]: m.get("created") for m in raw}, beijing_now())
        _cache.update(cred=cred, ts=time.time(), result=result)
        return {**result, "cached": False}

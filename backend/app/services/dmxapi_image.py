"""DMXAPI 图像生成（移植自 ImageGenerate/generate_batch.py）。

按模型族分流（判定规则见 image_models.FAMILY_RULES）：
- GPT 生图：POST {base}/v1/images/generations（Bearer 认证），响应 data[].b64_json 或
  data[].url 取图；提示词原文直传，零追加。
- Gemini 生图：POST {base}/v1beta/models/{model}:generateContent（2026-12-12 在中转站实测），
  每次请求出 1 张，图片在 candidates[].content.parts[].inlineData 里。
"""

from __future__ import annotations

import asyncio
import base64
import json

import httpx

from .image_models import GEMINI_DEFAULT_RATIO, gemini_caps, model_family

# 原脚本实测：生成耗时可达数分钟，读超时必须放宽
TIMEOUT = httpx.Timeout(540.0, connect=15.0)


class ImageGenError(RuntimeError):
    pass


def image_extension(data: bytes) -> str:
    """按文件头判断图片扩展名。Gemini 默认返回 JPEG、透明背景是 PNG，GPT 可选 webp。"""
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".png"


def _relay_message(text: str) -> str:
    """中转站的错误体形如 {"error": {"message": ...}}，尽量只取 message。"""
    try:
        err = json.loads(text).get("error")
    except ValueError:
        err = None
    if isinstance(err, dict) and err.get("message"):
        return str(err["message"])[:300]
    return text[:500]


def build_gemini_request(prompt: str, params: dict) -> dict:
    """Gemini 生图的请求体；该模型不支持的取值直接报错，不发请求。"""
    model = params["model"]
    caps = gemini_caps(model)
    ratio = params.get("aspect_ratio") or GEMINI_DEFAULT_RATIO
    resolution = params.get("resolution") or caps["resolutions"][0]
    for label, value, allowed in (("比例", ratio, caps["aspect_ratios"]), ("分辨率", resolution, caps["resolutions"])):
        if value not in allowed:
            raise ImageGenError(f"{model} 不支持{label} {value}（可选：{' / '.join(allowed)}）")
    image_config = {"aspectRatio": ratio, "imageSize": resolution}
    if caps["background"] and params.get("background") in ("transparent", "opaque"):
        image_config["background"] = params["background"]
    generation_config: dict = {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": image_config}
    level = params.get("thinking_level")
    if level in caps["thinking_levels"]:
        generation_config["thinkingConfig"] = {"thinkingLevel": level}
    body: dict = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": generation_config}
    if params.get("search") and caps["search"]:
        body["tools"] = [{"googleSearch": {}}]
    return body


async def _gemini_one(client: httpx.AsyncClient, url: str, headers: dict, body: dict) -> bytes:
    """发一次 generateContent，取回其中的那张图。"""
    try:
        resp = await client.post(url, headers=headers, json=body)
    except httpx.HTTPError as e:
        raise ImageGenError(f"连接中转站失败: {e}") from e
    if resp.status_code != 200:
        raise ImageGenError(f"接口返回 {resp.status_code}: {_relay_message(resp.text)}")
    try:
        data = resp.json()
    except ValueError as e:
        raise ImageGenError(f"非 JSON 响应: {resp.text[:300]}") from e
    block = (data.get("promptFeedback") or {}).get("blockReason")
    if block:
        raise ImageGenError(f"提示词被安全策略拦截（{block}）")
    for candidate in data.get("candidates") or []:
        for part in (candidate.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData")
            if inline and inline.get("data"):
                try:
                    return base64.b64decode(inline["data"])
                except (ValueError, TypeError) as e:
                    raise ImageGenError("返回的图片数据不是合法的 base64") from e
    finish = next((c.get("finishReason") for c in data.get("candidates") or [] if c.get("finishReason")), None)
    raise ImageGenError(f"响应中没有图片（finishReason={finish or '无'}）")


async def _generate_gemini(base_url: str, api_key: str, prompt: str, params: dict) -> list[bytes]:
    """Gemini 每次请求只出 1 张：n 张就并发 n 次；部分失败时保留成功的那几张。"""
    body = build_gemini_request(prompt, params)
    url = f"{base_url.rstrip('/')}/v1beta/models/{params['model']}:generateContent"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        results = await asyncio.gather(*(_gemini_one(client, url, headers, body) for _ in range(int(params.get("n") or 1))), return_exceptions=True)
    images = [r for r in results if isinstance(r, bytes)]
    if not images:
        error = next((r for r in results if isinstance(r, Exception)), None)
        raise error or ImageGenError("响应中没有图片")
    return images


async def generate_images(base_url: str, api_key: str, prompt: str, params: dict) -> list[bytes]:
    """按一组参数生成图片，返回图片字节列表；GPT 与 Gemini 走不同接口。

    params: model / n，以及 GPT 的 size / quality / output_format / moderation / background，
    或 Gemini 的 aspect_ratio / resolution / thinking_level / search / background。
    """
    if model_family(params.get("model") or "") == "gemini":
        return await _generate_gemini(base_url, api_key, prompt, params)

    payload = {
        "model": params.get("model") or "gpt-image-2.5-sunburst-ssvip",
        "prompt": prompt,
        "n": int(params.get("n") or 1),
        "size": params.get("size") or "2048x1152",
        "output_format": params.get("output_format") or "png",
        "quality": params.get("quality") or "high",
        "moderation": params.get("moderation") or "low",
        "background": params.get("background") or "auto",
    }
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.post(
            f"{base_url.rstrip('/')}/v1/images/generations",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            json=payload,
        )
        if resp.status_code != 200:
            raise ImageGenError(f"接口返回 {resp.status_code}: {resp.text[:500]}")
        try:
            data = resp.json()
        except ValueError as e:
            raise ImageGenError(f"非 JSON 响应: {resp.text[:300]}") from e

        if "data" not in data or not data["data"]:
            raise ImageGenError(f"响应缺少 data 字段: {str(data)[:300]}")

        images: list[bytes] = []
        for item in data["data"]:
            if item.get("b64_json"):
                images.append(base64.b64decode(item["b64_json"]))
            elif item.get("url"):
                r = await client.get(item["url"], timeout=120.0)
                r.raise_for_status()
                images.append(r.content)
        if not images:
            raise ImageGenError("响应 data 内无 b64_json/url 字段")
        return images

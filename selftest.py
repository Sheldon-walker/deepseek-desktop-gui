#!/usr/bin/env python
"""离线自测：不需要 API Key，不需要联网。

本机起一个假服务器模拟 DeepSeek 的 SSE / Search / Fetch / Files 接口，
验证封装层的解析、重试、异常映射、计费、会话存储是否正确。

    python selftest.py            # 跑全部用例
    python selftest.py -v         # 打印每个用例细节

真实接口联调请用：python cli.py verify
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dskit import docs  # noqa: E402
from dskit.client import DeepSeekClient  # noqa: E402
from dskit.config import Config  # noqa: E402
from dskit.errors import DSException  # noqa: E402
from dskit.search import extract_urls, fetch_url, search  # noqa: E402
from dskit.session import Session, SessionStore  # noqa: E402
from dskit.usage import Usage, is_peak  # noqa: E402

VERBOSE = "-v" in sys.argv or "--verbose" in sys.argv
STATE: dict[str, object] = {"attempts": 0, "last_body": None, "last_raw": b""}


# --------------------------------------------------------------------------- 假服务器
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:  # 静音
        pass

    # ---- 工具 ----
    def _read_raw(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        STATE["last_raw"] = raw
        return raw

    def _body(self) -> dict:
        try:
            return json.loads(self._read_raw() or b"{}")
        except ValueError:
            return {}

    def _json(self, code: int, obj: dict) -> None:
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _sse_head(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

    def _sse(self, obj: dict | str) -> None:
        data = obj if isinstance(obj, str) else "data: " + json.dumps(obj, ensure_ascii=False)
        chunk = (data + "\n\n").encode("utf-8")
        self.wfile.write(b"%x\r\n" % len(chunk) + chunk + b"\r\n")
        self.wfile.flush()

    def _sse_end(self) -> None:
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()

    # ---- 路由 ----
    def do_GET(self) -> None:
        if self.path.startswith("/models"):
            return self._json(200, {"object": "list", "data": [{"id": "deepseek-flash"}, {"id": "deepseek-v4-pro"}]})
        if self.path.startswith("/user/balance"):
            return self._json(
                200,
                {
                    "is_available": True,
                    "balance_infos": [
                        {"currency": "CNY", "total_balance": "12.34", "granted_balance": "2.00", "topped_up_balance": "10.34"}
                    ],
                },
            )
        self._json(404, {"error": {"message": "not found"}})

    def do_DELETE(self) -> None:
        self._json(200, {"id": "file-api-test", "object": "file", "deleted": True})

    def do_POST(self) -> None:
        if self.path.startswith("/chat/completions"):
            return self.chat()
        if self.path.startswith("/v1/tools/search"):
            body = self._body()
            STATE["last_body"] = body
            if (STATE.get("mode") or "normal") == "ratelimit":
                STATE["attempts"] = int(STATE.get("attempts") or 0) + 1
                if int(STATE["attempts"]) <= 2:
                    payload = b'{"error":{"message":"rate limited"}}'
                    self.send_response(429)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Retry-After", "0")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
            return self._json(
                200,
                {
                    "results": [
                        {
                            "rerank_score": 2.4,
                            "title": "DeepSeek V4.1-Flash 发布",
                            "url": "https://example.com/a",
                            "snippet": "官方发布 V4.1-Flash，API 名 deepseek-flash。",
                            "summary": "长摘要",
                            "content": "",
                            "site_name": "Example News",
                            "date": "2026-09-10T00:00:00+00:00",
                            "authority": 3,
                        },
                        {
                            "title": "第二条结果",
                            "url": "https://example.com/b",
                            "snippet": "snippet b",
                            "summary": "summary b",
                        },
                    ]
                },
            )
        if self.path.startswith("/v1/tools/fetch"):
            body = self._body()
            if "broken" in (body.get("url") or ""):
                return self._json(404, {"error": {"message": "fetch could not retrieve usable page content"}})
            return self._json(200, {"title": "Example Domain", "content": "# Example\n\nHello world. " * 40})
        if self.path.startswith("/v1/tools/asr"):
            self._read_raw()
            return self._json(200, {"request_id": "r1", "text": "你好，帮我总结一下这个页面", "duration_ms": 1200})
        if self.path.startswith("/v1/tools/tts"):
            body = self._body()
            STATE["last_body"] = body
            if (STATE.get("mode") or "") == "tts400":
                return self._json(400, {"error": {"message": "Content Exists Risk", "code": "content_filter"}})
            data = _make_wav(2.4, rate=24000, freq=220.0)
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path.startswith("/files"):
            self._read_raw()
            return self._json(
                200,
                {
                    "id": "file-api-abc123",
                    "object": "file",
                    "bytes": 1234,
                    "created_at": 1762790000,
                    "filename": "document.pdf",
                    "purpose": "text_recognition",
                },
            )
        self._json(404, {"error": {"message": "not found"}})

    # ---- 对话（含三种情形：正常流、限流、鉴权失败、中途报错） ----
    def chat(self) -> None:
        body = self._body()
        STATE["last_body"] = body
        auth = self.headers.get("Authorization", "")
        if "invalid" in auth:
            return self._json(401, {"error": {"message": "Authentication Fails", "type": "authentication_error"}})

        mode = (STATE.get("mode") or "normal")
        if mode == "ratelimit":
            STATE["attempts"] = int(STATE.get("attempts") or 0) + 1
            if int(STATE["attempts"]) <= 2:
                self.send_response(429)
                payload = b'{"error":{"message":"rate limited"}}'
                self.send_header("Content-Type", "application/json")
                self.send_header("Retry-After", "0")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return

        self._sse_head()
        if body.get("thinking", {}).get("type") == "enabled":
            for piece in ["用户", "在问", "9.11 与 9.8"]:
                self._sse({"choices": [{"index": 0, "delta": {"reasoning_content": piece}}]})

        # 联网工具调用增量（含重复片段，验证去重）
        if body.get("tools"):
            call = {
                "index": 0,
                "calls": [
                    {
                        "index": 0,
                        "id": "srvtoolu_s_01",
                        "type": "deepseek_web_search",
                        "kind": "search",
                        "action": {"type": "search", "queries": ["DeepSeek 最新模型"]},
                        "status": "completed",
                        "sources": [{"type": "url", "url": "https://example.com/a", "title": "A"}],
                    }
                ],
            }
            self._sse({"choices": [{"index": 0, "delta": {"server_tool_calls": [call]}}]})
            self._sse({"choices": [{"index": 0, "delta": {"server_tool_calls": [call]}}]})

        if mode == "midstream":
            self._sse({"choices": [{"index": 0, "delta": {"content": "部分内容"}}]})
            self._sse({"error": {"message": "upstream interrupted", "code": "server_error"}})
            self._sse_end()
            return

        for piece in ["9.11 ", "更大", "。"]:
            self._sse(
                {
                    "choices": [
                        {
                            "index": 0,
                            "delta": {
                                "content": piece,
                                "annotations": [
                                    {"type": "url_citation", "url_citation": {"url": "https://example.com/a", "title": "A", "start_index": 0, "end_index": 4}}
                                ]
                                if piece == "9.11 "
                                else None,
                            },
                        }
                    ]
                }
            )
            time.sleep(0.01)

        self._sse(
            {
                "choices": [{"index": 0, "delta": {"content": ""}, "finish_reason": "stop"}],
                "usage": {
                    "prompt_tokens": 1200,
                    "completion_tokens": 300,
                    "total_tokens": 1500,
                    "prompt_cache_hit_tokens": 1000,
                    "prompt_cache_miss_tokens": 200,
                    "completion_tokens_details": {"reasoning_tokens": 120},
                    "server_tool_use": {"tool_search": 1},
                },
            }
        )
        self._sse("[DONE]")
        self._sse_end()


class QuietServer(ThreadingHTTPServer):
    """连接被客户端提前关闭时不打印无用堆栈。"""

    daemon_threads = True

    def handle_error(self, request, client_address) -> None:  # noqa: D102
        pass


def start_server() -> tuple[QuietServer, str]:
    server = QuietServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


# --------------------------------------------------------------------------- 用例
CASES: list[tuple[str, callable]] = []


def case(name: str):
    def wrap(fn):
        CASES.append((name, fn))
        return fn

    return wrap


def make_client(base_url: str, *, key: str = "sk-test-123456") -> DeepSeekClient:
    cfg = Config(api_key=key, base_url=base_url, thinking=True, web_search=True, read_url=True)
    cfg.normalize()
    client = DeepSeekClient(cfg)
    client.session.trust_env = False   # 忽略系统代理，避免本机请求被劫持
    return client


@case("流式解析：reasoning / content / usage / 引用去重")
def t_stream(base: str) -> str:
    client = make_client(base)
    stream = client.chat_stream([{"role": "user", "content": "9.11 和 9.8 哪个大"}])
    events = list(stream)
    assert stream.reasoning == "用户在问9.11 与 9.8", stream.reasoning
    assert stream.text == "9.11 更大。", stream.text
    assert stream.usage.prompt_tokens == 1200 and stream.usage.completion_tokens == 300
    assert stream.usage.cache_hit_tokens == 1000 and stream.usage.cache_miss_tokens == 200
    assert stream.usage.reasoning_tokens == 120
    assert stream.usage.tool_search == 1
    assert len(stream.citations) == 1, stream.citations
    assert stream.finish_reason == "stop"
    kinds = [e.kind for e in events]
    assert "reasoning" in kinds and "content" in kinds and "done" in kinds
    return f"{len(events)} 个事件, 正文 {len(stream.text)} 字"


@case("工具调用去重 + assistant_message 可回传")
def t_tool_calls(base: str) -> str:
    client = make_client(base)
    stream = client.chat_stream([{"role": "user", "content": "最新模型"}])
    list(stream)
    assert len(stream.server_tool_calls) == 1, stream.server_tool_calls
    assert len(stream.tool_calls) == 1
    info = stream.tool_calls[0]
    assert info.kind == "search" and info.queries == ["DeepSeek 最新模型"]
    assert "联网搜索" in info.describe()
    msg = stream.assistant_message()
    assert msg["role"] == "assistant" and msg["server_tool_calls"] and msg["reasoning_content"]
    return f"工具 {info.describe()}"


@case("请求体：thinking / tools / stream_options 组合正确")
def t_payload(base: str) -> str:
    client = make_client(base)
    list(client.chat_stream([{"role": "user", "content": "hi"}], thinking=False, web_search=True))
    body = STATE["last_body"]
    assert body["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in body
    assert [t["type"] for t in body["tools"]] == ["deepseek_web_search", "deepseek_read_url"]
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}

    list(client.chat_stream([{"role": "user", "content": "hi"}], thinking=True, reasoning_effort="max", web_search=False, read_url=False))
    body = STATE["last_body"]
    assert body["thinking"] == {"type": "enabled"} and body["reasoning_effort"] == "max"
    assert "tools" not in body
    return "两种模式请求体均正确"


@case("重试：429 两次后成功（指数退避）")
def t_retry(base: str) -> str:
    STATE["mode"] = "ratelimit"
    STATE["attempts"] = 0
    try:
        client = make_client(base)
        data = client.request("POST", "/v1/tools/search", json_body={"query": "x"}, retries=3)
        assert data.get("results")
        assert int(STATE["attempts"]) == 3, STATE["attempts"]
        return f"第 {STATE['attempts']} 次成功"
    finally:
        STATE["mode"] = "normal"


@case("异常：401 映射为中文提示")
def t_401(base: str) -> str:
    client = make_client(base, key="sk-invalid")
    try:
        list(client.chat_stream([{"role": "user", "content": "hi"}]))
    except DSException as exc:
        assert exc.status == 401, exc.status
        assert "API Key" in exc.message
        assert not exc.retryable
        return str(exc)
    raise AssertionError("没有抛出异常")


@case("异常：流式中途失败被捕获且保留部分内容")
def t_midstream(base: str) -> str:
    STATE["mode"] = "midstream"
    try:
        client = make_client(base)
        stream = client.chat_stream([{"role": "user", "content": "hi"}])
        err = None
        for ev in stream:
            if ev.kind == "error":
                err = ev.data
        assert err is not None, "没有 error 事件"
        assert stream.text == "部分内容", stream.text
        assert "生成中断" in err.message
        return err.message
    finally:
        STATE["mode"] = "normal"


@case("Search API：字段映射与查询参数")
def t_search(base: str) -> str:
    client = make_client(base)
    results = search(client, "DeepSeek V4.1", count=5)
    assert len(results) == 2
    first = results[0]
    assert first.title.startswith("DeepSeek") and first.url.endswith("/a")
    assert first.site_name == "Example News" and first.authority == 3
    assert STATE["last_body"]["count"] == 5
    assert results[1].authority == -1
    return f"{len(results)} 条, 首条 {first.title}"


@case("Fetch API：正文返回、截断与 404 提示")
def t_fetch(base: str) -> str:
    client = make_client(base)
    page = fetch_url(client, "https://example.com/a")
    assert page.title == "Example Domain" and page.chars > 100
    small = fetch_url(client, "https://example.com/a", max_chars=50)
    assert small.truncated and "已截断" in small.content
    try:
        fetch_url(client, "https://broken.test/x")
    except DSException as exc:
        assert exc.status == 404 and "不存在" in exc.message
        return f"{page.chars} 字；404 正确映射"
    raise AssertionError("404 未抛异常")


@case("Files API：multipart 中 purpose 必须先于 file")
def t_upload(base: str) -> str:
    tmp = Path(tempfile_dir()) / "dskit_selftest.pdf"
    docs.make_minimal_pdf(tmp)
    assert tmp.read_bytes().startswith(b"%PDF-1.4")
    client = make_client(base)
    ref = docs.upload_document(client, tmp)
    raw: bytes = STATE["last_raw"]  # type: ignore[assignment]
    i_purpose = raw.find(b'name="purpose"')
    i_file = raw.find(b'name="file"')
    assert i_purpose != -1 and i_file != -1 and i_purpose < i_file, (i_purpose, i_file)
    assert b"text_recognition" in raw
    assert ref.file_id == "file-api-abc123" and ref.purpose == "text_recognition"
    assert ref.block() == {"type": "file", "file_id": "file-api-abc123"}
    tmp.unlink(missing_ok=True)
    return f"{ref.file_id}, 表单顺序正确"


def _make_wav(seconds: float = 0.6, rate: int = 16000, freq: float = 440.0) -> bytes:
    import io
    import math
    import struct
    import wave

    frames = int(rate * seconds)
    pcm = b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(frames))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


@case("ASR：multipart 上传、结果解析、按时长计费")
def t_asr(base: str) -> str:
    from dskit import asr

    wav = _make_wav(0.6)
    client = make_client(base)
    result = asr.transcribe(client, wav)
    raw: bytes = STATE["last_raw"]  # type: ignore[assignment]
    assert b'name="file"' in raw and b"audio/wav" in raw, raw[:120]
    assert result.text.startswith("你好") and result.duration_ms == 1200
    # 1.2 秒 * $0.116/3600
    assert abs(result.cost() - 1.2 / 3600 * 0.116) < 1e-12
    assert "¥" in result.format_cost()
    return f"{result.text[:8]}… · {result.seconds:.1f}s · {result.format_cost()}"


@case("ASR：超大文件本地拦截，不发请求")
def t_asr_guard(base: str) -> str:
    from dskit import asr

    client = make_client(base)
    try:
        asr.transcribe(client, b"0" * (9 * 1024 * 1024))
    except DSException as exc:
        assert exc.code == "audio_too_large"
        return exc.message
    raise AssertionError("没有拦截超大音频")


@case("音频工具：WAV 头解析、峰值电平")
def t_audio_helpers(base: str) -> str:
    from dskit import audio

    wav = _make_wav(0.5, rate=16000)
    info = audio.wav_info(wav)
    assert info["rate"] == 16000 and info["channels"] == 1 and info["width"] == 2
    assert abs(info["seconds"] - 0.5) < 0.05
    peak = audio.peak_level(wav)
    assert 11000 < peak < 13000, peak
    assert audio.peak_level(b"") == 0
    return f"{info['frames']} 帧, 峰值 {peak}"


@case("TTS：二进制音频、请求字段、按字符计费")
def t_tts(base: str) -> str:
    from dskit import tts

    client = make_client(base)
    result = tts.synthesize(client, "你好，这是朗读测试。")
    body = STATE["last_body"]  # type: ignore[assignment]
    assert body["voice_id"] == "stella" and body["format"] == "wav", body
    assert body["filter_markdown"] is True
    assert result.audio[:4] == b"RIFF" and len(result.audio) > 1000
    assert abs(result.seconds - 2.4) < 0.05, result.seconds
    assert result.billed == tts.billed_chars(result.text) == 20, result.billed
    assert abs(result.cost() - 20 / 10000 * 0.45) < 1e-12
    assert "¥" in result.format_cost()
    return f"{result.seconds:.1f}s 音频 · {result.billed} 字符 · {result.format_cost()}"


@case("TTS：文本清洗（代码块/表格/引用编号）与长文分段")
def t_tts_text(base: str) -> str:
    from dskit import tts

    md = (
        "## 标题\n\n正文一[1]。\n\n"
        "```python\nprint('x')\n```\n\n"
        "| 项目 | 价格 |\n| --- | --- |\n| TTS | 0.45 |\n\n"
        "参考：[官方文档](https://api-docs.deepseek.com)\n"
    )
    clean = tts.prepare_text(md)
    assert "print" not in clean and "|" not in clean and "[1]" not in clean, clean
    assert "标题" in clean and "正文一" in clean and "官方文档" in clean, clean

    long_text = "这是一个测试句子。" * 400
    chunks = tts.split_chunks(long_text)
    assert len(chunks) > 1
    assert all(tts.billed_chars(c) <= tts.CHUNK_BILLED for c in chunks)
    assert "".join(chunks) == long_text.replace("\n", "")
    return f"清洗后 {len(clean)} 字；长文切成 {len(chunks)} 段"


@case("TTS：400 内容审核错误被映射为可读提示")
def t_tts_error(base: str) -> str:
    from dskit import tts

    STATE["mode"] = "tts400"
    try:
        client = make_client(base)
        try:
            tts.synthesize(client, "随便说点什么")
        except DSException as exc:
            assert exc.status == 400
            return tts.describe_error(exc)
        raise AssertionError("400 没有抛出异常")
    finally:
        STATE["mode"] = "normal"


@case("播放器：修复流式 WAV 头（data 长度 0xFFFFFFFF）")
def t_repair_wav(base: str) -> str:
    import struct

    from dskit import player

    rate = 24000
    n = 8000
    pcm = b"\x00\x00" * n
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    bad = (
        b"RIFF"
        + struct.pack("<I", 0xFFFFFFFF)
        + b"WAVE"
        + b"fmt "
        + struct.pack("<I", 16)
        + fmt
        + b"data"
        + struct.pack("<I", 0xFFFFFFFF)
        + pcm
    )
    fixed = player.repair_wav(bad)
    assert fixed[:4] == b"RIFF" and fixed[4:8] != struct.pack("<I", 0xFFFFFFFF)
    assert player.is_wav(fixed)
    assert abs(player.wav_seconds(fixed) - n / rate) < 0.01
    # 已经完好的 WAV 原样返回（幂等）
    assert player.repair_wav(fixed) == fixed
    return f"{len(bad)} -> {len(fixed)} 字节, 时长 {player.wav_seconds(fixed):.2f}s"


@case("播放器：WAV 校验、时长解析、坏数据拦截")
def t_player(base: str) -> str:
    from dskit import player

    wav = _make_wav(1.5, rate=24000)
    assert player.is_wav(wav) and abs(player.wav_seconds(wav) - 1.5) < 0.01
    assert not player.is_wav(b"RIFF0000")
    p = player.WavPlayer()
    try:
        p.play(b"definitely not a wav")
    except player.PlaybackError as exc:
        return f"时长 {player.wav_seconds(wav):.2f}s；坏数据已拦截（{exc}）"
    raise AssertionError("坏数据没有被拦截")


@case("费用计算：闲时/高峰、缓存命中、按次计费")
def t_cost(base: str) -> str:
    usage = Usage(prompt_tokens=1_000_000, completion_tokens=1_000_000, cache_hit_tokens=600_000, cache_miss_tokens=400_000)
    off_peak = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)   # 周二 12:00 UTC，闲时
    peak = datetime(2026, 11, 17, 2, 0, tzinfo=timezone.utc)        # 周二 02:00 UTC，高峰
    assert not is_peak(off_peak) and is_peak(peak)
    weekend = datetime(2026, 11, 15, 2, 0, tzinfo=timezone.utc)     # 周日
    assert not is_peak(weekend)

    cheap = usage.cost("deepseek-flash", at=off_peak)
    expected = 600_000 * 0.003 / 1e6 + 400_000 * 0.15 / 1e6 + 1_000_000 * 0.60 / 1e6
    assert abs(cheap.token_usd - expected) < 1e-9, (cheap.token_usd, expected)
    pricey = usage.cost("deepseek-flash", at=peak)
    assert abs(pricey.token_usd - expected * 2) < 1e-9

    with_tools = Usage(prompt_tokens=10, completion_tokens=10, tool_search=1, tool_fetch=2)
    assert abs(with_tools.cost("deepseek-flash", at=off_peak).tool_usd - 0.00225) < 1e-9
    return f"闲时 ${cheap.usd:.6f} / 高峰 ${pricey.usd:.6f}"


@case("会话：保存/读取/回传格式（剔除本地字段）")
def t_session(base: str) -> str:
    root = Path(tempfile_dir()) / "dskit_sessions_test"
    store = SessionStore(root)
    session = Session(model="deepseek-flash")
    session.add_user("第一问", file_ids=["file-api-abc123"])
    session.add_assistant({"role": "assistant", "content": "第一答", "reasoning_content": "想过"}, citations=[{"url": "https://e.com"}])
    session.add_user("第二问")
    path = store.save(session)
    assert path.exists()

    loaded = store.load(session.id)
    assert loaded.title == "第一问" and loaded.user_turns == 2
    api_msgs = loaded.to_api_messages("你是有用的助手")
    assert api_msgs[0]["role"] == "system"
    assert all(not any(k.startswith("_") for k in m) for m in api_msgs)
    assert api_msgs[1]["content"][1] == {"type": "file", "file_id": "file-api-abc123"}
    assert api_msgs[2]["reasoning_content"] == "想过"

    assert store.list()[0]["id"] == session.id
    assert "第一答" in store.export_markdown(loaded)
    store.delete(session.id)
    assert not store.list()
    for f in root.glob("*"):
        f.unlink(missing_ok=True)
    return "保存/读取/导出/删除均正常"


@case("配置：脏值归一化、Key 脱敏")
def t_config(base: str) -> str:
    cfg = Config.from_dict({"model": "gpt-4", "base_url": "api.deepseek.com/", "timeout": "abc", "reasoning_effort": "ultra", "cny_rate": 0})
    assert cfg.model == "deepseek-flash"
    assert cfg.base_url == "https://api.deepseek.com"
    assert cfg.timeout == 120 and cfg.reasoning_effort == "high" and cfg.cny_rate == 7.10
    assert cfg.proxies() is None
    cfg.proxy = "http://127.0.0.1:7890"
    assert cfg.proxies()["https"] == "http://127.0.0.1:7890"
    masked = Config(api_key="sk-1234567890abcdef").masked_key()
    assert masked.startswith("sk-123") and masked.endswith("cdef") and "*" in masked
    return masked


@case("杂项：URL 提取、本地文本、文件类型判断")
def t_misc(base: str) -> str:
    urls = extract_urls("看下 https://a.com/x?y=1 和 https://a.com/x?y=1 ，还有 http://b.cn/p）")
    assert urls == ["https://a.com/x?y=1", "http://b.cn/p"], urls

    tmp = Path(tempfile_dir()) / "dskit_selftest_gbk.txt"
    tmp.write_bytes("中文内容测试".encode("gbk"))
    assert docs.local_text(tmp) == "中文内容测试"
    tmp.unlink()

    assert docs.pick_purpose(Path("a.pdf")) == "text_recognition"
    assert docs.pick_purpose(Path("a.pdf"), rich_layout=True) == "rich_layout_recognition"
    assert docs.pick_purpose(Path("a.docx")) == "text_recognition"
    assert docs.pick_purpose(Path("a.xlsx")) == "user_data"
    try:
        docs.pick_purpose(Path("a.exe"))
    except DSException as exc:
        assert "不支持" in exc.message
    return "URL/编码/类型判断正常"


@case("导入：官网 v3 导出（含分支按 current_message_id 取主线）")
def t_import_v3(base: str) -> str:
    from dskit import importer

    v3 = {
        "id": "conv-abc",
        "title": "测试会话",
        "current_message_id": 4,
        "updated_at": "2026-05-17T10:00:00+08:00",
        "messages": [
            {"id": 1, "parent_id": None, "role": "USER", "fragments": [{"type": "REQUEST", "content": "你好"}]},
            {
                "id": 2,
                "parent_id": 1,
                "role": "ASSISTANT",
                "fragments": [
                    {"type": "THINK", "content": "用户只是打招呼"},
                    {"type": "RESPONSE", "content": "你好呀，需要什么帮助？"},
                ],
                "status": "FINISHED",
            },
            {"id": 3, "parent_id": 1, "role": "USER", "fragments": [{"type": "REQUEST", "content": "分支B"}]},
            {
                "id": 4,
                "parent_id": 3,
                "role": "ASSISTANT",
                "fragments": [
                    {"type": "TOOL_SEARCH", "content": "DeepSeek 最新"},
                    {"type": "RESPONSE", "content": "回答B"},
                ],
            },
        ],
    }
    path = Path(tempfile_dir()) / "dskit_imp_v3.json"
    path.write_text(json.dumps(v3, ensure_ascii=False), encoding="utf-8")
    items = importer.load_path(path)
    assert len(items) == 1
    item = items[0]
    assert item.source == "deepseek_web_v3" and item.title == "测试会话"
    texts = [m["content"] for m in item.messages]
    assert texts == ["你好", "分支B", "回答B"], texts          # 走了 current_message_id 那条线
    assert item.messages[2].get("_notes") and "联网搜索" in item.messages[2]["_notes"][0]
    path.unlink()
    return f"{len(item.messages)} 条消息, 主线正确"


@case("导入：官网 v3 + 旧版 mapping + 简化格式 + 本软件备份")
def t_import_multi(base: str) -> str:
    from dskit import importer
    from dskit.session import export_bundle

    legacy = {
        "title": "旧格式会话",
        "mapping": {
            "root": {"parent": None, "children": ["1"], "message": None},
            "1": {"parent": "root", "children": ["2"], "message": {"fragments": [{"type": "REQUEST", "content": "问句"}]}},
            "2": {
                "parent": "1",
                "children": [],
                "message": {"fragments": [{"type": "RESPONSE", "content": "答句"}, {"type": "THINK", "content": "想想"}]},
            },
        },
    }
    simple = {"conversations": [{"title": "简化", "messages": [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]}]}

    session = Session(model="deepseek-flash")
    session.add_user("备份里的问题")
    session.add_assistant({"role": "assistant", "content": "备份里的回答"})
    own = export_bundle(session)

    for name, payload in (("legacy", legacy), ("simple", simple), ("own", own)):
        path = Path(tempfile_dir()) / f"dskit_imp_{name}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        items = importer.load_path(path)
        assert items, name
        if name == "legacy":
            assert items[0].source == "deepseek_web_legacy"
            assert items[0].messages[1].get("reasoning_content") == "想想"
        elif name == "simple":
            assert items[0].source == "conversations" and len(items[0].messages) == 2
        else:
            assert items[0].source == "app"
            assert items[0].messages[0]["content"] == "备份里的问题"
        path.unlink()

    converted = importer.to_session(items[0])
    assert converted.is_imported and converted.extra["source"] == "app"
    return "4 种结构均解析正常"


@case("导入：官网 ZIP（chat_sessions 目录 + index）")
def t_import_zip(base: str) -> str:
    import zipfile

    from dskit import importer

    conv = {
        "id": "c1",
        "title": "打包的会话",
        "current_message_id": 2,
        "messages": [
            {"id": 1, "parent_id": None, "role": "USER", "fragments": [{"type": "REQUEST", "content": "zip 问题"}]},
            {"id": 2, "parent_id": 1, "role": "ASSISTANT", "fragments": [{"type": "RESPONSE", "content": "zip 回答"}]},
        ],
    }
    index = [{"id": "c1", "updated_at": "2026-05-01T00:00:00+08:00", "title": "打包的会话"}]
    path = Path(tempfile_dir()) / "dskit_imp.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"export_format_version": 3}))
        zf.writestr("chat_session_index.json", json.dumps(index, ensure_ascii=False))
        zf.writestr("chat_sessions/c1.json", json.dumps(conv, ensure_ascii=False))
        zf.writestr("user.json", json.dumps({"user_id": "u1"}))
    items = importer.load_path(path)
    assert len(items) == 1 and items[0].title == "打包的会话"
    assert [m["content"] for m in items[0].messages] == ["zip 问题", "zip 回答"]
    path.unlink()
    return "ZIP 解析正常"


@case("更新：版本号解析与比较")
def t_update_version(base: str) -> str:
    from dskit.updater import clean_repo, compare_versions, effective_repo, parse_version
    from dskit.version import UPDATE_REPO

    assert parse_version("v1.6.0") == (1, 6, 0, 1)
    assert parse_version("1.5.2") == (1, 5, 2, 1)
    assert parse_version("1.6") == (1, 6, 0, 1)
    assert parse_version("1.6.0-beta.2") == (1, 6, 0, 0)
    assert parse_version("乱七八糟") == (0, 0, 0, 0)
    assert compare_versions("v1.6.0", "1.5.2") == 1
    assert compare_versions("1.5.2", "v1.6.0") == -1
    assert compare_versions("v1.5.2", "1.5.2") == 0
    assert compare_versions("1.6.0-beta.1", "1.6.0") == -1
    assert clean_repo("https://github.com/Sheldon-walker/deepseek-desktop-gui.git") == "Sheldon-walker/deepseek-desktop-gui"
    assert clean_repo(" owner/repo ") == "owner/repo"
    assert effective_repo("") == UPDATE_REPO
    return "v 前缀 / 预发布 / 粘贴仓库 URL 均正确"


@case("更新：Release 解析（有新版本 + exe 直链）")
def t_update_release(base: str) -> str:
    from dskit.updater import parse_release_payload

    payload = {
        "tag_name": "v1.6.0",
        "name": "1.6.0 稳定版",
        "body": "## 更新内容\n- 新增检查更新\n- 修复若干问题",
        "html_url": "https://github.com/Sheldon-walker/deepseek-desktop-gui/releases/tag/v1.6.0",
        "published_at": "2026-11-20T10:00:00Z",
        "prerelease": False,
        "assets": [
            {"name": "README.txt", "browser_download_url": "https://example.com/README.txt"},
            {"name": "DeepSeekDesktop.exe", "browser_download_url": "https://example.com/DeepSeekDesktop.exe"},
        ],
    }
    info = parse_release_payload(payload, current="1.5.2")
    assert info.ok and info.has_update
    assert info.latest == "v1.6.0"
    assert info.message == "有新的稳定版本可用。"
    assert info.download_url.endswith("DeepSeekDesktop.exe")
    assert "新增检查更新" in info.notes
    assert info.to_dict()["current"] == "1.5.2"
    return "状态 / 版本 / 下载直链 / 更新日志均正确"


@case("更新：同版本 / 本地更高 / 缺 tag 边界")
def t_update_release_edge(base: str) -> str:
    from dskit.updater import parse_release_payload

    same = parse_release_payload({"tag_name": "v1.5.2", "body": ""}, current="1.5.2")
    assert same.ok and not same.has_update and same.message == "已是最新版本。"
    old = parse_release_payload({"tag_name": "v1.0.0"}, current="1.5.2")
    assert old.ok and not old.has_update and "高于" in old.message
    bad = parse_release_payload({"name": "没有 tag"}, current="1.5.2")
    assert not bad.ok and "tag_name" in bad.message
    return "三种边界均正确"


@case("更新：当前版本与线上正式版 Release 对齐")
def t_update_first_release(base: str) -> str:
    from dskit.updater import compare_versions, parse_release_payload, parse_version
    from dskit.version import APP_VERSION, EXE_NAME

    # 不绑定具体版本号：以后只改 version.py 即可，无需同步改自测
    parts = tuple(int(x) for x in APP_VERSION.split("."))
    assert len(parts) == 3
    tag = "v" + APP_VERSION
    assert parse_version(tag) == (*parts, 1)
    assert compare_versions(tag, APP_VERSION) == 0
    info = parse_release_payload(
        {
            "tag_name": tag,
            "name": tag + " 正式版",
            "body": "## 更新内容\n- 本地 GUI 客户端\n- 设置页检查更新",
            "html_url": "https://github.com/Sheldon-walker/deepseek-desktop-gui/releases/tag/" + tag,
            "prerelease": False,
            "assets": [
                {"name": EXE_NAME, "browser_download_url": "https://example.com/" + EXE_NAME},
            ],
        },
        current=APP_VERSION,
    )
    assert info.ok and not info.has_update
    assert info.latest == tag
    assert info.message == "已是最新版本。"
    assert info.download_url.endswith(EXE_NAME)
    return "tag / 当前版本 / 已是最新 / exe 直链均对应"


@case("更新：预发布不误推 / 非法 tag 明确报错")
def t_update_prerelease_and_badtag(base: str) -> str:
    from dskit.updater import is_valid_tag, parse_release_payload

    # 1) tag 带 -beta 但标为正式版：不能向稳定通道推 beta
    beta = parse_release_payload(
        {"tag_name": "v0.2.0-beta.1", "body": "内测", "html_url": "https://example.com/r"},
        current="0.1.1",
    )
    assert beta.ok and not beta.has_update
    assert beta.prerelease and "预发布" in beta.message

    # 2) GitHub 明确标 prerelease 的 Release，同样不推
    flagged = parse_release_payload(
        {"tag_name": "v0.2.0", "prerelease": True}, current="0.1.1",
    )
    assert flagged.ok and not flagged.has_update and flagged.prerelease

    # 3) 正常发版仍然能触发更新（回归保护）
    stable = parse_release_payload({"tag_name": "v0.2.0"}, current="0.1.1")
    assert stable.ok and stable.has_update and stable.message == "有新的稳定版本可用。"

    # 4) 写错的 tag 明确报错，不再静默误报「本地版本高于线上」
    assert not is_valid_tag("release-0.2.0")
    assert not is_valid_tag("v0.2.0.1")
    assert is_valid_tag("v0.2") and is_valid_tag("V0.2.0") and is_valid_tag("0.2.0")
    bad = parse_release_payload({"tag_name": "release-0.2.0"}, current="0.1.1")
    assert not bad.ok and "格式无法识别" in bad.message
    four = parse_release_payload({"tag_name": "v0.2.0.1"}, current="0.1.1")
    assert not four.ok and "格式无法识别" in four.message
    return "beta / prerelease 不误推，正常版仍提示，非法 tag 明确报错"


@case("排版：配置默认值 / 越界钳制 / 旧配置兼容")
def t_typography_config(base: str) -> str:
    from dskit.config import Config
    from ui import fonts

    c = Config()
    assert (c.chat_pad_x, c.chat_line_height, c.chat_font_size) == (36, 1.85, 16)
    assert c.chat_font_family == "" and c.chat_font_name == ""

    # 越界值被钳制，非法 family 回退
    bad = Config.from_dict({
        "chat_pad_x": 999, "chat_line_height": 99, "chat_font_size": 1,
        "chat_font_family": "custom", "chat_font_name": "../../evil.ttf",
    })
    assert (bad.chat_pad_x, bad.chat_line_height, bad.chat_font_size) == (120, 2.6, 12)
    assert bad.chat_font_name == "evil.ttf"          # 路径穿越被 basename 化
    c2 = Config.from_dict({"chat_font_family": "custom", "chat_font_name": ""})
    assert c2.chat_font_family == ""                  # custom 但无文件时回退默认

    # 旧配置（无新字段）自动获得舒适阅读默认值
    old = Config.from_dict({"api_key": "sk-test"})
    assert (old.chat_pad_x, old.chat_font_size) == (36, 16)

    # 字段往返持久化
    c.chat_pad_x, c.chat_line_height, c.chat_font_size = 72, 2.2, 20
    c.chat_font_family = "songti"
    c.normalize()
    r = Config.from_dict(c.to_dict())
    assert (r.chat_pad_x, r.chat_line_height, r.chat_font_size, r.chat_font_family) == (72, 2.2, 20, "songti")
    return "默认值 / 钳制 / 兼容 / 往返均正确"


@case("排版：字体预设与自定义字体安全")
def t_typography_fonts(base: str) -> str:
    import tempfile
    from pathlib import Path
    from dskit.config import Config
    from ui import fonts

    keys = [k for k, _l, _c in fonts.FONT_PRESETS]
    assert "" in keys and len(keys) >= 8
    for k in keys:
        css = fonts.family_css(k)
        assert css and "{" not in css and "}" not in css and "url(" not in css
    # family_css 不接受任意用户输入，未知 key 一律回退系统默认
    assert fonts.family_css("__injected__") == fonts.family_css("")
    # 字体上传的扩展名与大小校验
    import tempfile as _tf
    from pathlib import Path as _P
    exe = _P(_tf.mkdtemp()) / "bad.exe"
    exe.write_bytes(b"x")
    try:
        fonts.import_font(exe)
        raise AssertionError("应拒绝非字体扩展名")
    except ValueError:
        pass

    d = Path(tempfile.mkdtemp()) / "My Font v2.ttf"
    d.write_bytes(b"OTTO-fake" * 8)
    name = fonts.import_font(d)
    assert name == "MyFontv2.ttf" and "/" not in name and " " not in name
    css, family = fonts.font_face_rules(name)
    assert css.startswith('@font-face{font-family:"DSCustomFont"')
    assert "base64," in css and "DSCustomFont" in family
    fonts.remove_font(name)
    assert fonts.font_face_rules(name)[0] == ""      # 文件缺失时安全回退

    p = fonts.style_payload(Config())
    assert p["pad_x"] == 36 and p["font_size"] == 16 and "line_height" in p
    assert "font_face" in p
    light = fonts.style_payload(Config(), with_font=False)
    assert "font_face" not in light                   # 增量更新不重传大字符串
    return "预设 / 安全文件名 / base64 注入 / 回退 / 增量更新均正确"


@case("更新：404（仅预发布/草稿）与 403 限流文案")
def t_update_http_errors(base: str) -> str:
    from unittest.mock import patch
    from dskit import updater

    class Resp:
        def __init__(self, code: int) -> None:
            self.status_code = code

        def json(self):  # noqa: ANN201
            return {}

    with patch.object(updater.requests, "get", return_value=Resp(404)):
        r = updater.check_update(repo="o/r", current="0.1.1")
    assert not r.ok and "未找到正式版" in r.message and "预发布" in r.message

    with patch.object(updater.requests, "get", return_value=Resp(403)):
        r = updater.check_update(repo="o/r", current="0.1.1")
    assert not r.ok and "上限" in r.message

    with patch.object(updater.requests, "get", return_value=Resp(500)):
        r = updater.check_update(repo="o/r", current="0.1.1")
    assert not r.ok and "HTTP 500" in r.message
    return "404 / 403 / 5xx 均有明确中文提示"


def tempfile_dir() -> Path:
    import tempfile

    return Path(tempfile.gettempdir())


# --------------------------------------------------------------------------- 运行
@case("Web 外壳：语音结果追加走 input_append，不覆盖手输内容")
def t_web_input_append(base: str) -> str:
    from ui import shell_ui

    class _App:
        def __init__(self) -> None:
            self.posts: list[tuple] = []

        def post(self, t, d=None) -> None:
            self.posts.append((t, d))

    app = _App()
    inp = shell_ui.JsInput(app, model="deepseek-flash", thinking=False, web=False)
    inp.set_text("你好")
    inp.append_text("世界")
    assert app.posts[-1] == ("input_append", "世界")
    assert inp.get_text() == "你好世界"
    return "ASR 追加不再触发 AttributeError，也不清掉已输入内容"


@case("Web 外壳：思考/联网开关立即生效（读 cfg 而非启动快照）")
def t_web_toggle_live(base: str) -> str:
    import types
    from ui.window import App

    cfg = types.SimpleNamespace(model="deepseek-flash", thinking=True,
                                reasoning_effort="high", web_search=False, read_url=True)
    # 故意不给 input 任何 toggle 属性：旧实现读 toggle.get() 会直接 AttributeError
    fake = types.SimpleNamespace(cfg=cfg, input=types.SimpleNamespace())
    assert App._current_opts(fake)["thinking"] is True
    assert App._current_opts(fake)["web_search"] is False
    return "请求参数取自 cfg，点击开关后立即生效"


@case("会话：切换会话清空编辑态，避免跨会话误删历史")
def t_edit_state_reset(base: str) -> str:
    from unittest.mock import MagicMock
    from ui.window import App
    from dskit.session import Session

    m = MagicMock()
    m.streaming = False
    m._stream_sid = "other"
    m._editing_index = 3
    m._editing_sid = "A"
    m.store.load.return_value = Session(id="B")
    App.open_session(m, "B")
    assert m._editing_index is None and m._editing_sid is None
    return "open_session 重置编辑索引与来源会话 id"


@case("隐私：关闭保存历史后对话内容不落盘，仅存元数据骨架")
def t_no_history_persist(base: str) -> str:
    import json, tempfile, types
    from pathlib import Path
    from ui.window import App
    from dskit.session import Session, SessionStore

    root = Path(tempfile.mkdtemp())
    store = SessionStore(root / "sessions")
    s = Session(model="m")
    s.add_user("秘密对话内容")
    f = types.SimpleNamespace(cfg=types.SimpleNamespace(save_history=False), store=store)

    App._persist(f, s)
    assert not list((root / "sessions").glob("*.json")), "关闭历史却写了对话内容"
    App._persist_meta(f, s)
    files = list((root / "sessions").glob("*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text(encoding="utf-8"))
    assert data["messages"] == [], data
    assert data["title"] == s.title
    return "内容不落盘；标题/置顶仍可保存为空壳，会话列表不失效"


@case("引用：角色取当前被引用消息，空 context 不崩")
def t_quote_role(base: str) -> str:
    from unittest.mock import MagicMock
    from ui.window import App

    q = MagicMock()
    q.quotes = []
    App._add_quote(q, {"picked": "引用文字", "role": "assistant",
                       "context": [{"role": "user"}, {"role": "assistant"}, {"role": "user"}]})
    assert q.quotes[-1]["role"] == "assistant"
    App._add_quote(q, {"picked": "再引用", "context": []})
    return "顶层 role 优先；空 context 不再 IndexError"


@case("Tk/回退模式：post 安全丢弃，不依赖 WebView 属性")
def t_post_tk_safe(base: str) -> str:
    import types
    from ui.window import App

    App.post(types.SimpleNamespace(_web=False), "toast", {"x": 1})
    return "无 _pending_posts / _wv 也不抛 AttributeError"


@case("配置：环境变量注入只在内存生效，save 不落盘")
def t_config_env_not_persisted(base: str) -> str:
    import tempfile
    from dataclasses import fields
    from pathlib import Path
    from unittest.mock import patch
    import dskit.config as config_mod
    from dskit.config import Config

    path = Path(tempfile.mkdtemp()) / "config.json"
    path.write_text(json.dumps({
        "api_key": "sk-disk", "base_url": "https://disk.example.com", "theme": "dark",
    }), encoding="utf-8")
    env = {"DEEPSEEK_API_KEY": "sk-env-secret", "DEEPSEEK_BASE_URL": "https://env.example.com"}
    with patch.dict(os.environ, env), patch.object(config_mod, "migrate_legacy", lambda: None):
        cfg = Config.load(path)
        assert cfg.api_key == "sk-env-secret" and cfg.base_url == "https://env.example.com"
        names = {f.name for f in fields(cfg)}
        assert not {"_env_fields", "_disk_raw", "_env_injected"} & names, "内部属性泄漏成 dataclass 字段"
        cfg.save(path)
        text = path.read_text(encoding="utf-8")
        saved = json.loads(text)
        assert saved["api_key"] == "sk-disk" and saved["base_url"] == "https://disk.example.com", saved
        assert saved["theme"] == "dark"
        assert "sk-env-secret" not in text and "env.example.com" not in text, "env 值落盘了"
        assert not {"_env_fields", "_disk_raw", "_env_injected"} & set(saved), "内部属性写进了 config.json"
    return "env 值只在内存生效；磁盘保持原值，内部属性不入库"


@case("配置：env 注入后用户主动改 Key 仍可落盘")
def t_config_env_user_override(base: str) -> str:
    import tempfile
    from pathlib import Path
    from unittest.mock import patch
    import dskit.config as config_mod
    from dskit.config import Config

    path = Path(tempfile.mkdtemp()) / "config.json"
    path.write_text(json.dumps({"api_key": "sk-disk", "base_url": "https://disk.example.com"}), encoding="utf-8")
    env = {"DEEPSEEK_API_KEY": "sk-env-secret", "DEEPSEEK_BASE_URL": "https://env.example.com"}
    with patch.dict(os.environ, env), patch.object(config_mod, "migrate_legacy", lambda: None):
        cfg = Config.load(path)
        cfg.api_key = "sk-user-set"
        cfg.save(path)
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["api_key"] == "sk-user-set", saved
        assert "sk-env-secret" not in path.read_text(encoding="utf-8"), "env 值落盘了"
        # base_url 未被用户改动，仍等于注入值，应还原成磁盘原值
        assert saved["base_url"] == "https://disk.example.com", saved
    return "用户新设 Key 落盘；未改动的 base_url 仍还原磁盘原值"


@case("绘图：函数图像出 SVG，渐近线自动断开")
def _case_plot_function(base: str) -> str:
    from dskit import pyexec

    res = pyexec.run(
        "\n".join(
            [
                "import math",
                "import dsplot as dp",
                "dp.figure(title='tan', ylim=(-6, 6))",
                "dp.fplot(lambda x: math.tan(x), -6.28, 6.28, 600)",
                "dp.show()",
            ]
        )
    )
    assert res.error == "", res.error
    assert len(res.svgs) == 1, len(res.svgs)
    svg = res.svgs[0]
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert svg.count("<polyline") >= 4, svg.count("<polyline")
    return f"SVG {len(svg)} 字节，渐近线断成 {svg.count('<polyline')} 段"


@case("绘图：几何图等比例，直角标记不封口")
def _case_plot_geometry(base: str) -> str:
    from dskit import pyexec

    res = pyexec.run(
        "\n".join(
            [
                "import dsplot as dp",
                "dp.figure(width=460, height=460, grid=False, equal=True)",
                "dp.polygon([(0,0),(4,0),(0,3)])",
                "dp.angle((0,0),(4,0),(0,3), r=0.5, label='90°')",
                "dp.show()",
            ]
        )
    )
    assert res.error == "", res.error
    svg = res.svgs[0]
    assert 'width="460" height="460"' in svg
    # 直角标记必须是开口折线；只有三角形本体是 polygon
    assert svg.count("<polygon") == 1, svg.count("<polygon")
    assert "<polyline" in svg and "90°" in svg
    return "等比例视口正确，直角标记为开口折线"


@case("绘图：自由画布 + 任意路径，坐标自己算")
def _case_plot_canvas(base: str) -> str:
    from dskit import pyexec

    res = pyexec.run(
        "\n".join(
            [
                "import dsplot as dp",
                "dp.canvas(400, 300, caption='图 1 自由画布')",
                "dp.line(20, 20, 380, 280)",
                "dp.path([('M', 40, 260), ('C', 120, 120, 260, 380, 340, 60)])",
                "dp.ellipse(200, 150, 60, 30)",
                "dp.dot(200, 150, 4)",
                "dp.text(200, 40, 'H_2O', size=14)",
                "dp.show()",
            ]
        )
    )
    assert res.error == "", res.error
    svg = res.svgs[0]
    assert "<path" in svg and "<ellipse" in svg and "<polyline" in svg
    assert "图 1 自由画布" in svg
    # canvas 是自由画布：不应该出现坐标轴与刻度
    assert 'stroke-opacity="0.55"' not in svg
    return f"{len(svg)} 字节，含路径/椭圆/文本，无坐标轴"


@case("绘图：y 向下画布不左右镜像（左文右图布局）")
def _case_plot_canvas_no_mirror(base: str) -> str:
    """回归：canvas 用 y 向下坐标（ylim=(高,0)），跨度 y1-y0 为负，
    若 _fit 里直接除会算出负缩放比、把 x 轴镜像反掉——文字跑到右边、图形跑到左边。"""
    from dskit import pyexec

    res = pyexec.run(
        "\n".join(
            [
                "import dsplot as dp",
                "dp.canvas(400, 300, caption='左文右图')",
                "dp.text(20, 20, '左标题', size=14)",
                "dp.rect(220, 30, 160, 200)",      # 右侧放一个矩形当"图"
                "dp.show()",
            ]
        )
    )
    assert res.error == "", res.error
    svg = res.svgs[0]

    import re
    # 标题"左标题"应落在画布左半区（x < 200），而不是被镜像到右边
    tm = re.search(r'<text[^>]*>([^<]*左标题[^<]*)</text>', svg)
    assert tm is not None, "找不到'左标题'文本"
    tx = float(re.search(r'x="([\d.]+)"', tm.group(0)).group(1))
    assert tx < 200.0, f"标题被镜像到 x={tx}"
    # 右侧矩形也应落在右半区（x > 200）
    rm = re.search(r'<rect[^>]*>', svg)
    assert rm is not None, "找不到矩形"
    rx = float(re.search(r'x="([\d.]+)"', rm.group(0)).group(1))
    assert rx > 200.0, f"矩形跑到左边 x={rx}"
    return f"标题 x={tx:.0f}（左），矩形 x={rx:.0f}（右），无镜像"


@case("绘图：文本上下标与希腊字母")
def _case_plot_richtext(base: str) -> str:
    from dskit import dsplot as dp

    html = dp._rich_text(0, 0, "F_1=\\mu mg\\cos\\theta", 13, "#000")
    assert 'baseline-shift="sub"' in html, html
    assert "μ" in html and "θ" in html, html
    up = dp._rich_text(0, 0, "x^2", 13, "#000")
    assert 'baseline-shift="super"' in up, up
    return "下标 / 上标 / 希腊字母均正确"


@case("绘图：图论图默认教材风（无坐标轴、带图注）")
def _case_plot_graph_style(base: str) -> str:
    from dskit import pyexec

    res = pyexec.run(
        "\n".join(
            [
                "import dsplot as dp",
                "dp.figure(width=520, height=360, caption='红边=最小生成树边')",
                "dp.graph({'A': (0, 0), 'B': (0, 3), 'C': (2, 0), 'D': (2, 3)},",
                "         [('A','B',3),('B','D',2,{'hi':True,'badge':1}),('A','C',2)])",
                "dp.show()",
            ]
        )
    )
    assert res.error == "", res.error
    svg = res.svgs[0]
    assert 'stroke-opacity="0.55"' not in svg, "图论图不该画坐标轴"
    assert "红边=最小生成树边" in svg
    # 节点和圈号现在都输出 <ellipse>（非等比例时也才对得上数据坐标）
    assert svg.count("<ellipse") == 5, svg.count("<ellipse")   # 4 个节点 + 1 个圈号
    return "无坐标轴，图注与圈号都在"


@case("绘图：对数坐标按数量级打刻度")
def _case_plot_log(base: str) -> str:
    from dskit import pyexec

    res = pyexec.run(
        "\n".join(
            [
                "import dsplot as dp",
                "dp.figure(width=480, height=360, yscale='log')",
                "dp.plot([1, 10, 100, 1000], [1, 100, 10, 10000])",
                "dp.show()",
            ]
        )
    )
    assert res.error == "", res.error
    svg = res.svgs[0]
    for tick in ("1", "10", "100", "1000"):
        assert f">{tick}</text>" in svg, tick
    return "1/10/100/1000 刻度齐全"


@case("绘图：$...$ 标注交给前端 KaTeX 排真排版")
def _case_plot_katex_label(base: str) -> str:
    from dskit import pyexec

    res = pyexec.run(
        "\n".join(
            [
                "import dsplot as dp",
                "dp.figure(width=420, height=320, title='$y=x^2$', caption='面积 $S=\\\\frac{4}{3}$')",
                "dp.text(1, 2, r'$A(1,0)$', size=13)",
                "dp.text(1, 1, '普通 _文本', size=13)",
                "dp.show()",
            ]
        )
    )
    assert res.error == "", res.error
    svg = res.svgs[0]
    assert svg.count('class="kxfig"') == 3, svg.count('class="kxfig"')   # 标题 + 标注 + 图注
    assert 'data-tex="$y=x^2$"' in svg
    # 降级文本要留着：JS 没跑起来（或 KaTeX 未就绪）时仍然能看
    assert 'class="kxfig-fb"' in svg
    assert "frac" not in svg.split('class="kxfig-fb"')[1][:80]
    # 不带 $ 的仍走轻量标记，不产生 foreignObject 占位
    assert svg.count('class="kxfig"') == 3
    return "3 处转 foreignObject 占位，降级文本已去 LaTeX 记号"


@case("绘图：坐标带多余分量不会让面片静默消失")
def _case_plot_extra_dim(base: str) -> str:
    from dskit import pyexec

    # 模型经常把深度一起放进点里：(x, y, depth)。以前解包失败会把整块跳过，
    # 结果"执行成功但没有面"——曲面直接消失且不给任何提示。
    res = pyexec.run(
        "\n".join(
            [
                "import dsplot as dp",
                "dp.canvas(300, 300)",
                "dp.polygon([(10, 10, 9), (200, 10, 9), (200, 200, 9)], fill='#88aaff')",
                "dp.show()",
            ]
        )
    )
    assert res.error == "", res.error
    assert "<polygon" in res.svgs[0], "三元组坐标没有画出面片"

    bad = pyexec.run("\n".join(["import dsplot as dp", "dp.canvas(200,200)",
                                 "dp.polygon(['oops', 'nope'])", "dp.show()"]))
    assert bad.svgs, bad.error
    assert "polygon 的点不是" in bad.stdout, bad.stdout
    return "多余分量可用；坏坐标会给出可读告警"


@case("绘图沙箱：拒绝文件/网络/动态执行")
def _case_plot_sandbox(base: str) -> str:
    from dskit import pyexec

    bad = [
        "import os",
        "import subprocess",
        "open('x.txt','w')",
        "eval('1+1')",
        "().__class__.__bases__",
        "__import__('os')",
    ]
    blocked = 0
    for code in bad:
        res = pyexec.run(code)
        assert res.error, f"未被拦截：{code}"
        assert not res.svgs
        blocked += 1
    return f"{blocked} 类危险操作全部被 AST 白名单拦截"


@case("绘图沙箱：死循环按超时中断")
def _case_plot_timeout(base: str) -> str:
    from dskit import pyexec

    start = time.time()
    res = pyexec.run("\n".join(["i = 0", "while True:", "    i += 1"]), timeout=1)
    cost = time.time() - start
    assert res.error and "中断" in res.error, res.error
    assert cost < 6, cost
    return f"{cost:.1f}s 中断"


@case("配置：Python 绘图默认开启，超时值被钳制")
def _case_plot_config(base: str) -> str:
    cfg = Config()
    assert cfg.py_plot_enabled is True
    cfg2 = Config.from_dict({"py_plot_enabled": False, "py_plot_timeout": 9999})
    assert cfg2.py_plot_enabled is False
    assert 2.0 <= cfg2.py_plot_timeout <= 60.0, cfg2.py_plot_timeout
    assert "py_plot_enabled" in Config().to_dict()
    return "默认开启、可关闭、超时钳制在 2-60s"


@case("工具调用：tool_calls 与 tool 结果成对进入 API 消息")
def _case_tool_messages(base: str) -> str:
    from dskit.client import ChatStream
    from dskit.session import Session

    client = make_client(base)
    stream = ChatStream(client, {})
    stream._absorb_local_tool_calls(
        [{"index": 0, "id": "call_1", "type": "function",
          "function": {"name": "python_plot", "arguments": '{"code":"im'}}]
    )
    stream._absorb_local_tool_calls(
        [{"index": 0, "function": {"arguments": 'port dsplot"}'}}]
    )
    stream.text = "画图"
    msg = stream.assistant_message()
    assert msg["tool_calls"][0]["id"] == "call_1"
    args = json.loads(msg["tool_calls"][0]["function"]["arguments"])
    assert args["code"] == "import dsplot", args

    sess = Session()
    sess.add_user("画个图")
    sess.add_assistant(msg)
    sess.add_assistant({"role": "tool", "tool_call_id": "call_1", "content": "已生成 1 张图"})
    sess.add_assistant({"role": "assistant", "content": "好了"})
    api = sess.to_api_messages("sys")
    assert [m["role"] for m in api] == ["system", "user", "assistant", "tool", "assistant"]
    assert api[3]["tool_call_id"] == api[2]["tool_calls"][0]["id"]
    return "分片 arguments 合并正确，tool 消息与调用 id 对齐"


@case("交互绘图：python_viser 场景/滑块/KaTeX 标注")
def test_pyviser_channel(base):
    from dskit import pyexec, viser_channel, viser_html

    code = r'''
import dsvis as dv
import math
r = dv.param('半径', 1.0, 0.3, 2.0, 0.1)
dv.canvas(mode='3d', caption=r'球面 $R=1$')
dv.surface(lambda u, v: (r * math.sin(v) * math.cos(u), r * math.sin(v) * math.sin(u), r * math.cos(v)),
           (0, 2 * math.pi), (0, math.pi), nu=8, nv=12, name='球面')
dv.curve3d([(math.cos(t), math.sin(t), 0) for t in [i * 0.1 for i in range(63)]],
           color=(220, 100, 60), width=2.0, name='截线')
dv.panel(r'半径 $R=1$')
dv.show()
'''
    caption = "自测：交互球面"
    result = pyexec.run_interactive(code, caption=caption)
    assert result.ok, result.error
    assert result.url.startswith("http://127.0.0.1:")
    fig = viser_channel.get_figure(code, caption)
    assert "半径" in fig.controls, "参数滑块没有生成"
    fig.controls["半径"].value = 1.6
    time.sleep(0.8)
    assert abs(fig.params["半径"] - 1.6) < 1e-6, "滑块变化没有触发重算"
    panel = viser_html.panel_html([("dv-cap", r"半径 $R=1.6$")])
    assert "renderMixed" in panel and "data-kx" in panel, "KaTeX 混排面板缺失"
    assert "katex" in panel.lower(), "KaTeX 引擎未内嵌"
    viser_channel.close_all()
    return f"URL={result.url} 滑块重算 OK，KaTeX 面板 OK"


@case("聊天页：交互图卡不能吞掉整条助手回复")
def test_chat_viser_card_render(base):
    """回归：viserCard 漏写字符串拼接会让 querySelector('iframe') 抛异常，
    而 handle() 曾把异常全吞掉，导致助手消息整条消失（只剩用户气泡）。"""
    import subprocess
    import tempfile

    from ui.chat_html import CHAT_HTML

    mock = """<script>
window.chrome={webview:{_ls:[],addEventListener:function(t,c){this._ls.push(c)},postMessage:function(){}}};
</script>"""
    inject = """<script>setTimeout(function(){
var d={type:'history',data:{model:'test',cny_rate:7.1,messages:[
  {role:'user',content:'画个交互图',index:0},
  {role:'assistant',content:'这是正文，必须可见。 {{viser:1}}',model:'test',index:1,
   visers:[{url:'http://127.0.0.1:1/',caption:'交互视图'}]}
]}};
window.chrome.webview._ls.forEach(function(cb){cb({data:d});});
},300);</script>"""
    edge = next((p for p in (
        r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
        r"C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    ) if Path(p).exists()), "")
    assert edge, "找不到 Edge，无法验证聊天页渲染"
    fd, path = tempfile.mkstemp(suffix=".html")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(mock + CHAT_HTML + inject)
        proc = subprocess.run(
            [edge, "--headless=new", "--disable-gpu", "--no-first-run",
             "--virtual-time-budget=5000", "--dump-dom", Path(path).as_uri()],
            capture_output=True, text=True, timeout=40,
        )
        dom = proc.stdout
        assert 'data-role="assistant"' in dom, "助手消息没有被渲染（整条被异常吞掉）"
        assert "这是正文，必须可见" in dom, "助手正文丢失"
        assert "viser-wrap" in dom and "<iframe" in dom, "交互图卡没有生成 iframe"
    finally:
        Path(path).unlink(missing_ok=True)
    return "助手正文与交互图卡均正常渲染"


@case("聊天页：KaTeX 缺席时公式降级，不露 $ 货币符号")
def test_katex_fallback(base):
    from ui.chat_html import CHAT_HTML

    assert "function texFallback" in CHAT_HTML, "缺少公式降级函数"
    assert "if(!KX.ready || !window.katex) return;" not in CHAT_HTML.split("function bindMath")[1].split("// ---------------- Mermaid")[0], \
        "bindMath 仍在引擎缺席时提前返回，占位不会创建"
    # 降级规则覆盖：上下标 / 分式 / 希腊字母 / 符号
    import re
    js = CHAT_HTML
    m = re.search(r"var KX_SUP = \{([^}]*)\}", js)
    assert m and "⁰" in m.group(1) and "ⁿ" in m.group(1), "上标映射缺失"
    m = re.search(r"var KX_GREEK = \{([^}]*)\}", js)
    assert m and "alpha" in m.group(1) and "π" in m.group(1), "希腊字母映射缺失"
    assert "\\frac\\{([^{}]*)\\}\\{([^{}]*)\\}" in js, "分式降级缺失"
    return "降级文本 + 占位创建均就位"


@case("交互绘图：鼠标拖点触发重算")
def test_viser_drag_point(base):
    from dskit import pyexec, viser_channel

    code = r'''
import dsvis as dv, math
P = dv.dragged('P', default=(1.2, 0.7, 0))
dv.canvas(mode='3d', caption='拖点')
dv.surface(lambda u,v: (math.cos(u), math.sin(u), v), (0, 6.28), (-1, 1), nu=8, nv=6)
dv.drag_point(P, name='P')
dv.show()
'''
    result = pyexec.run_interactive(code, caption='拖拽自测')
    assert result.ok, result.error
    fig = viser_channel.get_figure(code, '拖拽自测')
    assert fig.error == '', fig.error
    assert "交互" in viser_channel._PANEL_LABEL, "Viser 面板标题未中文化"
    # 模拟拖拽回调写入新坐标再重算：节点与手柄必须复用，不能中途 remove。
    before = dict(fig._node_map)
    handle = fig._drag_handles['P']
    cb = handle._impl.drag_cb[0].callback

    class Ev:
        def __init__(self, phase, pos):
            self.phase = phase
            self.end_position = pos

    cb(Ev('start', (1.25, 0.75, 0.0)))
    cb(Ev('update', (2.05, 0.35, 0.1)))
    cb(Ev('end', (2.05, 0.35, 0.1)))
    assert fig.error == '', fig.error
    assert abs(fig.params['__drag__P.x'] - 2.0) < 1e-6, "拖拽未保留抓取偏移"
    assert fig._drag_handles['P'] is handle, "拖动手柄被重建，手势会被掐断"
    assert set(fig._node_map) == set(before), "增量重绘改变了场景节点集合"
    for label, node in before.items():
        assert fig._node_map[label] is node, label + " 被重建"
    viser_channel.close_all()
    return "drag_point 绑定 + 增量重绘 + 中文面板 OK"


@case("外壳消息：viser_action 与块 finalize 参数对齐")
def test_shell_viser_wiring(base):
    from ui import shell_html, shell_ui, window

    assert "viser_action" in Path("ui/window.py").read_text(encoding="utf-8").split(
        "def _on_web_message")[1].split("def _export_mermaid_svg")[0], \
        "外壳消息处理未分发 viser_action"
    import inspect
    for cls in (shell_ui.JsBlock,):
        params = inspect.signature(cls.finalize).parameters
        assert "visers" in params, f"{cls.__name__}.finalize 缺 visers 参数"
    from ui.chat_view import AssistantBlock
    assert "visers" in inspect.signature(AssistantBlock.finalize).parameters, \
        "AssistantBlock.finalize 缺 visers 参数"
    return "按钮分发与 finalize 签名一致"


@case("聊天页：长内容时一键到底按钮")
def test_to_bottom_button(base):
    from ui.chat_html import CHAT_HTML
    from ui.shell_html import SHELL_HTML

    assert "class=\"to-bottom\"" in CHAT_HTML, "聊天页缺一键到底按钮"
    assert "class=\"to-bottom\"" in SHELL_HTML, "外壳页缺一键到底按钮"
    assert "function updateToBottom" in CHAT_HTML, "缺按钮显隐逻辑"
    assert "e.target.closest('.to-bottom')" in CHAT_HTML, "按钮没有点击绑定"
    return "两种页面均含按钮与显隐/点击逻辑"


@case("演示开关 + 交互图可改代码本地重绘")
def test_demo_toggle_and_code_editor(base):
    from dskit.config import Config
    from ui.chat_html import CHAT_HTML
    from ui.shell_html import SHELL_HTML

    cfg = Config()
    assert cfg.viser_enabled is False, "交互几何默认应关闭，点演示才开"
    cfg.viser_enabled = True
    cfg.normalize()
    assert cfg.viser_enabled is True
    assert "function openCodeEditor" in CHAT_HTML and "type:'viser_rerun'" in CHAT_HTML
    assert 'data-vis-act="edit"' in CHAT_HTML
    assert 'data-vis-act="embed"' not in CHAT_HTML, "内嵌窗口按钮应删掉"
    # 「助手」是可多轮对话的，不是一句话直接改代码
    for token in ("type:'ai_chat'", "ai_chat_result", "function applyAiChatResult",
                  "class=\"ai-head\">助手", "ai-apply", "ds-close"):
        assert token in CHAT_HTML, token + " 助手对话区缺失"
    assert "ai-input" in CHAT_HTML, "助手输入框缺失"
    assert "aiAddImage" in CHAT_HTML and "addEventListener('paste'" in CHAT_HTML, "不支持粘贴截图"
    assert "ai-img" not in CHAT_HTML and "ai-file" not in CHAT_HTML, "助手里多余的图片按钮应删掉"
    # 主输入框的附件/粘贴入口照旧保留
    assert "ta.addEventListener('paste'" in SHELL_HTML and "b-clip" in SHELL_HTML, \
        "主输入框的粘贴/附件入口不能删"
    for gone in ("让 AI 改", "不会写代码", "例如：把椭圆", "dsButton('取消'", "ai_edit_result"):
        assert gone not in CHAT_HTML, gone + " 应已移除"
    assert "case 'demo_open'" not in CHAT_HTML, "演示模板面板不该还在"
    shell = SHELL_HTML
    assert "msg.data.key === 'viser' ? 'b-demo'" in shell, "开关状态没回传按钮"
    assert "#b-demo.on" not in shell, "演示按钮不该用单独的强色，会和另外两个开关不和谐"
    assert "type:'toggle', data:{key:'viser'" in shell, "演示按钮没发开关消息"
    assert "<span>联网搜索</span>" in shell and "<span>交互演示</span>" in shell, "按钮文案没改"
    assert "ai_chat_status:1" in shell, "助手对话消息没转发到聊天页"
    win = Path("ui/window.py").read_text(encoding="utf-8")
    for token in ("def _on_viser_change", "allow_viser", 'key == "viser"', "def _on_viser_rerun",
                  "def _ai_chat_reply", "def _on_ai_chat", "ai_chat_done", "ai_chat=lambda",
                  "open_viser_preview", "def _bridge_rerun", "model_supports_vision"):
        assert token in win, token + " 未接上"
    bridge = Path("ui/viser_bridge.py").read_text(encoding="utf-8")
    for token in ("'/ai_chat'", "'/rerun'", "<iframe", "改代码", "class=\"ai-head\">助手",
                  "id=\"close\"", "ai_chat: Callable", "images"):
        assert token in bridge, token + " 桥接页缺失"
    assert "'/ai_edit'" not in bridge, "旧的一次性改代码接口应删掉"
    assert "img-btn" not in bridge and 'id="file"' not in bridge, "桥接页多余的图片按钮应删掉"
    assert "addEventListener('paste'" in bridge, "桥接页不能粘贴截图"
    # 助手给完整代码后自动替换代码框；回复里的 $...$ 要过 KaTeX
    assert "applyAiChatResult" in CHAT_HTML and "bindMath(el)" in CHAT_HTML, "助手回复没渲染公式"
    assert "c.value = d.code" in CHAT_HTML and "应用这段代码" not in CHAT_HTML, "新代码没有自动替换"
    assert "renderMixed" in bridge and "__KATEX_CSS__" in bridge, "桥接页助手回复没渲染公式"
    assert "document.getElementById('code').value=d.code" in bridge, "桥接页新代码没自动替换"
    assert "img-chip" in SHELL_HTML and ".chip.img-chip .chip-thumb" in SHELL_HTML, "贴图缩略图没改成大卡片"
    win_src = Path("ui/window.py").read_text(encoding="utf-8")
    assert 'opts: dict = {"temperature": 0.3, "thinking": False}' in win_src, \
        "助手改代码不该设 max_tokens 上限"
    assert "代码输出被截断" in win_src, "截断没有明确提示"
    assert "严禁写「...」" in win_src, "没有要求助手输出完整代码"
    # text(color=) 兼容 + 助手对话持久化
    vis = Path("dskit/dsvis.py").read_text(encoding="utf-8")
    assert "color: Any = \"\", **_extra: Any" in vis, "dv.text(color=) 会让 AI 代码崩掉"
    for token in ("ai_chat_save", "aiSaveChat", "def _save_viser_chat", 'kind == "ai_chat_save"'):
        assert token in CHAT_HTML or token in win_src, token + " 对话持久化没接上"
    assert "chat:chat" in CHAT_HTML, "改代码按钮没带上对话历史"
    assert '"chat": (data or {}).get("chat")' in win_src, "编辑弹窗没拿到对话历史"
    assert "'/chat_save'" in bridge and "__CHAT__" in bridge, "桥接页对话没持久化"
    channel = Path("dskit/viser_channel.py").read_text(encoding="utf-8")
    assert "configure_theme(show_share_button=False)" in channel, "Share 按钮没隐藏"
    return "交互演示开关 + 助手多轮对话（可发图、放大/独立网页同步）+ Share 已隐藏"


@case("几何画板式交互：约束拖动 / 轨迹 / 动画 / 点击展开")
def test_geom_interactions(base):
    from dskit import dsvis
    from dskit.pyexec import VISER_TOOL_SPEC

    dsvis.reset()
    dsvis.param('t', 0.0, 0.0, 6.28, 0.02, animate=True, speed=20)
    dsvis.drag_point((1, 1, 0), name='P',
                     constrain=lambda x, y, z: (x, y, 0.0), clickable=True)
    dsvis.track('P', max_points=25)
    dsvis.text('P', (1, 1, 0))
    sc = dsvis.show()
    assert sc.node_labels and sc.node_labels[0]['text'] == 'P'
    assert sc.param_specs['t']['animate'] is True
    assert sc.param_specs['t']['speed'] == 20.0
    assert sc.draggables[0]['constrain'](2, 3, 9) == (2, 3, 0.0)
    assert sc.draggables[0]['clickable'] is True
    assert sc.tracks and sc.tracks[0]['max_points'] == 25
    dsvis.reset()
    assert dsvis.toggled('A', default=False) is False
    dsvis._param_values['__click__A'] = 1.0
    assert dsvis.toggled('A') is True
    spec = str(VISER_TOOL_SPEC)
    for token in ('constrain', 'track', 'clickable', 'toggled', 'animate', '思维导图', 'dv.text'):
        assert token in spec, token + ' 没写进工具说明'
    channel = Path('dskit/viser_channel.py').read_text(encoding='utf-8')
    for token in ('_constraints', '_collect_tracks', '_start_anim', '_add_node_labels',
                  'handle.on_click', '__click__', '_anim_updating'):
        assert token in channel, token + ' 渲染器未接上'
    return '约束拖动/轨迹/动画/点击展开由 AI 自由组合，无内置导图模板'


def main() -> int:
    os.environ.pop("HTTP_PROXY", None)
    os.environ.pop("HTTPS_PROXY", None)
    os.environ.pop("ALL_PROXY", None)

    server, base = start_server()
    print(f"假服务器已启动：{base}\n")

    passed = 0
    failed: list[tuple[str, str]] = []
    for name, fn in CASES:
        start = time.time()
        try:
            detail = fn(base)
            passed += 1
            print(f"[PASS] {name}  ({(time.time() - start) * 1000:.0f}ms)")
            if VERBOSE:
                print(f"       {detail}")
        except Exception as exc:  # noqa: BLE001
            failed.append((name, f"{type(exc).__name__}: {exc}"))
            print(f"[FAIL] {name}\n       {type(exc).__name__}: {exc}")

    server.shutdown()
    print(f"\n通过 {passed}/{len(CASES)}")
    if failed:
        print("失败项：")
        for name, err in failed:
            print(f"  - {name}: {err}")
        return 1
    print("离线自测全部通过。接下来用真实 Key 跑：python cli.py verify")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

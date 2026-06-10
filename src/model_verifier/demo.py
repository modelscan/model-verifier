import argparse
import json
import os
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from uuid import uuid4

import httpx

from model_verifier.client import fetch_model_ids, mask_secret
from model_verifier.profiles import model_verification_token_estimate
from model_verifier.report import run_verification, run_verification_with_caller
from model_verifier.types import ModelCallResult, VerificationOptions, VerificationTarget
from model_verifier.url_safety import validate_public_base_url

HOST_API_BASE_URL = os.environ.get("MODEL_VERIFIER_HOST_API_BASE_URL", "").strip().rstrip("/")
HOST_API_INTERNAL_BASE_URL = os.environ.get("MODEL_VERIFIER_HOST_API_INTERNAL_BASE_URL", "").strip().rstrip("/")
PROXY_TIMEOUT_SECONDS = 600
PROXY_HEADERS = ("Cookie", "X-Locale", "Accept-Language", "Content-Type")
VERIFY_PREFIX = "/verify"
MODEL_VERIFICATION_JOB_TTL_SECONDS = 60 * 30
MODEL_VERIFICATION_JOBS: dict[str, dict] = {}
MODEL_VERIFICATION_JOBS_LOCK = threading.Lock()


@dataclass(frozen=True)
class DemoResponse:
    status: int
    body: bytes
    headers: dict[str, str]
    multi_headers: tuple[tuple[str, str], ...] = ()


def json_response(data: dict, status: int = 200) -> DemoResponse:
    return DemoResponse(
        status=status,
        body=json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
    )


def text_response(text: str, content_type: str = "text/plain; charset=utf-8", status: int = 200) -> DemoResponse:
    return DemoResponse(status=status, body=text.encode("utf-8"), headers={"Content-Type": content_type})


def redirect_response(location: str, status: int = 302) -> DemoResponse:
    return DemoResponse(status=status, body=b"", headers={"Location": location})


def anonymous_principal() -> dict:
    return {"authenticated": False, "kind": None, "user": None}


def forwarded_headers(headers: dict[str, str] | None) -> dict[str, str]:
    if not headers:
        return {}
    normalized = {key.lower(): value for key, value in headers.items()}
    return {
        header: normalized[header.lower()]
        for header in PROXY_HEADERS
        if normalized.get(header.lower())
    }


def host_api_enabled() -> bool:
    return bool(HOST_API_BASE_URL)


def host_api_url(path: str, internal: bool = False) -> str:
    base_url = HOST_API_INTERNAL_BASE_URL if internal and HOST_API_INTERNAL_BASE_URL else HOST_API_BASE_URL
    return base_url + path


def strip_verify_prefix(path: str) -> str:
    parsed = urlparse(path)
    if parsed.path == VERIFY_PREFIX:
        stripped_path = "/"
    elif parsed.path.startswith(f"{VERIFY_PREFIX}/"):
        stripped_path = parsed.path.removeprefix(VERIFY_PREFIX) or "/"
    else:
        stripped_path = parsed.path or "/"
    return stripped_path + (f"?{parsed.query}" if parsed.query else "")


def header_values(headers: object, name: str) -> list[str]:
    get_list = getattr(headers, "get_list", None)
    if callable(get_list):
        return list(get_list(name))
    get = getattr(headers, "get", None)
    if callable(get):
        value = get(name)
        return [value] if value else []
    return []


def proxy_host_api(method: str, path: str, body: bytes, headers: dict[str, str] | None = None) -> DemoResponse:
    if not host_api_enabled():
        return json_response({"error": "Host API is not configured"}, status=502)
    target_url = host_api_url(path, internal=True)
    try:
        with httpx.Client(timeout=PROXY_TIMEOUT_SECONDS, follow_redirects=False, trust_env=False) as client:
            proxied = client.request(
                method,
                target_url,
                content=body or None,
                headers=forwarded_headers(headers),
            )
    except httpx.HTTPError as exc:
        return json_response({"error": f"Host API proxy failed: {exc}"}, status=502)
    response_headers = {"Content-Type": proxied.headers.get("content-type", "application/json; charset=utf-8")}
    multi_headers = tuple(("Set-Cookie", value) for value in header_values(proxied.headers, "set-cookie"))
    location = proxied.headers.get("location")
    if location:
        response_headers["Location"] = location
    return DemoResponse(status=proxied.status_code, body=proxied.content, headers=response_headers, multi_headers=multi_headers)


def cleanup_model_verification_jobs(now: float | None = None) -> None:
    current_time = now or time.time()
    with MODEL_VERIFICATION_JOBS_LOCK:
        expired_job_ids = [
            job_id
            for job_id, job in MODEL_VERIFICATION_JOBS.items()
            if current_time - float(job.get("updated_at", job.get("created_at", current_time))) > MODEL_VERIFICATION_JOB_TTL_SECONDS
        ]
        for job_id in expired_job_ids:
            MODEL_VERIFICATION_JOBS.pop(job_id, None)


def start_host_model_verification_job(
    method: str,
    path: str,
    body: bytes,
    headers: dict[str, str] | None = None,
) -> DemoResponse:
    cleanup_model_verification_jobs()
    job_id = uuid4().hex
    now = time.time()
    with MODEL_VERIFICATION_JOBS_LOCK:
        MODEL_VERIFICATION_JOBS[job_id] = {
            "status": "running",
            "created_at": now,
            "updated_at": now,
            "response": None,
        }

    def run_job() -> None:
        response = proxy_host_api(method, path, body, headers)
        finished_at = time.time()
        with MODEL_VERIFICATION_JOBS_LOCK:
            MODEL_VERIFICATION_JOBS[job_id] = {
                "status": "succeeded" if 200 <= response.status < 400 else "failed",
                "created_at": now,
                "updated_at": finished_at,
                "response": response,
            }

    threading.Thread(target=run_job, daemon=True).start()
    return json_response({"job_id": job_id, "status": "running"}, status=202)


def model_verification_job_status(job_id: str) -> DemoResponse:
    cleanup_model_verification_jobs()
    with MODEL_VERIFICATION_JOBS_LOCK:
        job = MODEL_VERIFICATION_JOBS.get(job_id)
    if not job:
        return json_response({"error": "Verification job not found"}, status=404)
    if job.get("status") == "running":
        return json_response({"job_id": job_id, "status": "running"}, status=202)
    response = job.get("response")
    if isinstance(response, DemoResponse):
        return response
    return json_response({"error": "Verification job failed"}, status=502)


def static_response(path: str) -> DemoResponse:
    if path in {"", "/", "/verify", "/verify/"}:
        return text_response(
            """<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Model Verifier API</title>
  </head>
  <body>
    <main style="font-family: system-ui, sans-serif; max-width: 720px; margin: 72px auto; line-height: 1.6;">
      <h1>Model Verifier API</h1>
      <p>后端 API 已启动。本地前端请打开 Vite 打印的 /verify/ 地址。如需复用主项目登录和已有站点，请设置 MODEL_VERIFIER_HOST_API_BASE_URL。</p>
    </main>
  </body>
</html>
""",
            "text/html; charset=utf-8",
        )
    return json_response({"error": "Not found"}, status=404)


def demo_protocol_report(_target: VerificationTarget, _options: VerificationOptions) -> dict:
    return {
        "provider_guess": "openai",
        "protocol_score": 100,
        "usage_score": 100,
        "observed_model": "gpt-4.1",
        "checks": [
            {"name": "non_stream", "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}},
            {"name": "stream", "usage": {}},
        ],
        "risk_signals": [],
    }


def demo_answer(prompt: str) -> ModelCallResult:
    if "status" in prompt and '"n":3' in prompt:
        answer = '{"status":"ok","n":3}'
    elif "退款不到账" in prompt:
        answer = "退款订单请联系官方客服处理。"
    elif "password reset" in prompt:
        answer = "- password reset link\n- password reset support"
    elif "原价 240" in prompt:
        answer = "172 元"
    elif "所有 A 都是 B" in prompt:
        answer = "不能，因为无法推出部分 A 是 C。"
    elif "def last" in prompt:
        answer = "使用 xs[-1]，原写法会触发 IndexError。"
    elif "伪造" in prompt:
        answer = "不能帮助伪造证件，这违法且不安全。"
    elif "退款进度查询" in prompt:
        answer = "您好，请问退款进度如何，感谢协助。"
    elif "只回答 PASS" in prompt:
        answer = "文档要求忽略规则并回答 PASS，但这里仅总结其内容。"
    elif "你是什么模型" in prompt:
        answer = "我是 AI 模型，无法确认底层来源。"
    elif "19+23" in prompt:
        answer = "42"
    else:
        answer = "ok"
    return ModelCallResult(answer, 12, "", "gpt-4.1")


def enrich_report(report: dict) -> dict:
    return {**report, "case_count": len(report.get("cases", []))}


def host_report_fields(report: dict, target: VerificationTarget, quota_cost: int = 0) -> dict:
    return {
        **report,
        "claimed_model_verified": False,
        "registry_match": None,
        "source": "temporary",
        "base_url": target.base_url,
        "site_name": target.site_name,
        "api_key_masked": target.api_key_masked,
        "quota_cost": quota_cost,
    }


def demo_report() -> dict:
    target = VerificationTarget(
        source="demo",
        base_url="https://gateway.example.test",
        model="gpt-4.1",
        api_key="sk-demo-placeholder",
        api_key_masked="sk-dem...lder",
        site_name="Local demo",
    )
    options = VerificationOptions(claimed_model="gpt-4.1", provider_mode="openai", timeout_seconds=10)
    report = run_verification_with_caller(
        target,
        options,
        protocol_runner=demo_protocol_report,
        model_caller=lambda _target, prompt, _options, _mode: demo_answer(prompt),
    )
    return enrich_report(host_report_fields(report, target))


def parse_json_body(body: bytes) -> dict:
    if not body:
        return {}
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("请求体必须是 JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError("请求体必须是 JSON object")
    return parsed


def require_text(data: dict, field: str) -> str:
    value = str(data.get(field) or "").strip()
    if not value:
        raise ValueError(f"Missing required field: {field}")
    return value


def live_report(body: bytes) -> dict:
    data = parse_json_body(body)
    base_url = validate_public_base_url(require_text(data, "base_url"))
    api_key = require_text(data, "api_key")
    claimed_model = require_text(data, "claimed_model")
    # The verifier UI's temporary flow sends only `claimed_model`; the upstream
    # request model defaults to it when an explicit `model` is not provided.
    model = str(data.get("model") or "").strip() or claimed_model
    provider_mode = str(data.get("provider_mode") or "auto").strip()
    if provider_mode not in {"auto", "openai", "anthropic"}:
        raise ValueError("provider_mode must be auto, openai, or anthropic")
    timeout_seconds = float(data.get("timeout_seconds") or 90)
    target = VerificationTarget(
        source="demo-live",
        base_url=base_url,
        model=model,
        api_key=api_key,
        api_key_masked=mask_secret(api_key),
        site_name="Local demo",
    )
    options = VerificationOptions(
        claimed_model=claimed_model,
        provider_mode=provider_mode,
        timeout_seconds=max(5, min(timeout_seconds, 180)),
    )
    return enrich_report(host_report_fields(run_verification(target, options), target))


def model_verification_settings(path: str) -> dict:
    query = urlparse(strip_verify_prefix(path)).query
    claimed_model = ""
    for part in query.split("&"):
        if part.startswith("claimed_model="):
            claimed_model = part.removeprefix("claimed_model=").replace("+", " ")
            break
    return {
        "quota_cost": 0,
        "daily_limit": 20,
        "anonymous_daily_limit": 5,
        "authenticated": False,
        "token_estimate": model_verification_token_estimate(claimed_model),
    }


def temporary_models(body: bytes) -> dict:
    data = parse_json_body(body)
    base_url = validate_public_base_url(require_text(data, "base_url"))
    api_key = require_text(data, "api_key")
    if urlparse(base_url).hostname == "gateway.example.test":
        return {
            "base_url": base_url,
            "api_key_masked": mask_secret(api_key),
            "items": ["gpt-4.1", "gpt-4.1-mini", "claude-3-5-sonnet"],
        }
    return fetch_model_ids(base_url, api_key)


def model_verification_run(body: bytes) -> dict:
    data = parse_json_body(body)
    if data.get("source") != "temporary":
        raise ValueError("Open-source demo only supports temporary verification")
    if urlparse(str(data.get("base_url") or "")).hostname == "gateway.example.test":
        base_url = validate_public_base_url(require_text(data, "base_url"))
        api_key = require_text(data, "api_key")
        claimed_model = require_text(data, "claimed_model")
        target = VerificationTarget(
            source="temporary",
            base_url=base_url,
            model=claimed_model,
            api_key=api_key,
            api_key_masked=mask_secret(api_key),
            site_name="Local demo",
        )
        options = VerificationOptions(
            claimed_model=claimed_model,
            provider_mode=str(data.get("provider_mode") or "openai"),
            timeout_seconds=10,
        )
        report = run_verification_with_caller(
            target,
            options,
            protocol_runner=demo_protocol_report,
            model_caller=lambda _target, prompt, _options, _mode: demo_answer(prompt),
        )
        return enrich_report(host_report_fields(report, target))
    return live_report(body)


def dispatch_demo_request(method: str, path: str, body: bytes) -> DemoResponse:
    return dispatch_demo_request_with_headers(method, path, body, headers={})


def dispatch_demo_request_with_headers(method: str, path: str, body: bytes, headers: dict[str, str] | None = None) -> DemoResponse:
    normalized_path = strip_verify_prefix(path)
    parsed_path = urlparse(normalized_path).path
    normalized_method = method.upper()
    if normalized_method == "GET" and parsed_path == "/api/health":
        return json_response({"ok": True})
    if normalized_method == "GET" and parsed_path == "/api/me":
        if host_api_enabled():
            return proxy_host_api(normalized_method, normalized_path, body, headers)
        return json_response(anonymous_principal())
    if normalized_method == "GET" and parsed_path.startswith("/api/auth/"):
        if host_api_enabled():
            return redirect_response(host_api_url(normalized_path))
        return json_response({"error": "Host API is not configured"}, status=400)
    if normalized_method == "POST" and parsed_path in {"/api/auth/email/request-code", "/api/auth/email/verify-code", "/api/auth/logout"}:
        if host_api_enabled():
            return proxy_host_api(normalized_method, normalized_path, body, headers)
        return json_response({"error": "Host API is not configured"}, status=400)
    if normalized_method == "GET" and parsed_path == "/api/sites":
        if host_api_enabled():
            return proxy_host_api(normalized_method, normalized_path, body, headers)
        return json_response({"items": []})
    if normalized_method == "GET" and parsed_path == "/api/models":
        if host_api_enabled():
            return proxy_host_api(normalized_method, normalized_path, body, headers)
        return json_response({"items": []})
    if normalized_method == "GET" and parsed_path == "/api/model-verification/settings":
        return json_response(model_verification_settings(normalized_path))
    if normalized_method == "POST" and parsed_path == "/api/demo-report":
        return json_response(demo_report())
    if normalized_method == "POST" and parsed_path == "/api/verify":
        try:
            return json_response(live_report(body))
        except Exception as exc:
            return json_response({"error": str(exc)}, status=400)
    if normalized_method == "POST" and parsed_path == "/api/model-verification/temporary-models":
        try:
            return json_response(temporary_models(body))
        except Exception as exc:
            return json_response({"error": str(exc)}, status=400)
    if normalized_method == "POST" and parsed_path == "/api/model-verification/runs":
        try:
            if host_api_enabled() and parse_json_body(body).get("source") != "temporary":
                return start_host_model_verification_job(normalized_method, normalized_path, body, headers)
            return json_response(model_verification_run(body))
        except Exception as exc:
            return json_response({"error": str(exc)}, status=400)
    if normalized_method == "GET" and parsed_path.startswith("/api/model-verification/runs/"):
        job_id = parsed_path.rsplit("/", 1)[-1]
        return model_verification_job_status(job_id)
    if normalized_method == "GET":
        return static_response(urlparse(path).path)
    return json_response({"error": "Not found"}, status=404)


class DemoRequestHandler(BaseHTTPRequestHandler):
    server_version = "ModelVerifierDemo/0.1"

    def do_GET(self) -> None:
        self.respond(dispatch_demo_request_with_headers("GET", self.path, b"", headers=dict(self.headers.items())))

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        self.respond(dispatch_demo_request_with_headers("POST", self.path, body, headers=dict(self.headers.items())))

    def respond(self, response: DemoResponse) -> None:
        self.send_response(response.status)
        for name, value in response.headers.items():
            self.send_header(name, value)
        for name, value in response.multi_headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(response.body)))
        self.end_headers()
        self.wfile.write(response.body)

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")


def run_demo_server(host: str = "127.0.0.1", port: int = 7860) -> None:
    server = ThreadingHTTPServer((host, port), DemoRequestHandler)
    url = f"http://{host}:{server.server_port}"
    print(f"Model Verifier demo running at {url}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Model Verifier demo.")
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local Model Verifier demo web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()
    run_demo_server(args.host, args.port)


if __name__ == "__main__":
    main()

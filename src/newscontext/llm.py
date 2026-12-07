"""여섯 공급자의 명시적 설정 검사와 채팅 모델 생성을 담당한다. 환경파일 로드·자동 전환은 없다."""
from dataclasses import dataclass, field
from collections.abc import Mapping
from urllib.parse import urlparse


PROVIDERS = {
    "openai": ("OPENAI_MODEL", "OPENAI_API_KEY"),
    "anthropic": ("ANTHROPIC_MODEL", "ANTHROPIC_API_KEY"),
    "deepseek": ("DEEPSEEK_MODEL", "DEEPSEEK_API_KEY"),
    "gemini": ("GEMINI_MODEL", "GEMINI_API_KEY"),
    "ollama_local": ("OLLAMA_LOCAL_MODEL", None),
    "ollama_cloud": ("OLLAMA_CLOUD_MODEL", "OLLAMA_API_KEY"),
}


@dataclass(frozen=True)
class LLMSettings:
    """선택한 모델의 연결 설정.

    입력: provider 공급자, model 모델 ID, api_key 비밀키, base_url 선택 주소, timeout 요청 제한 초.
    출력: 변경 불가 설정 객체. 비밀키는 repr에서 제외한다."""
    provider: str
    model: str
    api_key: str = field(repr=False)
    base_url: str | None
    timeout: float


def settings_from(values: Mapping[str, str | None]) -> LLMSettings:
    """전달된 설정값으로 공급자별 필수 항목과 주소를 검사한다.

    입력: values 환경변수 이름→문자열/None 매핑. 출력: LLMSettings.
    필수값·주소·시간 제한 위반은 ValueError다. 환경파일을 직접 읽거나 공급자를 자동 전환하지 않는다."""
    provider = values.get("LLM_PROVIDER", "openai")
    if provider not in PROVIDERS:
        raise ValueError("unsupported LLM_PROVIDER")
    model_key, secret_key = PROVIDERS[provider]
    model = (values.get(model_key) or "").strip()
    secret = (values.get(secret_key) or "").strip() if secret_key else ""
    if not model:
        raise ValueError(f"{model_key} is required")
    if secret_key and not secret:
        raise ValueError(f"{secret_key} is required")
    base = None
    if provider == "deepseek":
        base = values.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com"
    elif provider == "ollama_cloud":
        base = values.get("OLLAMA_CLOUD_BASE_URL") or "https://ollama.com"
    elif provider == "ollama_local":
        base = values.get("OLLAMA_LOCAL_BASE_URL") or "http://127.0.0.1:11434"
        if urlparse(base).hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("ollama_local requires a loopback host")
        if "cloud" in model.lower():
            raise ValueError("cloud model is not allowed in ollama_local")
    if base:
        parsed = urlparse(base)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("base URL must not contain credentials, query or fragment")
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("invalid base URL")
        if provider != "ollama_local" and parsed.scheme != "https":
            raise ValueError("remote provider requires HTTPS")
    timeout = float(values.get("LLM_TIMEOUT_SECONDS") or 60)
    if not 0 < timeout <= 120:
        raise ValueError("LLM_TIMEOUT_SECONDS must be between 0 and 120")
    # 재시도 횟수·예산은 실행 도구에서 관리하므로 SDK 재시도는 끈다.
    return LLMSettings(provider, model, secret, base, timeout)


def make_chat_model(settings: LLMSettings, max_output_tokens: int = 4096):
    """선택한 공급자의 LangChain 채팅 클라이언트를 만든다.

    입력: settings 검증된 설정, max_output_tokens 호출당 출력 상한. 출력: 채팅 모델 객체.
    SDK 재시도는 끄며 이 함수는 메시지를 전송하지 않는다. 설정 필드의 지원 여부는 실제 호출에서 확인한다."""
    common = {"model": settings.model, "temperature": 0, "max_retries": 0}
    if settings.provider in ("openai", "deepseek"):
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(**common, api_key=settings.api_key, base_url=settings.base_url,
                          timeout=settings.timeout, max_tokens=max_output_tokens)
    if settings.provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(**common, api_key=settings.api_key, timeout=settings.timeout,
                             max_tokens=max_output_tokens)
    if settings.provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(**common, api_key=settings.api_key, vertexai=False,
                                      timeout=settings.timeout, max_output_tokens=max_output_tokens)
    from langchain_ollama import ChatOllama
    client = {"timeout": settings.timeout}
    if settings.provider == "ollama_cloud":
        client["headers"] = {"Authorization": f"Bearer {settings.api_key}"}
    # 공급자의 구조화 출력 지원과 별개로 응답 JSON을 Pydantic에서 검사한다.
    return ChatOllama(model=settings.model, base_url=settings.base_url, temperature=0,
                      num_predict=max_output_tokens, client_kwargs=client, async_client_kwargs=client)

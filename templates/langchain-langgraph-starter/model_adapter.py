"""실제 모델 연결 예제. .env의 provider·모델을 읽어 LangChain 채팅 모델을 만든다.

비개발자는 README의 "실제 모델 연결" 절차만 따르면 된다.
"""
import os
from dataclasses import dataclass


@dataclass
class ModelSettings:
    """provider와 모델 이름."""

    provider: str
    model: str

    @classmethod
    def from_env(cls) -> "ModelSettings":
        """환경변수에서 설정을 읽는다. 키 값은 여기서 출력하지 않는다."""
        return cls(provider=os.getenv("LLM_PROVIDER", "openai"),
                   model=os.getenv("MODEL_NAME", ""))


def make_model(settings: ModelSettings):
    """provider에 맞는 LangChain 채팅 모델을 만든다. 자동 fallback은 하지 않는다."""
    if settings.provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=settings.model, temperature=0, max_retries=0)
    if settings.provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=settings.model, temperature=0)
    if settings.provider in {"ollama_cloud", "ollama_local"}:
        from langchain_ollama import ChatOllama
        return ChatOllama(model=settings.model, temperature=0, format="json")
    raise ValueError("지원하지 않는 provider")


if __name__ == "__main__":
    print("설정:", ModelSettings.from_env())

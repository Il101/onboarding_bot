from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    app_name: str = "V-Brain"
    debug: bool = False

    # LLM Provider (openai | groq | ollama)
    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""
    llm_base_url: str = ""  # For Ollama: http://localhost:11434/v1

    # Knowledge API self-call (LangGraph → FastAPI)
    knowledge_api_base_url: str = "http://localhost:8000"
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333

    redis_url: str = "redis://localhost:6379/0"

    database_url: str = "postgresql+psycopg2://vbrain:vbrain@localhost:5432/vbrain"

    groq_api_key: str = ""

    dense_model_name: str = "nvidia/llama-nemotron-embed-1b-v2"
    embedding_api_key: str = ""
    embedding_base_url: str = "https://integrate.api.nvidia.com/v1"
    embedding_truncate: str = "END"
    sparse_model_name: str | None = None

    pii_confidence_threshold: float = 0.5
    pii_spacy_model: str = "ru_core_news_md"
    knowledge_confidence_threshold: float = 0.7
    rag_relevance_threshold: float = 0.35
    rag_similarity_top_k: int = 8
    rag_sparse_top_k: int = 12
    rag_hybrid_top_k: int = 6
    rag_rerank_top_k: int = 5

    upload_dir: str = "./data/uploads"
    max_file_size_mb: int = 100

    admin_password: str = ""
    admin_session_timeout: int = 3600

    telegram_grouping_window_minutes: int = 30
    telegram_max_messages: int = 100000
    bot_retrieve_max_attempts: int = 2
    bot_retrieve_retry_backoff_seconds: float = 0.05
    telegram_bot_token: str = ""
    telegram_user_roles: dict[int, str] = {}
    telegram_allowed_roles: set[str] = {"employee", "mentor", "admin"}
    telegram_feedback_enabled: bool = True

    bot_context_max_messages: int = 20
    bot_context_max_tokens: int = 1200
    bot_clarify_max_turns: int = 1


settings = Settings()

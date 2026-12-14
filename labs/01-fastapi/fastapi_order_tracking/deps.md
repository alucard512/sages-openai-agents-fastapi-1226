# Diagram zależności (`deps.py`)

Strzałka ciągła = `Depends(...)` / tworzenie instancji, przerywana = zewnętrzny zasób.
Providery z `@lru_cache` są singletonami na proces; `get_agent_runner` jest tworzony per żądanie.
W testach każdy provider można podmienić przez `app.dependency_overrides[provider] = ...`.

```mermaid
flowchart LR
    subgraph routes["app.py - trasy"]
        R_users["GET /api/users"]
        R_login["POST login / logout"]
        R_me["GET /api/me"]
        R_orders["GET /api/orders, /orders/{id}, /tracking/{id}"]
        R_chat["POST /api/chat"]
    end

    subgraph deps["deps.py - providery (Depends)"]
        CU["get_current_user<br/>(CurrentUser)"]
        AR["get_agent_runner<br/>(AgentDep)"]
        GM["get_model"]
        GOM["get_openai_model"]
        GLM["get_ollama_model<br/>@lru_cache"]
        UR["get_user_repo<br/>@lru_cache"]
        OS["get_order_service<br/>@lru_cache"]
        AS["get_auth_sessions<br/>@lru_cache"]
        HS["get_histories<br/>@lru_cache"]
    end

    subgraph impl["Implementacje"]
        UserRepository["UserRepository<br/>services.py"]
        OrderService["OrderService<br/>services.py"]
        AuthSessionStore["AuthSessionStore<br/>session.py"]
        HistoryStore["HistoryStore<br/>session.py"]
        AgentRunner["AgentRunner : ChatAgent<br/>agent.py"]
    end

    subgraph ext["Zewnętrzne"]
        OpenAI[("OpenAI API<br/>OPENAI_MODEL")]
        Ollama[("Ollama /v1<br/>OLLAMA_MODEL")]
        Cookie>"cookie auth_session"]
    end

    R_users --> UR
    R_login --> UR
    R_login --> AS
    R_me --> CU
    R_orders --> CU
    R_orders --> OS
    R_chat --> CU
    R_chat --> HS
    R_chat --> AR

    CU --> AS
    CU --> UR
    CU -.-> Cookie
    AR --> OS
    AR --> GM
    GM -->|"MODEL_PROVIDER=openai"| GOM
    GM -->|"MODEL_PROVIDER=ollama"| GLM

    UR --> UserRepository
    OS --> OrderService
    AS --> AuthSessionStore
    HS --> HistoryStore
    AR --> AgentRunner
    AgentRunner --> OrderService
    GOM -.-> OpenAI
    GLM -.-> Ollama
```

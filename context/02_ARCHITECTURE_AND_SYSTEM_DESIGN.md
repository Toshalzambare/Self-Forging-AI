# 02. Architecture & System Design

## 1. High-Level System Architecture

The Self-Forging AI platform consists of six decoupled architectural tiers:
1. **Presentation Tier (React 19 + Vite)**: Glassmorphic, zero-lag SPA featuring token-by-token SSE streaming, a live Thinking Process accordion, an interactive multi-tab Activity Drawer (Timeline, Forged Code, Sandbox Console), and clickable inline citations.
2. **API & Orchestration Gateway (FastAPI)**: Async REST endpoints, dual-token JWT authentication with replay defense, Server-Sent Events (SSE) streaming, WebSocket lifecycle broadcasting, and the official Model Context Protocol (MCP) gateway.
3. **Agent State Machine (LangGraph)**: Cyclic multi-agent graph directing tool detection, autonomous web research, code generation, adversarial testing, AST validation, and self-repair.
4. **Isolated Execution Sandbox (Docker Engine & Subprocess Sandbox)**: Ephemeral Linux containers and isolated sub-process runners enforcing CPU/memory quotas, execution timeouts, and AST profiler safety boundaries.
5. **Persistence & Cache Tier (PostgreSQL 16 + In-Memory Registry)**: Multi-tenant relational storage with on-demand Python bytecode hot-swapping via `DynamicMcpRegistry`.
6. **Object Storage Tier (MinIO S3)**: Distributed S3-compatible storage for user attachments and zipped tool archives.

```
                           ┌──────────────────────────────────────────────┐
                           │      Client Frontend (React 19 + Vite)       │
                           │  - Word-by-Word SSE Chat & Markdown Cursor   │
                           │  - Live Thinking Process Accordion & Timer   │
                           │  - Multi-Tab Activity Drawer (Code & Sandbox)│
                           │  - Clickable In-Chat Citations & Modal       │
                           └──────────────────┬───────────────────────────┘
                                              │ HTTP / SSE / WS
                                              ▼
                           ┌──────────────────────────────────────────────┐
                           │      FastAPI Backend Gateway (Port 8000)     │
                           │  - Dual-Token JWT & Google OAuth2 Auth       │
                           │  - SSE Token Stream (/api/conversations/.../stream)
                           │  - WebSocket Telemetry (/ws/logs/{user_id})  │
                           │  - External MCP Gateway (/api/mcp/sse, /messages)
                           └──────────────────┬───────────────────────────┘
                                              │
                      ┌───────────────────────┴────────────────────────┐
                      ▼                                                ▼
         ┌─────────────────────────┐                     ┌─────────────────────────┐
         │ LangGraph Agent Machine │                     │ Multi-Tenant Storage    │
         │ - Core Node (Router)    │                     │ - PostgreSQL 16 (Port 5432)
         │ - Forge Node (Codegen)  │                     │   (Tools, Users, Logs)  │
         │ - Tester Node (Pytest)  │                     │ - MinIO S3 (Port 9000)  │
         │ - Verify Node (Gate)    │                     │   (Documents, Archives) │
         │ - Repair Node (Fixer)   │                     └─────────────────────────┘
         │ - Register Node (MCP)   │
         │ - Runtime Exec (Runner) │
         └────────────┬────────────┘
                      │
         ┌────────────┴────────────┐
         ▼                         ▼
┌─────────────────────────┐  ┌─────────────────────────────────────────┐
│ Isolated Python Sandbox │  │ External Connectivity Mesh              │
│ - sfa-sandbox Docker    │  │ - OmniRoute Proxy Gateway (Port 20128)  │
│ - Isolated Subprocess   │  │ - Anthropic / OpenAI / DeepSeek LLMs   │
│ - Strict AST Profiler   │  │ - DuckDuckGo Web Research Engine        │
│ - 512MB RAM, 60s timeout│  │ - Claude Desktop / Cursor MCP Clients   │
└─────────────────────────┘  └─────────────────────────────────────────┘
```

---

## 2. End-to-End Execution Lifecycles

### 2.1 Real-Time Streaming & Thinking Lifecycle (Phase 8 & 9)

```mermaid
sequenceDiagram
    autonumber
    actor User as User (Browser)
    participant Client as SSE Client (fetchSSE)
    participant Stream as Stream Service
    participant Graph as LangGraph Agent
    participant LLM as Active LLM (astream)
    participant DB as PostgreSQL 16

    User->>Client: Send Message ("Calculate 35th Fibonacci")
    Client->>Stream: POST /api/conversations/{id}/stream
    Stream-->>Client: event: lifecycle (AGENT_THINKING)
    Stream->>Graph: Execute Graph Pipeline
    Graph-->>Stream: emit_thinking("Analyzing math requirements...")
    Stream-->>Client: event: thinking (data: {"thought": "..."})
    Note over Client: Renders ThinkingBlock Accordion (with live elapsed timer)
    
    Graph->>Graph: Forge, Test & Verify Tool
    Graph-->>Stream: emit_activity("code_preview", code, schema)
    Stream-->>Client: event: activity (data: {"type": "code_preview", ...})
    Note over Client: Populates Activity Drawer ("Forged Code" & "Sandbox Console")

    Graph->>LLM: astream(final_grounding_prompt)
    loop Token Generation
        LLM-->>Stream: token chunk ("The", " 35th", " Fibonacci", ...)
        Stream-->>Client: event: token (data: {"text": "..."})
        Note over Client: Markdown word-by-word streaming with typing cursor
    end

    Stream->>DB: Persist assistant message + forge_data + thinking_log
    Stream-->>Client: event: done (data: {message_id, forge_data})
```

---

### 2.2 Cold Tool Synthesis Flow (New Capability Needed)

```mermaid
sequenceDiagram
    autonumber
    actor User as User (Client UI)
    participant Core as Core Node
    participant Search as Hybrid Tool Searcher
    participant Forge as Forge Node
    participant Research as Web Research Engine
    participant Tester as Adversarial Tester
    participant Verify as Verify Node (Sandbox)
    participant Register as Register Node
    participant MCP as Dynamic MCP Registry
    participant Exec as Runtime Executor

    User->>Core: "Calculate compound interest for $10,000 at 7% over 10 years"
    Core->>Search: Query user tool registry
    Search-->>Core: No match found (Score < 0.65)
    Core->>Forge: Tool needed: missing_capability="compound_interest_calculator"
    opt External Research Required
        Forge->>Research: Search documentation & code examples
        Research-->>Forge: Injected API context
    end
    Forge->>Forge: Synthesize execute() code and JSON Schema
    Forge->>Tester: Send code
    Tester->>Tester: Generate 3-5 adversarial pytest test cases
    Tester->>Verify: Send code + tests
    Verify->>Verify: Gate 1: AST Security Profiler scan
    Verify->>Verify: Gate 2: Sandbox container pytest execution
    Verify-->>Register: Tests passed (exit code 0)
    Register->>MCP: Hot-swap into memory & persist to PostgreSQL
    Register->>Exec: Execute with user arguments
    Exec-->>User: Conversational response + clickable citation [[tool:compound_interest]]
```

---

### 2.3 Fast-Path Tool Reuse Flow (Dual-Gate Qualification)

```mermaid
sequenceDiagram
    autonumber
    actor User as User (Client UI)
    participant Core as Core Node
    participant Search as Hybrid Tool Searcher
    participant Gate as Dual-Gate Admission Engine
    participant Exec as Runtime Executor

    User->>Core: "Calculate compound interest for $25,000 at 5% over 5 years"
    Core->>Search: Execute 3-Signal Hybrid Search
    Search-->>Core: Match: CompoundInterestTool (Score = 0.94)
    Core->>Gate: Evaluate tool reuse against task context
    Gate->>Gate: Gate 1: AST Security & Argument Schema Fit
    Gate->>Gate: Gate 2: Lightweight Sandbox Regression Check
    Gate-->>Core: Tool qualified (Score = 1.0)
    Core->>Exec: Invoke compiled callable from DynamicMcpRegistry
    Exec-->>User: Sub-second conversational answer (<50ms execution)
```

---

### 2.4 External Model Context Protocol (MCP) Gateway Flow

```mermaid
sequenceDiagram
    autonumber
    actor Client as External Client (Claude Desktop / Cursor)
    participant Gateway as MCP Gateway Router (/api/mcp)
    participant Session as McpSessionManager
    participant Registry as DynamicMcpRegistry
    participant Sandbox as Isolated Subprocess Runner

    Client->>Gateway: GET /api/mcp/sse?token=<jwt_access_token>
    Gateway->>Gateway: Authenticate user_id via JWT
    Gateway->>Session: Register active session queue
    Gateway-->>Client: event: endpoint (data: /api/mcp/messages?session_id=...)
    
    Client->>Gateway: POST /api/mcp/messages (method: "initialize")
    Gateway-->>Client: event: message (capabilities: {tools: {}}, serverInfo: {...})
    
    Client->>Gateway: POST /api/mcp/messages (method: "tools/list")
    Gateway->>Registry: List active user tools for user_id
    Gateway-->>Client: event: message (tools: [{name, description, inputSchema}, ...])
    
    Client->>Gateway: POST /api/mcp/messages (method: "tools/call", name, arguments)
    Gateway->>Sandbox: Execute tool in isolated environment with AST check
    Sandbox-->>Gateway: Execution result
    Gateway-->>Client: event: message (content: [{type: "text", text: result}])
```

---

## 3. Data Isolation & Security Invariants

1. **User Namespacing**: Every database record (`tools`, `conversations`, `messages`, `activity_logs`, `conversation_attachments`) is strictly partitioned by `user_id`.
2. **Dual-Token Authentication**: 15-minute access tokens + 7-day cryptographically rotating refresh tokens with automatic replay detection.
3. **AST Static Security Profiler**: AST static analysis blocks unauthorized module imports (`os`, `sys`, `socket`, `subprocess`) and dunder exploitation before any code reaches the execution environment.
4. **Dual Streaming Architecture**:
   - **Per-Conversation SSE**: Lightweight HTTP streaming for tokens, reasoning thoughts, and code previews.
   - **User-Scoped WebSockets**: Global broadcast channel for system-wide background audit logs and multi-session telemetry.
5. **Modularity Invariant**: Every frontend component and backend service file strictly obeys the `< 250 lines of code` design boundary.

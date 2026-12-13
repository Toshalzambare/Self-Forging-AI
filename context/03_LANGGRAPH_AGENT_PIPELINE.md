# 03. LangGraph Agent Pipeline Deep Dive

## 1. Overview of the State Machine

The core intelligence and self-forging capabilities of the system are implemented as a cyclic state machine using **LangGraph** (`backend/agents/graph.py`). Unlike linear chains, a cyclic graph allows the agent to iteratively loop between code generation, testing, error research, and code repair until the software artifact passes adversarial verification.

---

## 2. Agent State Schema (`AgentState`)

All nodes in the graph communicate by reading and mutating a shared state dictionary defined in `backend/agents/state.py`:

```python
class AgentState(TypedDict):
    # Conversational & Session Context
    messages: list[Any]                 # Raw conversational message objects (Human/AIMessage)
    task: str                           # Normalized task prompt
    user_id: Optional[str]              # Tenant user ID for multi-tenant isolation
    session_id: Optional[str]           # Active conversation or trace ID
    model: Optional[str]                # Dynamic model identifier (e.g. haiku, sonnet, gpt-4o)
    document_context: Optional[str]     # In-memory text extracted from attached files
    attachments: Optional[list]         # Metadata list of user-attached documents

    # Forging & Code Generation State
    missing_capability: str             # Non-empty string if tool forging is needed
    generated_code: str                 # Synthesized Python script containing execute()
    generated_schema: dict              # JSON Schema describing execute() parameter types
    documentation_context: Optional[str]# Real-time web research retrieved for the task

    # Testing & Verification State
    adversarial_tests: str              # Synthesized Pytest suite containing 3-5 edge case tests
    tests_passed: bool                  # True if pytest exited with exit code 0
    sandbox_results: str                # Stdout, stderr, and failure trace from Docker sandbox
    sandbox_error: bool                 # True if Docker daemon or host infrastructure failed
    test_security_rejected: bool        # True if generated test violated AST profiler rules
    test_suite_missing: bool            # True if test generation failed to produce def test_*

    # Self-Repair State
    repair_attempts: int                # Counter tracking code repair iterations (max 3)
    test_repair_attempts: int           # Counter tracking test generation retries (max 2)

    # Observability & Provenance State
    thinking_log: Optional[list]        # Streamed internal reasoning steps
    sandbox_logs: Optional[list]        # Live pytest stdout/stderr execution chunks
    citation_markers: Optional[list]    # Embedded tool and document citations

    # Registration & Runtime Execution State
    is_registered: bool                 # Set to True once tool is persisted in PostgreSQL
    registered_tool_id: Optional[str]   # UUID of newly registered tool
    tool_arguments: Optional[dict]      # Extracted kwargs for runtime tool execution
```

---

## 3. Node-by-Node Detailed Breakdown

### 3.1 Core Node (`core_node`) — Intent Routing & Decision Engine
* **Source File**: `backend/agents/nodes/core.py`
* **Purpose**: Serves as the primary entry point for every user request. Evaluates whether the request is a simple conversational query, can be answered by an existing tool in the registry, or requires forging a new tool.
* **Key Mechanisms**:
  1. **Prompt Isolation**: Isolates the newest user prompt from dirty conversation history using `_extract_user_prompt()`. This guarantees that previous assistant prose does not contaminate the LLM's strict JSON output contract.
  2. **Mandatory Computational Rule**: Enforces:
     > *"If the user asks for ANY mathematical calculation, formula, sequence (e.g. Fibonacci, prime numbers, factorials, powers, statistics), algorithm, sorting, data transformation, or unit conversion, you MUST set `is_tool_needed: true`. NEVER calculate math or sequences in your head."*
  3. **Resilient Keyword Fallback**: If an LLM ever outputs conversational text rather than valid JSON, `core_node` checks for computational keywords (`fibonacci`, `calculate`, `algorithm`, `prime`, `factorial`, `convert`, `sort`, `tool`). If detected, it automatically forces `is_tool_needed: true` with an inferred capability description, preventing any `Error parsing reasoning` crash.
  4. **Hybrid Tool Search Dispatch**: Checks PostgreSQL via `HybridToolSearcher.search()`. If a matching tool is found (Score $\ge 0.65$), it invokes the **Dual-Gate Admission Engine**.
  5. **Post-Registration Execution**: If `state.get("is_registered")` is True, delegates to `runtime_exec.py` to run the tool and ground the final response.

---

### 3.2 Forge Node (`forge_node`) — Code Synthesis Engine
* **Source File**: `backend/agents/nodes/forge.py`
* **Purpose**: Generates high-performance, self-contained Python code implementing the missing capability.
* **Key Mechanisms**:
  1. **Strict Interface Contract**: The code must define a single top-level `execute(...)` function with full Python type annotations.
  2. **JSON Schema Extraction**: Simultaneously outputs a complete JSON Schema defining argument names, types, descriptions, and defaults.
  3. **Web Documentation Grounding**: If parametric knowledge is insufficient, injects real-time documentation snippets retrieved by `backend/agents/research/search_client.py`.
  4. **Document Attachment Grounding**: Injects extracted text from attached user files (`document_context`) to ground calculations in the user's specific data schema.

---

### 3.3 Tester Node (`tester_node`) — Adversarial Test Generator
* **Source File**: `backend/agents/nodes/tester.py`
* **Purpose**: Writes an adversarial, comprehensive Pytest test suite (3–5 tests) designed to break the newly generated code.
* **Key Mechanisms**:
  1. **Edge Case Injection**: Generates tests for nominal values, boundary conditions ($0$, negative numbers, empty strings, max integer values), and invalid types.
  2. **Self-Repair Loop for Tests**: If the LLM generates a test file without valid `def test_*` functions or with syntax errors, `tester_node` automatically retries up to 2 times before rejecting the synthesis.

---

### 3.4 Verify Node (`verify_node`) — Dual-Gate Sandbox Execution
* **Source File**: `backend/agents/nodes/verify.py`
* **Purpose**: Executes the code and test suite in an isolated environment.
* **Key Mechanisms**:
  1. **Gate 1 (AST Static Security Profiler)**: Parses the Python Abstract Syntax Tree (`backend/sandbox/profiler.py`). Blocks banned modules (`os`, `sys`, `socket`, `subprocess`) and dunder exploitation (`__subclasses__`).
  2. **Gate 2 (Sandbox Pytest Runner)**: Spawns the pre-cached Docker container (`sfa-sandbox:latest`) or isolated subprocess runner. Runs pytest with network disabled (`network_mode="none"`), 512MB RAM, and 60-second execution timeout. Captures stdout/stderr traces.

---

### 3.5 Repair Node (`repair_node`) — Autonomous Self-Healing
* **Source File**: `backend/agents/nodes/repair.py`
* **Purpose**: If sandbox testing fails (exit code $\neq 0$), diagnoses the failure trace and rewrites the code to fix the defect.
* **Key Mechanisms**:
  1. **Trace Analysis**: Extracts the exact traceback, assertion failure, or type mismatch from `sandbox_results`.
  2. **Targeted Web Research**: If the error indicates an unfamiliar library API or syntax error, queries the web research engine for official documentation.
  3. **Bounded Retries**: Allows up to 3 repair iterations. If all 3 fail, exits cleanly with an observable failure log, never hanging the user request.

---

### 3.6 Register Node (`register_node`) — MCP Hot-Swapping & Persistence
* **Source File**: `backend/agents/nodes/register.py`
* **Purpose**: Once code passes all adversarial tests, persists the tool in PostgreSQL and hot-swaps it into active memory.
* **Key Mechanisms**:
  1. **Database Persistence**: Stores tool name, description, execute code, JSON schema, test suite, and author `user_id`.
  2. **In-Memory Hot-Swapping**: Registers the compiled callable into `DynamicMcpRegistry`. The agent can invoke the tool in the immediate next turn without restarting the backend.

---

### 3.7 Runtime Execution & Conversational Polish (`runtime_exec.py`)
* **Source File**: `backend/agents/nodes/runtime_exec.py`
* **Purpose**: Executes the registered tool with user-supplied arguments and synthesizes a polished, warm conversational response.
* **Key Mechanisms**:
  1. **Sandboxed Invocation**: Invokes the compiled tool inside `isolated_runner.py` with AST checks and parameter validation.
  2. **Conversational Synthesis Policy**: Formats the final answer in warm, accessible prose. Strictly eliminates raw Python code dumps, mathematical derivations, or JSON schemas from the main chat bubble.
  3. **Interactive Citation Badges**: Automatically embeds structured citation markers:
     - `[[tool:<tool_name>]]` for dynamically invoked tools.
     - `[[doc:<filename>]]` for referenced user documents.
  4. **Token-by-Token Streaming Callback**: Feeds tokens incrementally to `stream_service.py` using `active_llm.astream()` for word-by-word streaming in the browser.

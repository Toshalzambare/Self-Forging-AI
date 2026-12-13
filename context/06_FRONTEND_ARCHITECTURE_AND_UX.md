# 06. Frontend Architecture & User Experience (UX)

## 1. Frontend Technology Stack & Aesthetic Philosophy

The client interface is built as a high-performance, responsive Single Page Application (SPA):
* **Framework**: React 19 (Hooks, Concurrent Mode)
* **Build Tool**: Vite 6 (sub-second HMR, optimized asset chunking)
* **Styling**: Tailwind CSS with custom glassmorphic design tokens
* **Typography & Icons**: Inter Font & Google Material Symbols Outlined
* **Streaming Protocol**: Server-Sent Events (SSE) word-by-word streaming with auto-reconnection and token refresh
* **Zero-Lag Architecture**: React.memo component isolation preventing unneeded re-renders during high-frequency token generation
* **Strict Code Quality Rule**: Every frontend file is strictly modularized to remain **under 250 lines of code**.

---

## 2. Component Hierarchy & File Structure

```
frontend/src/
├── App.jsx                     # Master application shell, router, and modal providers
├── config.js                   # Environment configuration (VITE_API_BASE_URL, DEFAULT_MODEL)
├── utils/
│   ├── api.js                  # Centralized fetch wrapper, token refresh interceptor, auth helpers
│   ├── sseClient.js            # Modular SSE stream client with auth header & silent token refresh
│   └── useActivityWebSocket.js # Resilient WebSocket hook for real-time background logs
├── components/
│   ├── Header.jsx              # Navigation header, model indicator, activity toggle, user profile
│   ├── Toast.jsx               # Non-blocking floating status notification
│   ├── CodeModal.jsx           # Monospace code viewer for inspecting synthesized tool scripts
│   ├── ModelModal.jsx          # Custom model text input & quick preset selector
│   ├── ActivityDrawer.jsx      # Multi-tab developer workbench container (<250 lines)
│   ├── LogTraceModal.jsx       # Deep execution trace inspector for audit logs
│   ├── activity/
│   │   ├── ActivityCodeTab.jsx    # Tab for synthesized Python code, schemas, and pytest suites
│   │   └── ActivitySandboxTab.jsx # Dark terminal console rendering live pytest stdout/stderr
│   ├── tools/
│   │   ├── ToolCard.jsx           # Per-tool card with metrics and status toggle
│   │   ├── ToolDetailModal.jsx    # Inspection modal for tool code and schemas
│   │   ├── ImportToolModal.jsx    # Portable .sfatool import modal with security verification
│   │   ├── ToolMetricsBadge.jsx   # Visual badge for Dual-Gate score and reuse count
│   │   └── McpGatewayModal.jsx    # External MCP Gateway connection instructions & client configs
│   ├── settings/
│   │   ├── ProviderConfigCard.jsx # LLM provider cards (OpenAI, Anthropic, Ollama, Groq)
│   │   ├── SandboxConfigCard.jsx  # Docker sandbox limits (memory, timeout, image)
│   │   └── ProfileConfigCard.jsx  # User profile and password management
│   └── conversation/
│       ├── ConversationSidebar.jsx       # Collapsible ChatGPT-style conversation drawer
│       ├── ConversationItem.jsx          # Memoized conversation list item with actions
│       ├── ChatArea.jsx                  # Scrollable message feed and empty-state starters
│       ├── ChatMessage.jsx               # Memoized markdown message bubble with streaming cursor
│       ├── ThinkingBlock.jsx             # Collapsible thinking accordion with live elapsed timer
│       ├── CitationBadge.jsx             # Clickable pill badge for cited tools and documents
│       ├── CitationModal.jsx             # Source inspector modal previewing tool code/doc snippets
│       ├── citationParser.jsx            # Parser converting [[tool:...]] markers to components
│       ├── ChatInput.jsx                 # Textarea, file attachment trigger, and send button
│       ├── ForgeStateBanner.jsx          # Animated status bar (detecting -> forging -> testing)
│       ├── EmptyChatStarters.jsx         # Quick starter suggestions for new users
│       ├── useConversationManager.js     # Master conversation state orchestrator
│       ├── useStreamSender.js            # Decoupled streaming executor managing SSE events
│       ├── conversationCrud.js           # REST operations for conversation management
│       └── useConversationAttachments.js # Drag-and-drop S3 file upload hook
└── pages/
    ├── LoginPage.jsx           # Sign-in and sign-up with password validation & Google OAuth
    ├── ConversationPage.jsx    # Primary conversational workspace and tool forge environment
    ├── EcosystemToolsPage.jsx  # Per-user tool catalog, metrics, and .sfatool export/import
    ├── ActivityLogsPage.jsx    # Audit log table with deep execution trace inspection
    └── ApiSettingsPage.jsx     # Modular settings tabs for providers, sandbox, and MCP servers
```

---

## 3. Core UX Innovations (Phases 8 & 9)

### 3.1 Real-Time Token Streaming & Animated Typing Cursor
* **Word-by-Word Rendering**: The chat bubble renders tokens incrementally as they arrive from `/api/conversations/{id}/stream`.
* **Animated Cursor**: An active blinking cursor (`animate-pulse`) indicates live generation and disappears automatically when the `done` event is received.
* **Smart Auto-Scrolling**: The chat feed tracks scroll position. If the user is near the bottom, it auto-scrolls down as new words arrive; if the user scrolls up to review prior messages, it cleanly detaches without frustrating jumpiness.

### 3.2 Collapsible Thinking Process Accordion (`ThinkingBlock.jsx`)
* **Real-Time Reasoning Stream**: When the agent evaluates user intent or formulates code generation, internal thoughts stream into a subtle indigo box at the top of the message bubble.
* **Elapsed Live Timer**: Displays active reasoning duration: `Thinking... (1.4s)` during execution, switching to `Thought for 2.3s` upon completion.
* **Clean Auto-Collapse**: Automatically folds once the final conversational response starts, keeping the chat clean while remaining 1-click expandable.

### 3.3 Multi-Tab Activity Drawer Workbench
Instead of dumping code and test traces into the chat bubble, technical artifacts are routed into dedicated tabs:
1. **Timeline Tab**: Real-time chronological lifecycle events with color-coded status badges.
2. **Forged Code Tab (`ActivityCodeTab.jsx`)**: Tabbed viewer for synthesized Python code, JSON schemas, and adversarial pytest suites with 1-click clipboard copy.
3. **Sandbox Console Tab (`ActivitySandboxTab.jsx`)**: Dark terminal emulator rendering live pytest `stdout`, `stderr`, pass/fail counters, execution duration, and exit codes.

### 3.4 Interactive In-Chat Citations (`CitationBadge.jsx` & `CitationModal.jsx`)
* Synthesized responses contain structured citation markers: `[[tool:<name>]]` and `[[doc:<filename>]]`.
* The parser converts these markers into interactive pill badges.
* Tapping a citation slides open the **CitationModal**, previewing the tool's source code, schema, and author or the referenced document excerpt.

### 3.5 Zero-Lag Frontend Performance Tuning
* **Component Memoization**: `ChatMessage` and `ConversationItem` are wrapped in `React.memo` with targeted equality comparators (`id`, `content`, `isStreaming`, `thinking`).
* **Frame-Rate Guarantee**: Prevents re-rendering historical chat messages during high-frequency token generation, maintaining a solid 60fps even with long chat histories.

# 09. Test Prompts & Live Verification Guide

This guide provides a curated collection of verified test prompts designed to showcase all major capabilities of the **Self-Forging AI Agent** platform:
1. **Cold Tool Synthesis** (automatic capability detection, AST safety scan, Docker sandbox verification, and dynamic DB registration).
2. **Fast-Path Tool Reuse** (instant tool match via 3-Signal Hybrid Search, Dual-Gate admission, and parameter extraction).
3. **Word-by-Word Token Streaming & Live Thinking Process** (real-time markdown streaming with cursor and collapsible thinking accordion).
4. **Multi-Tab Activity Drawer Workbench** (syntax-highlighted code viewer and dark terminal sandbox console).
5. **Interactive Inline Citations** (clickable badges sliding open source preview modals).
6. **Autonomous Self-Repair** (catching buggy code or failing assertions in sandbox, feeding error trace to repair node, and re-verifying).
7. **Document-Grounded Forging** (attaching user files to ground custom tools).
8. **External Model Context Protocol (MCP) Gateway** (connecting Claude Desktop or Cursor).

---

## 🚀 Pre-Flight Checklist: Starting the Stack

1. **Launch the Stack**:
   Run the one-click startup script from the project root:
   ```cmd
   run.bat
   ```
2. **Access the Web Interface**:
   - Open your browser to: [**http://localhost:5173**](http://localhost:5173)
   - Ensure the backend is reachable at [**http://localhost:8000/health**](http://localhost:8000/health)
3. **Select Active Model**:
   - In the top header bar, click the **Model Badge** (default is `auto`).
   - You can leave it on `auto` or select `auto/claude-haiku` for fast, cost-effective tool synthesis.

---

## 🧪 Scenario 1: Cold Tool Synthesis & Word-by-Word Streaming

*Demonstrates real-time token streaming, thinking accordion expansion, and cold tool synthesis.*

### Prompt to Copy & Paste:
```text
Calculate the 35th Fibonacci number using an iterative algorithm.
```

### Expected Behavior & Visuals:
1. **Thinking Process Accordion**: An indigo accordion appears at the top of the message bubble with an animated pulsing ring: `Thinking... (1.2s)`. Expanding it displays the agent's internal monologue evaluating whether a tool is required.
2. **Activity Drawer**: The right-side drawer automatically records the lifecycle: `AGENT_THINKING` &rarr; `FORGE_STARTED` &rarr; `SANDBOX_TESTING` &rarr; `TOOL_VERIFIED`.
3. **Live Token Streaming**: Once code passes verification, words stream into the chat bubble word-by-word with an animated typing cursor:
   > *"The 35th Fibonacci number is **9,227,465**."*
4. **Interactive Citation Badge**: An interactive pill `[Tool: calculate_fibonacci]` appears in the response. Clicking it opens the **CitationModal** showing the full Python code and schema.
5. **Activity Drawer Tabs**:
   - Open the **Activity Drawer** from the top right.
   - Click **Forged Code** to inspect the synthesized Python script and 5 adversarial pytest test cases with 1-click copy.
   - Click **Sandbox Console** to view the dark terminal emulator showing live pytest stdout/stderr and exit code `0`.

---

## 🧪 Scenario 2: Fast-Path Tool Reuse (Dual-Gate Qualification)

*In the exact same conversation thread, immediately send:*

### Prompt to Copy & Paste:
```text
Now calculate the 45th Fibonacci number.
```

### Expected Behavior & Visuals:
1. **Instant Hybrid Search Match**: `core_node` matches `calculate_fibonacci` with high confidence ($S > 0.85$).
2. **Dual-Gate Verification**:
   - Gate 1 validates parameter arguments and AST safety.
   - Gate 2 runs a lightweight regression check.
3. **Sub-Second Execution**: The tool executes in `< 50ms`. The agent streams the response immediately without re-synthesizing code:
   > *"The 45th Fibonacci number is **1,134,903,170**."*
4. **Tool Reuse Counter**: In the **Ecosystem Tools** page (`/ecosystem-tools`), the tool's reuse counter increments and its Dual-Gate reliability score increases.

---

## 🧪 Scenario 3: Complex Financial Tool & Autonomous Self-Repair

*Demonstrates multi-variable algorithmic calculation, parameter schema extraction, and boundary handling.*

### Prompt to Copy & Paste:
```text
Create a tool to calculate compound interest given principal, annual interest rate (as a percentage), compoundings per year, and duration in years. Calculate for $15,000 at 6.5% compounded quarterly for 8 years.
```

### Expected Behavior:
1. **Tool Synthesis**: Generates `compound_interest(principal: float, rate_percent: float, times_compounded: int, years: float)`.
2. **Adversarial Pytest Generation**: Synthesizes test cases verifying $t=0$, quarterly compounding ($n=4$), and negative checks.
3. **Conversational Polish**: The chat bubble provides a clear, friendly breakdown:
   > *"Investing **$15,000** at an annual interest rate of **6.5%** compounded quarterly for **8 years** will yield a final balance of **$25,116.89**, earning you **$10,116.89** in total interest."*
4. No raw formulas or Python code clutter the chat bubble—all code resides cleanly in the **Forged Code** tab of the Activity Drawer.

---

## 🧪 Scenario 4: Document-Grounded Tool Forging

*Demonstrates MinIO S3 document integration, schema extraction, and citation provenance.*

1. **Attach Document**:
   - In the chat input, click the paperclip attachment icon.
   - Upload any document containing numeric or tabular data (e.g., CSV, text financial statement, or PDF).
2. **Send Prompt**:
   ```text
   Analyze the uploaded document and write a tool to compute the average and maximum values from the table.
   ```
3. **Expected Behavior**:
   - The agent retrieves the document text from MinIO S3, passes it into `document_context`, synthesizes a customized parsing tool, and runs it against the data.
   - The response includes both a `[Tool: ...]` badge and a `[Doc: filename.csv]` citation badge. Clicking the document citation displays the referenced excerpt.

---

## 🧪 Scenario 5: External Model Context Protocol (MCP) Gateway

*Demonstrates connecting external AI clients (Claude Desktop or Cursor IDE) directly to your forged tools.*

1. **Obtain MCP Gateway URL & Configuration**:
   - Navigate to the **Ecosystem Tools** page (`/ecosystem-tools`).
   - Click the **MCP Gateway** button in the header toolbar.
   - The modal displays your personal gateway endpoint:
     `http://localhost:8000/api/mcp/sse?token=<YOUR_JWT_ACCESS_TOKEN>`
2. **Configure Claude Desktop (`claude_desktop_config.json`)**:
   - Copy the ready-made JSON snippet from the modal:
     ```json
     {
       "mcpServers": {
         "self-forging-ai": {
           "url": "http://localhost:8000/api/mcp/sse",
           "headers": {
             "Authorization": "Bearer YOUR_JWT_ACCESS_TOKEN"
           }
         }
       }
     }
     ```
3. **Verify in External Client**:
   - Start Claude Desktop or Cursor.
   - Ask: *"What tools do you have available?"*
   - Claude Desktop will list your dynamically forged tools (e.g. `calculate_fibonacci`, `compound_interest`).
   - Ask Claude to execute the tool—it will invoke the Self-Forging AI MCP Gateway in real time and return the result!

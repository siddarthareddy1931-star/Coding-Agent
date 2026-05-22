# 🤖 ROBOT — Secure Self-Correcting AI Coding Agent

**ROBOT** is an autonomous, self-correcting Python code generation engine powered by local Large Language Models (via Ollama). It features a strict execution workflow that validates output against natural language leakage, securely verifies executable logic using an **AST-based Security Policy Visitor**, blocks attribute traversal bypasses, and automatically iterates on runtime errors to achieve flawless code correctness.

> [!WARNING]
> **WARNING: This project executes AI-generated code. Do not run untrusted prompts on your main machine.**
> For maximum isolation, enable the secure Docker sandbox configuration option to restrict filesystem access, network connectivity, and resource usage.

---

## ✨ Key Features

- **🛡️ Comprehensive AST Restrictions**: Uses standard Abstract Syntax Tree parsing (`ast.NodeVisitor`) to statically intercept and block dangerous modules (`os`, `sys`, `subprocess`, `socket`, `urllib`, etc.), forbidden function calls (`eval`, `exec`, `__import__`, `getattr`), and double-underscore attribute traversals before execution.
- **🐳 Configurable Docker Sandboxing**: Features optional isolated containerized execution via Docker (`USE_DOCKER = True`) enforcing ephemeral lifecycles (`--rm`), complete network isolation (`--network none`), memory caps (`--memory 128m`), strict CPU shares (`--cpus 0.5`), read-only root filesystems (`--read-only`), and process limits (`--pids-limit 16`).
- **🧠 Internal Reasoning Engine**: Employs a dual-phase prompt workflow where the agent internally evaluates architecture, library constraints, and edge cases before outputting code.
- **🔁 Autonomous Multi-Turn Self-Correction**: If the code encounters a syntax error or runtime exception, the actual stderr trace and failing code are fed back to the LLM to autonomously stabilize the script.
- **🚫 Fluff & Leakage Protection**: Filters out standard conversational filler words (*"Here"*, *"Sure"*, *"Explanation"*) to guarantee pure, unadulterated code output.
- **⚡ Non-Blocking Execution Emulator**: Standard input calls are seamlessly monkey-patched via a custom `SafeInput` handler to automatically resolve menu-driven loops and prevent hanging execution verification.
- **🎨 Ultra-Premium UI Renderings**: Uses the `rich` library to render sleek glowing ASCII banners, Monokai code highlighting blocks, dynamic execution status spinners, and clearly demarcated status panels.

---

## 🚀 Getting Started

### Prerequisites

Ensure you have the following installed on your local machine:

1. **Python 3.10+**
2. **Ollama** running locally with the target model (default: `gemma4:latest`).
3. **Rich Library** for styled terminal output.
4. **Docker** *(Optional)*: Required only if running in secure containerized sandbox mode (`USE_DOCKER = True`).

```powershell
# Install the required styling dependency
pip install rich
```

### Running the Agent

Launch the secure interactive coding interface from your terminal:

```powershell
python agent.py
```

Enter your precise programming request at the glowing input prompt.

---

## ⚙️ Configuration & Security Customization

Open `agent.py` to toggle internal security parameters:

- **`USE_DOCKER`**: Set to `True` to redirect script execution into an isolated ephemeral container environment natively enforcing security limits.
- **`MAX_OUTPUT_LEN`**: Restricts captured stdout/stderr sizes (default: `10000` chars) to protect against buffer overflow or memory exhaustion attacks.
- **`EXECUTION_TIMEOUT`**: Sets the execution timeout upper bound (default: `30` seconds).
- **`model`**: Adjust the target model directly within `agent_loop()` signatures (e.g., `llama3:latest`, `gemma:7b`).

---

## 🛠️ Architecture & Execution Flow

```
┌─────────────────┐      ┌──────────────────┐      ┌─────────────────┐
│  User Request   ├─────►│  Ollama Engine   ├─────►│ Code Extraction │
└─────────────────┘      └──────────────────┘      └────────┬────────┘
                                                            │
                                                            ▼
┌─────────────────┐      ┌──────────────────┐      ┌─────────────────┐
│ Final Solution  │◄─────┤ Secure Sandbox   │◄─────┤ AST Policy Scan │
└─────────────────┘      └────────┬─────────┘      └─────────────────┘
   (If Success)                   │
                                  ▼ (If Runtime Error)
                         ┌──────────────────┐
                         │ Self-Correction  │ (Feeds Error Back)
                         └──────────────────┘
```

1. **Input Submission**: User supplies a structured coding challenge.
2. **Generation Phase**: Model generates pure Python implementations adhering to strict output schema.
3. **AST Inspection Phase**: The AST policy visitor checks nodes for dangerous imports, system hooks, or reflective attribute traversal paths.
4. **Execution Phase**: The verified payload runs within a protected `SafeInput()` standard input layout, optionally contained entirely inside an isolated Docker instance.
5. **Self-Correction Phase**: Execution failures trigger up to 3 automated self-correction reflection turns.

---

## 📜 License

Distributed under the MIT License. Feel free to adapt the AST restriction rules or Docker isolation templates for custom deployment patterns.

# 🤖 ROBOT — Advanced Self-Correcting AI Coding Agent

**ROBOT** is an autonomous, self-correcting Python code generation engine powered by local Large Language Models (via Ollama). It features a strict execution workflow that validates output against natural language leakage, securely verifies executable logic in an isolated subprocess sandbox, and automatically iterates on runtime errors to achieve flawless code correctness.

---

## ✨ Key Features

- **🧠 Internal Reasoning Engine**: Employs a dual-phase prompt workflow where the agent internally evaluates architecture, library constraints, and edge cases before outputting code.
- **🛡️ Multi-Layered Sandbox Security**: Automatically verifies logic in an isolated background process (`subprocess.run`), implementing strict static analysis to intercept and reject dangerous primitives (`os.remove`, `subprocess`, `eval`, `exec`) before execution.
- **📦 Verified Package Integration**: Features dependency auto-discovery with a strict cryptographic-style execution whitelist (`SAFE_PACKAGES`) to reliably prevent unauthorized arbitrary code execution.
- **🔁 Autonomous Self-Correction**: If the code encounters a `SyntaxError`, `ValueError`, or any runtime failure, the real stderr output and failing code are fed back to the LLM for automated multi-turn self-correction.
- **🚫 Forbidden Conversational Filters**: Rejects common model filler words (*"Here"*, *"Sure"*, *"Explanation"*, etc.) to guarantee zero natural language fluff.
- **⚡ Interactive Loop Protection**: Patched `builtins.input` via custom `SafeInput` logic to automatically resolve menu-driven infinite loops and prevent timeouts during background verification.
- **🎨 Premium Visual Output**: Leverages the `rich` library to render sleek glowing ASCII art banners, Monokai syntax highlighting, status spinners, and clearly defined status panels.

---

## 🚀 Getting Started

### Prerequisites

Ensure you have the following installed on your machine:

1. **Python 3.10+**
2. **Ollama** running locally with the target model (default: `gemma4:latest`).
3. **Rich Library** for styled UI output.

```powershell
# Install the required styling library
pip install rich
```

### Running the Agent

Start the strict interactive session from your terminal:

```powershell
python agent.py
```

Upon launching, you will be greeted by the interactive console header. Enter your programming task at the input prompt.

---

## 🛠️ Architecture & Workflow

```
┌─────────────────┐      ┌──────────────────┐      ┌─────────────────┐
│  User Request   ├─────►│  Ollama Engine   ├─────►│ Code Extraction │
└─────────────────┘      └──────────────────┘      └────────┬────────┘
                                                            │
                                                            ▼
┌─────────────────┐      ┌──────────────────┐      ┌─────────────────┐
│ Final Solution  │◄─────┤ Subprocess Check │◄─────┤ SafeInput Patch │
└─────────────────┘      └────────┬─────────┘      └─────────────────┘
   (If Success)                   │
                                  ▼ (If Runtime Error)
                         ┌──────────────────┐
                         │ Self-Correction  │ (Feeds Error Back)
                         └──────────────────┘
```

1. **Input Submission**: User supplies a strict coding challenge.
2. **Generation Phase**: Model adheres strictly to pure code generation without backticks, comments, or conversation.
3. **Validation Phase**: Validates output strings against forbidden filler words and extracts clean code blocks using regularized string slicing.
4. **Execution Phase**: The script is wrapped with module-level layout safeguards and a non-blocking dummy `SafeInput()` standard input emulator.
5. **Self-Correction Phase**: Errors trigger up to 3 iterative self-correction cycles automatically.

---

## 💻 Example Usage

### 1. General Processing Script

**Prompt**:
> `Write a Python function to compute the Fibonacci sequence up to N terms.`

**Agent Output**:
Generates pure un-fenced executable code, tests it directly, and displays the final working output seamlessly.

### 2. Irrelevant Non-Programming Request

**Prompt**:
> `Who won the World Cup in 2022?`

**Agent Output**:

```text
⚠️  Invalid Request
ERROR: INVALID REQUEST
```

---

## ⚙️ Configuration & Customization

Open `agent.py` to customize internal parameters:

- **`model`**: Adjust the target local model identifier inside the signature of `agent_loop()` (e.g., `llama3:latest`, `gemma:7b`).
- **`max_attempts`**: Define the upper boundary of self-correction iteration cycles (default: `3`).
- **`timeout`**: Control long-running algorithm thresholds inside `execute_code()` (default: `30` seconds).
- **`FORBIDDEN_WORDS`**: Expand the list of filter exclusions to enforce organizational coding guidelines.

---

## 📜 License

Distributed under the MIT License. Feel free to modify and adapt the sandbox logic for custom deployment integrations.

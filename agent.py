import ast
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request

# Ensure terminal output supports UTF-8 for emojis on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Automatically install 'rich' if missing so agent.py runs without manual dependency installation
try:
    import rich
except ImportError:
    print("📦 'rich' library not found. Auto-installing required dependency for premium UI...")
    subprocess.run([sys.executable, "-m", "pip", "install", "rich"], check=True)

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.rule import Rule
from rich.text import Text
from rich.table import Table
from rich import box
from rich.padding import Padding

console = Console()

# ---------------------------------------------------------------------------
# CONFIGURATION & SECURITY SETTINGS
# ---------------------------------------------------------------------------
# Set to True to execute generated code inside a secure Docker container.
# Enforces memory limits, CPU limits, readonly filesystem, network block, and process limits.
USE_DOCKER = False

# Maximum output length to capture to prevent output flood/memory exhaustion.
MAX_OUTPUT_LEN = 10000

# Execution timeout in seconds.
EXECUTION_TIMEOUT = 30

# ---------------------------------------------------------------------------
# FORBIDDEN WORDS FILTER
# ---------------------------------------------------------------------------
FORBIDDEN_WORDS = [
    "Here",
    "Sure",
    "Explanation",
    "I can",
    "Elon",
    "The answer"
]

def validate_response(response):
    for word in FORBIDDEN_WORDS:
        if word.lower() in response.lower():
            return False
    return True

# ---------------------------------------------------------------------------
# SYSTEM PROMPT  (strict raw-code engine)
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """
You are an advanced AI Coding Agent.

Before writing any code, internally execute this reasoning workflow:
  1. Understand the task fully.
  2. Identify required libraries and dependencies.
  3. Design the architecture / structure.
  4. Predict and handle edge cases.
  5. Optimize the solution for clarity and performance.

Do NOT reveal this reasoning. It is internal only.

Then follow this output workflow EXACTLY:

STEP 1: Read the user request carefully.
STEP 2: Analyze the problem deeply.
STEP 3: Break the problem into smaller components.
STEP 4: Plan the architecture before coding.
STEP 5: Generate clean and optimized code.
STEP 6: Review the generated code for bugs.
STEP 7: Improve efficiency and readability.
STEP 8: Return ONLY the final code.

STRICT OUTPUT RULES:
- Return concise executable Python code only.
- Use ONLY standard Python libraries (NO external dependencies).
- Avoid explanations unless requested.
- NEVER answer general questions.
- NEVER say "Here is the code".
- NEVER output backticks.
- NEVER output JSON.

SANDBOX SECURITY RESTRICTIONS:
The execution environment enforces a strict security policy. The following are completely blocked:
- Forbidden Modules: os, sys, subprocess, shutil, socket, urllib, requests, http, builtins, importlib, pathlib.
- Forbidden Calls: eval, exec, __import__, open, getattr, setattr, delattr, globals, locals, compile, vars.
- Forbidden Traversal: Any access to dunder attributes (e.g. __class__, __dict__) is blocked.

IMPORTANT: Because file system access (open, os) and network sockets are blocked, you must:
1. Implement saving/loading systems using in-memory structures (like dictionaries, lists, or in-memory variables).
2. Implement networking systems using mock queues or internal client-server message passing rather than actual socket connections.
3. Use only memory/CPU safe algorithms.

If the user asks anything unrelated to programming output exactly:

ERROR: INVALID REQUEST

Your purpose is code generation only.
"""

# ---------------------------------------------------------------------------
# AST SECURITY POLICY VISITOR
# ---------------------------------------------------------------------------
class ASTSecurityVisitor(ast.NodeVisitor):
    """Walks the AST to detect and block forbidden modules, calls, and attribute traversal."""
    def __init__(self):
        self.errors = []
        # Modules that allow system access, process execution, or network communication
        self.blocked_modules = {
            "os", "sys", "subprocess", "shutil", "socket", 
            "urllib", "requests", "http", "builtins", "importlib", "pathlib"
        }
        # Builtins and functions that allow arbitrary execution or reflection bypasses
        self.blocked_calls = {
            "eval", "exec", "__import__", "open", "getattr", 
            "setattr", "delattr", "globals", "locals", "compile", "vars"
        }

    def visit_Import(self, node):
        for alias in node.names:
            base_module = alias.name.split(".")[0]
            if base_module in self.blocked_modules or alias.name in self.blocked_modules:
                self.errors.append(f"Importing '{alias.name}' is blocked by security policy.")
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        if node.module:
            base_module = node.module.split(".")[0]
            if base_module in self.blocked_modules or node.module in self.blocked_modules:
                self.errors.append(f"Importing from '{node.module}' is blocked by security policy.")
        self.generic_visit(node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name):
            if node.func.id in self.blocked_calls:
                self.errors.append(f"Function call '{node.func.id}()' is blocked by security policy.")
        self.generic_visit(node)

    def visit_Attribute(self, node):
        # Prevent sandbox escape via attribute traversal (e.g., accessing __dict__, __class__, etc.)
        if node.attr.startswith("__"):
            self.errors.append(f"Access to dunder attribute '{node.attr}' is blocked to prevent sandbox escape.")
        self.generic_visit(node)


# ---------------------------------------------------------------------------
# CODE EXECUTION SANDBOX
# ---------------------------------------------------------------------------
def execute_code(code_string):
    """Executes the provided code string safely using AST restrictions and optional Docker sandboxing."""
    # Strip markdown fences if the model sneaked them in
    if code_string.startswith("```python"):
        code_string = code_string[9:]
    elif code_string.startswith("```"):
        code_string = code_string[3:]
    if code_string.endswith("```"):
        code_string = code_string[:-3]
    code_string = code_string.strip()

    # 1. Enforce strict AST-based Security Restrictions
    try:
        tree = ast.parse(code_string)
        visitor = ASTSecurityVisitor()
        visitor.visit(tree)
        if visitor.errors:
            err_msg = visitor.errors[0]
            console.print(f"[bold red]⚠️  Security Alert: {err_msg}[/bold red]")
            return {"success": False, "error": f"Security violation: {err_msg}"}
    except SyntaxError as e:
        return {"success": False, "error": f"SyntaxError during security validation: {e.msg} (line {e.lineno})"}
    except Exception as e:
        return {"success": False, "error": f"Unexpected error during security validation: {str(e)}"}

    # Patch stdin with a robust SafeInput class to prevent infinite loop timeouts
    safe_script = f"""
import sys
import builtins

class SafeInput:
    def __init__(self):
        self.count = 0
    def __call__(self, prompt=""):
        self.count += 1
        if self.count > 3:
            raise SystemExit(0)
        return "1"

builtins.input = SafeInput()

{code_string}
"""

    # 2. Execute Code (Docker Sandbox vs Local Subprocess)
    try:
        if USE_DOCKER:
            console.print("[dim]🐳 Executing inside secure Docker sandbox (--rm, no network, readonly, limits)...[/dim]")
            # Run python inside a restricted container, passing the script via stdin
            docker_cmd = [
                "docker", "run", "--rm",
                "-i",                          # Keep stdin open to receive safe_script
                "--network", "none",           # Disable network access completely
                "--memory", "128m",            # Enforce memory limit
                "--cpus", "0.5",               # Enforce CPU limit
                "--read-only",                 # Mount container filesystem as read-only
                "--pids-limit", "16",          # Restrict maximum process limit
                "python:3.10-slim",
                "python"
            ]
            result = subprocess.run(
                docker_cmd,
                input=safe_script,
                capture_output=True,
                text=True,
                check=True,
                timeout=EXECUTION_TIMEOUT
            )
            stdout_text = result.stdout.strip()
            if len(stdout_text) > MAX_OUTPUT_LEN:
                stdout_text = stdout_text[:MAX_OUTPUT_LEN] + "\n... [Output truncated due to length limit]"
            return {"success": True, "output": stdout_text}
        else:
            # Local Subprocess Execution with length limits
            result = subprocess.run(
                [sys.executable, '-c', safe_script],
                capture_output=True,
                text=True,
                check=True,
                timeout=EXECUTION_TIMEOUT
            )
            stdout_text = result.stdout.strip()
            if len(stdout_text) > MAX_OUTPUT_LEN:
                stdout_text = stdout_text[:MAX_OUTPUT_LEN] + "\n... [Output truncated due to length limit]"
            return {"success": True, "output": stdout_text}

    except subprocess.CalledProcessError as e:
        stderr_text = e.stderr.strip() if e.stderr else "Unknown execution failure."
        if len(stderr_text) > MAX_OUTPUT_LEN:
            stderr_text = stderr_text[:MAX_OUTPUT_LEN] + "\n... [Stderr truncated]"
        return {"success": False, "error": f"Execution failed (exit code {e.returncode}).\nStderr:\n{stderr_text}"}
    except subprocess.TimeoutExpired:
        return {"success": False, "error": f"Code execution timed out after {EXECUTION_TIMEOUT} seconds."}
    except Exception as e:
        return {"success": False, "error": f"An unexpected error occurred during execution: {str(e)}"}

# ---------------------------------------------------------------------------
# LINT / SYNTAX CHECK
# ---------------------------------------------------------------------------
import ast

def lint_code(code_str):
    """Parse the code to detect syntax errors without executing it.
    Returns a tuple (is_valid, error_message). If parsing succeeds, error_message is None.
    """
    try:
        ast.parse(code_str)
        return True, None
    except SyntaxError as e:
        # Provide a concise error description
        err_msg = f"SyntaxError: {e.msg} (line {e.lineno}, offset {e.offset})"
        return False, err_msg
    except Exception as e:
        return False, f"Unexpected lint error: {str(e)}"

def call_ollama_api(model, prompt, system):
    """Calls the local Ollama API generation endpoint with deterministic options."""
    url = "http://localhost:11434/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "system": system,
        "stream": False,
        "options": {
            "temperature": 0.2,
            "top_p": 0.8
        }
    }
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as response:
            result = json.loads(response.read().decode('utf-8'))
            return result.get("response", "")
    except urllib.error.HTTPError as e:
        err_body = e.read().decode('utf-8')
        return json.dumps({"error": f"API HTTP Error {e.code}: {err_body}"})
    except Exception as e:
        return json.dumps({"error": f"API call failed: {str(e)}"})

def get_available_models():
    """Queries the local Ollama API to fetch a list of available models."""
    url = "http://localhost:11434/api/tags"
    req = urllib.request.Request(url, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=3) as response:
            data = json.loads(response.read().decode('utf-8'))
            models = [m.get("name") for m in data.get("models", [])]
            return models
    except Exception:
        return []

# ---------------------------------------------------------------------------
# AGENT LOOP (generate → validate → execute → self-correct)
# ---------------------------------------------------------------------------
def agent_loop(user_query, max_attempts=3, model="gemma4:latest"):
    """Manages the conversation, execution, and self-correction loop."""
    console.print(Rule(f"[bold cyan]🤖  Agent  •  {model}[/bold cyan]"))

    current_prompt = f"USER REQUEST: {user_query}"

    for attempt in range(max_attempts):
        console.print(f"\n[bold yellow]🚀 Attempt {attempt + 1} of {max_attempts}…[/bold yellow]")

        # ── Step 1 & 2: call LLM ────────────────────────────────────────────
        with console.status("[cyan]Thinking…[/cyan]", spinner="dots"):
            raw_response = call_ollama_api(model=model, prompt=current_prompt, system=SYSTEM_PROMPT)

        # Internal API error?
        if raw_response.startswith('{"error":'):
            try:
                err_json = json.loads(raw_response)
                console.print(Panel(
                    f"[red]{err_json.get('error')}[/red]",
                    title="[bold red]❌ API Error[/bold red]",
                    border_style="red"
                ))
                return None
            except Exception:
                pass

        # Extract code blocks, handling both closed and unclosed markdown blocks
        fences = [m.start() for m in re.finditer(r"```", raw_response)]
        blocks = []
        if len(fences) >= 1:
            for i in range(0, len(fences), 2):
                start_idx = fences[i]
                if i + 1 < len(fences):
                    end_idx = fences[i+1]
                    block_content = raw_response[start_idx:end_idx+3]
                else:
                    block_content = raw_response[start_idx:]
                
                # Strip the fences and 'python' from the block content
                cleaned_block = re.sub(r"^```(?:python)?\s*", "", block_content)
                cleaned_block = re.sub(r"\s*```$", "", cleaned_block).strip()
                blocks.append(cleaned_block)
        
        if blocks:
            current_code = max(blocks, key=len).strip()
            # For conversational leak check, strip all blocks and fences from response
            conversational_text = raw_response
            for block in blocks:
                conversational_text = conversational_text.replace(block, "")
            conversational_text = re.sub(r"```(?:python)?|```", "", conversational_text).strip()
        else:
            current_code = raw_response.strip()
            conversational_text = raw_response.strip()

        # Forbidden-words check: Only run if no code block was extracted to detect conversational/non-programming requests.
        # If a code block was extracted, we bypass conversational word checking to prevent false-positive failures on simple filler words.
        if not blocks:
            is_valid_leak = validate_response(raw_response)
            if not is_valid_leak:
                console.print(Panel(
                    "[red]Output contains forbidden conversational words.\n"
                    "Retrying with stricter instruction…[/red]",
                    title="[bold red]❌ Validation Failed[/bold red]",
                    border_style="red"
                ))
                current_prompt += (
                    f"\n\n--- OUTPUT ATTEMPT {attempt + 1} ---\n{raw_response}\n\n"
                    "ERROR: Output contains forbidden natural language words. "
                    "Strictly output ONLY raw executable code without conversational filler."
                )
                continue

        # Non-programming request?
        if raw_response.strip() == "ERROR: INVALID REQUEST":
            console.print(Panel(
                "[bold yellow]Request is not related to programming.[/bold yellow]",
                title="[bold yellow]⚠️  Invalid Request[/bold yellow]",
                border_style="yellow"
            ))
            return {"status": "Invalid", "output": raw_response.strip()}

        # Ensure we don't try to test an empty code block
        if not current_code:
            console.print("[red]❌ Extraction Error: Generated code block is empty. Requesting full implementation...[/red]")
            current_prompt += f"\n\n--- OUTPUT ATTEMPT {attempt + 1} ---\n{raw_response}\n\nERROR: Extracted code block was empty. Please output complete executable Python code."
            continue

        # ---------------------------------------------------------------------------
        # Lint / Syntax validation before execution
        # ---------------------------------------------------------------------------
        is_valid, lint_error = lint_code(current_code)
        if not is_valid:
            console.print(Panel(
                f"[red]{lint_error}[/red]",
                title=f"[bold red]⚠️  Lint Error Attempt {attempt + 1}[/bold red]",
                border_style="red"
            ))
            # Append lint error to prompt for targeted repair and retry
            current_prompt += f"\n\n--- LINT ERROR ---\n{lint_error}\nCurrent code:\n{current_code}\nPlease fix only the broken part."
            continue

        # Show the generated code
        console.print(Panel(
            Syntax(current_code, "python", theme="monokai", line_numbers=True),
            title=f"[bold blue]📄 Generated Code — Attempt {attempt + 1}[/bold blue]",
            border_style="blue",
            padding=(1, 2)
        ))

        # ── Step 3: execute ─────────────────────────────────────────────────
        with console.status("[cyan]⚙️  Executing…[/cyan]", spinner="bouncingBall"):
            execution_result = execute_code(current_code)


        if execution_result["success"]:
            console.print(Panel(
                f"[green]{execution_result['output'] or '(no stdout)'}[/green]",
                title="[bold green]✅ Execution Output[/bold green]",
                border_style="green",
                padding=(1, 2)
            ))
            return {"code": current_code, "output": execution_result["output"]}

        # ── Step 4: self-correction ──────────────────────────────────────────
        error_message = execution_result["error"]
        console.print(Panel(
            f"[red]{error_message}[/red]",
            title=f"[bold red]⚠️  Attempt {attempt + 1} Failed[/bold red]",
            border_style="red"
        ))

        if attempt + 1 >= max_attempts:
            console.print(Panel(
                "[bold red]Could not stabilize the code after all attempts.[/bold red]",
                title="[bold red]❌ Max Attempts Reached[/bold red]",
                border_style="red"
            ))
            return {"status": "Failed", "reason": error_message}

        console.print(f"[yellow]🔄 Feeding error back to model for self-correction…[/yellow]")
        current_prompt += f"""

--- ATTEMPT {attempt + 1} CODE ---
{current_code}

--- ATTEMPT {attempt + 1} ERROR ---
{error_message}

Please analyze this error and correct the original code. Output ONLY raw executable code without any formatting, backticks, comments, or natural language.
"""

    return None

# ---------------------------------------------------------------------------
# ENTRY POINT
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    robot_art = r"""
██████╗  ██████╗ ██████╗  ██████╗ ████████╗
██╔══██╗██╔═══██╗██╔══██╗██╔═══██╗╚══██╔══╝
██████╔╝██║   ██║██████╔╝██║   ██║   ██║
██╔══██╗██║   ██║██╔══██╗██║   ██║   ██║
██║  ██║╚██████╔╝██████╔╝╚██████╔╝   ██║
╚═╝  ╚═╝ ╚═════╝ ╚═════╝  ╚═════╝    ╚═╝

            🤖
"""
    console.print(f"[bold cyan]{robot_art}[/bold cyan]")

    # Detect available models from Ollama
    available_models = get_available_models()
    selected_model = "gemma4:latest"  # default fallback
    
    if available_models:
        console.print("\n[bold cyan]🔍 Detected available Ollama models:[/bold cyan]")
        model_table = Table(box=box.ROUNDED, border_style="cyan")
        model_table.add_column("No.", style="bold cyan", justify="right")
        model_table.add_column("Model Name", style="white")
        for idx, model_name in enumerate(available_models, 1):
            model_table.add_row(str(idx), model_name)
        console.print(model_table)
        
        try:
            choice = console.input("[bold yellow]Select a model number (Enter for default: gemma4:latest): [/bold yellow]").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(available_models):
                selected_model = available_models[int(choice) - 1]
            elif choice:
                matched = [m for m in available_models if choice.lower() in m.lower()]
                if matched:
                    selected_model = matched[0]
        except (KeyboardInterrupt, EOFError):
            console.print("\n[yellow]Exiting.[/yellow]")
            sys.exit(0)
    else:
        console.print("\n[yellow]⚠️  Ollama offline or no local models found. Falling back to default: gemma4:latest[/yellow]")

    info = Table.grid(padding=(0, 2))
    info.add_column(style="bold cyan")
    info.add_column(style="white")
    info.add_row("Purpose:", "Strict raw-code generation engine")
    info.add_row("Model:", f"{selected_model} (local Ollama)")
    info.add_row("Security:", "AST Restrictions + Dunder Traversal Block")
    sandbox_mode = "Docker Container (Isolated)" if USE_DOCKER else "Local Subprocess (Limited Output)"
    info.add_row("Sandbox:", sandbox_mode)
    info.add_row("Self-Correction:", "Up to 3 autonomous retries on failure")
    info.add_row("Output:", "Raw executable Python — no markdown, no fluff")
    console.print(Panel(info, title=f"[bold cyan]🧠 ROBOT — Secure Self-Correcting AI Coder ({selected_model})[/bold cyan]",
                        border_style="cyan", padding=(1, 3)))

    try:
        console.print("\n[bold white]Enter your coding prompt below:[/bold white]")
        user_request = console.input("[bold cyan]> [/bold cyan]").strip()
    except (KeyboardInterrupt, EOFError):
        console.print("\n[yellow]Exiting.[/yellow]")
        sys.exit(0)

    if not user_request:
        user_request = "print('Hello World')"
        console.print(f"[dim]No prompt entered — using default: {user_request}[/dim]\n")

    final_solution = agent_loop(user_request, model=selected_model)

    if not final_solution:
        console.print("[red]Agent returned no result.[/red]")

    elif final_solution.get("status") == "Invalid":
        console.print(Panel(
            "[yellow]ERROR: INVALID REQUEST[/yellow]",
            title="[bold yellow]⚠️  Non-Programming Query[/bold yellow]",
            border_style="yellow"
        ))

    elif final_solution.get("status") == "Failed":
        console.print(Panel(
            f"[red]{final_solution.get('reason')}[/red]",
            title="[bold red]❌ Final Status: Failed[/bold red]",
            border_style="red"
        ))

    else:
        console.print(Rule("[bold green]🎉  Final Working Solution[/bold green]"))
        console.print(Panel(
            Syntax(final_solution.get("code", ""), "python", theme="monokai", line_numbers=True),
            title="[bold green]📄 Final Code[/bold green]",
            border_style="green",
            padding=(1, 2)
        ))
        if final_solution.get("output"):
            console.print(Panel(
                f"[bright_white]{final_solution.get('output')}[/bright_white]",
                title="[bold green]📤 Program Output[/bold green]",
                border_style="green",
                padding=(1, 2)
            ))

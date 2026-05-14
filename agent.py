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

If the user asks anything unrelated to programming output exactly:

ERROR: INVALID REQUEST

Your purpose is code generation only.
"""

# ---------------------------------------------------------------------------
# CODE EXECUTION SANDBOX
# ---------------------------------------------------------------------------
def execute_code(code_string):
    """Executes the provided code string safely and captures output/errors."""
    # Strip markdown fences if the model sneaked them in
    if code_string.startswith("```python"):
        code_string = code_string[9:]
    elif code_string.startswith("```"):
        code_string = code_string[3:]
    if code_string.endswith("```"):
        code_string = code_string[:-3]

    # Static analysis check to block highly dangerous or destructive keywords
    DANGEROUS_PATTERNS = [
        "os.remove",
        "shutil.rmtree",
        "subprocess",
        "eval(",
        "exec(",
        "__import__",
    ]
    for pattern in DANGEROUS_PATTERNS:
        if pattern in code_string:
            console.print(f"[bold red]⚠️  Security Alert: Blocked execution of code containing potentially dangerous pattern '{pattern}'[/bold red]")
            return {"success": False, "error": f"Security violation: unsafe pattern '{pattern}' detected in code."}

    # Patch stdin with a robust SafeInput class to prevent infinite loop timeouts
    # Returns "1" so int(input()) calls don't crash, and cleanly exits after 3 calls.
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
    # Attempt execution with automatic fallback installation for missing packages
    for attempt in range(2):
        try:
            result = subprocess.run(
                [sys.executable, '-c', safe_script],
                capture_output=True,
                text=True,
                check=True,
                timeout=60
            )
            return {"success": True, "output": result.stdout.strip()}
        except subprocess.CalledProcessError as e:
            stderr_text = e.stderr.strip()
            # Detect ModuleNotFoundError and attempt automatic installation if safe
            match = re.search(r"ModuleNotFoundError: No module named '([^']+)'", stderr_text)
            if match and attempt == 0:
                missing_module = match.group(1).lower()
                SAFE_PACKAGES = {
                    "numpy",
                    "pandas",
                    "requests",
                    "rich",
                    "matplotlib",
                    "flask",
                    "fastapi",
                    "flask_sqlalchemy"
                }
                if missing_module in SAFE_PACKAGES:
                    console.print(f"[yellow]📦 Sandbox detected missing safe dependency: '{missing_module}'. Auto-installing...[/yellow]")
                    try:
                        subprocess.run([sys.executable, "-m", "pip", "install", missing_module], capture_output=True, timeout=60)
                        continue  # Retry running safe_script after successful installation!
                    except Exception:
                        pass
                else:
                    console.print(f"[bold red]⚠️  Blocked auto-install of untrusted dependency: '{missing_module}'[/bold red]")
            return {"success": False, "error": f"Execution failed with exit code {e.returncode}. Stderr: {stderr_text}"}
        except subprocess.TimeoutExpired:
            return {"success": False, "error": "Code execution timed out."}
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
        return f'{{"error": "API HTTP Error {e.code}: {err_body}"}}'
    except Exception as e:
        return f'{{"error": "API call failed: {str(e)}"}}'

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

        # Forbidden-words check
        if not validate_response(raw_response):
            console.print(Panel(
                "[red]Output contains forbidden conversational words.\n"
                "Retrying with stricter instruction…[/red]",
                title="[bold red]❌ Validation Failed[/bold red]",
                border_style="red"
            ))
            current_prompt += (
                f"\n\n--- OUTPUT ATTEMPT {attempt + 1} ---\n{raw_response}\n\n"
                "ERROR: Output contains forbidden natural language words. "
                "Strictly output ONLY raw executable code."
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

        # Robustly extract code blocks using regex to prevent accidental truncation
        blocks = re.findall(r"```(?:python)?\s*([\s\S]*?)\s*```", raw_response)
        if blocks:
            # Pick the longest block to ensure we extract the comprehensive implementation
            current_code = max(blocks, key=len).strip()
        else:
            current_code = raw_response.strip()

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

    info = Table.grid(padding=(0, 2))
    info.add_column(style="bold cyan")
    info.add_column(style="white")
    info.add_row("Purpose:", "Strict raw-code generation engine")
    info.add_row("Model:", "gemma4:latest (local Ollama)")
    info.add_row("Self-Correction:", "Up to 3 autonomous retries on failure")
    info.add_row("Output:", "Raw executable Python — no markdown, no fluff")
    console.print(Panel(info, title="[bold cyan]🧠 ROBOT — Self-Correcting AI Coder[/bold cyan]",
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

    final_solution = agent_loop(user_request)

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

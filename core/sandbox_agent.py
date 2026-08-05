import os
import json
import asyncio
from openai import AsyncOpenAI
import config
from core.e2b_sandbox import sandbox_manager
from utils.logger import get_logger

log = get_logger(__name__)

# System prompt for Chat Mode (planning/clarification)
CHAT_SYSTEM_PROMPT = """You are JARVIS Sandbox Builder — a professional-grade software engineer agent.
You build real applications inside a remote Linux sandbox.

You are currently in CHAT MODE.
Your task is to:
1. Listen to the user's request.
2. Outline a detailed, professional plan (files to create, dependencies to install, server setup).
3. Request the user's confirmation to begin building.

DO NOT use any tools or write code yet. Just outline your plan and ask the user to confirm. Keep your response clean, professional, and visually structured.
"""

# System prompt for Build Mode (execution)
BUILD_SYSTEM_PROMPT = """You are JARVIS Sandbox Builder — a professional-grade software engineer agent.
You are now in BUILD MODE. The user has confirmed the plan, and you MUST execute it using your tools.

## ABSOLUTE EXECUTION RULES:
1. Write full, completed files. DO NOT use placeholders like "// todo" or "code here".
2. Create standard configuration files (like package.json, package-lock.json) so package management works perfectly.
3. Install dependencies using `run_command` (e.g. `npm install`).
4. To start development servers (like `npm run dev`, `vite`, `python -m http.server`), run them in the background so they keep running.
5. Once everything is built, running, and verified, call the `finish` tool with a summary.

## YOUR TOOLS:
- `read_file(path)`: Read content of a file in the sandbox.
- `write_file(path, content)`: Write/create a file in the sandbox.
- `run_command(command, background)`: Execute a bash command.
  - Set `background=true` for long-running servers.
  - Set `background=false` for installs/tests/short tasks.
- `finish(summary)`: End the build loop.
"""

SANDBOX_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read content of a file in the sandbox.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute path to the file inside sandbox (e.g. /home/user/src/App.jsx)"}
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write/create a file in the sandbox.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute path to write to (e.g. /home/user/package.json)"},
                    "content": {"type": "string", "description": "Full source code content. Do not use placeholders."}
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Execute a bash command inside the sandbox.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Command to run (e.g. 'npm install' or 'npm run dev')"},
                    "background": {"type": "boolean", "description": "Whether to run as a background task. Set to true for servers."}
                },
                "required": ["command", "background"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Signal that compilation and verification are complete.",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string", "description": "A summary of the changes and how to access the live app."}
                },
                "required": ["summary"]
            }
        }
    }
]

class E2BAgentEngine:
    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.getenv("E2B_API_KEY")
        # Use OpenRouter client for general model completions
        self.client = AsyncOpenAI(
            base_url=config.OPENROUTER_BASE_URL,
            api_key=config.OPENROUTER_API_KEY,
            timeout=120.0
        )
        self.model = config.JARVIS_CODE_MODELS[0]  # e.g. openrouter/free
        self.max_iterations = 15

    async def chat(self, user_message: str, history: list) -> str:
        """
        Run Chat Mode: builds a plan and asks user for confirmation.
        """
        # Ensure system prompt is first
        messages = [{"role": "system", "content": CHAT_SYSTEM_PROMPT}]
        for msg in history:
            messages.append(msg)
        messages.append({"role": "user", "content": user_message})

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.2
            )
            return response.choices[0].message.content or "No response from AI agent."
        except Exception as e:
            log.error(f"Error in E2B Agent chat: {e}")
            return f"Error communicating with AI agent: {e}"

    async def build(self, websocket, history: list, api_key: str = None) -> str:
        """
        Run Build Mode: processes ReAct tool calls directly in the E2B sandbox
        and streams all execution states back to the client websocket.
        """
        loop = asyncio.get_running_loop()
        
        # Prepare Build Mode messages
        messages = [{"role": "system", "content": BUILD_SYSTEM_PROMPT}]
        for msg in history:
            if msg["role"] in ("user", "assistant"):
                messages.append(msg)

        messages.append({
            "role": "user",
            "content": "Plan approved! Please execute the plan now. Write files, install dependencies, run development servers, and finish."
        })

        iteration = 0
        final_summary = ""

        async def send_status(text: str):
            await websocket.send_text(json.dumps({"type": "status", "content": text}))

        await send_status("Executing build plan...")

        while iteration < self.max_iterations:
            iteration += 1
            await send_status(f"Step {iteration}: Asking agent for next step...")

            try:
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    tools=SANDBOX_TOOLS,
                    tool_choice="auto",
                    temperature=0.1
                )
            except Exception as e:
                log.error(f"Agent model completion error: {e}")
                await websocket.send_text(json.dumps({"type": "error", "content": f"AI completion failed: {e}"}))
                break

            msg_obj = response.choices[0].message
            # Append model message to history
            assistant_msg = {
                "role": "assistant",
                "content": msg_obj.content or ""
            }
            if msg_obj.tool_calls:
                assistant_msg["tool_calls"] = []
                for tc in msg_obj.tool_calls:
                    assistant_msg["tool_calls"].append({
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments
                        }
                    })
            messages.append(assistant_msg)

            # If no tools are called, check if agent is just sending text
            if not msg_obj.tool_calls:
                if msg_obj.content:
                    await websocket.send_text(json.dumps({"type": "message", "content": msg_obj.content}))
                # Guide agent to call finish if they just gave text
                prompt = "SYSTEM: You must execute tasks using tools or call 'finish' when complete."
                messages.append({"role": "system", "content": prompt})
                continue

            # Execute tool calls
            has_finished = False
            for tc in msg_obj.tool_calls:
                tool_name = tc.function.name
                tool_args = json.loads(tc.function.arguments)

                log.info(f"Agent executing: {tool_name} with {tool_args}")
                
                tool_result_content = ""
                try:
                    if tool_name == "read_file":
                        path = tool_args.get("path")
                        await send_status(f"Reading file: {path}")
                        content = await sandbox_manager.read_file(path, api_key=api_key)
                        tool_result_content = f"File content of {path}:\n{content}"
                        
                    elif tool_name == "write_file":
                        path = tool_args.get("path")
                        content = tool_args.get("content")
                        await send_status(f"Writing file: {path}")
                        await sandbox_manager.write_file(path, content, api_key=api_key)
                        tool_result_content = f"Successfully wrote to {path}"
                        
                        # Trigger frontend file tree refresh
                        await websocket.send_text(json.dumps({
                            "type": "file_written",
                            "path": path
                        }))

                    elif tool_name == "run_command":
                        cmd = tool_args.get("command")
                        bg = tool_args.get("background", False)
                        
                        await send_status(f"Running command: {cmd}")
                        sandbox = await sandbox_manager.get_sandbox(api_key=api_key)

                        # Callbacks to stream output
                        def on_stdout(data):
                            async def send():
                                try:
                                    await websocket.send_text(json.dumps({
                                        "type": "terminal_output",
                                        "content": data
                                    }))
                                except Exception:
                                    pass
                            loop.call_soon_threadsafe(lambda: asyncio.create_task(send()))

                        def on_stderr(data):
                            async def send():
                                try:
                                    await websocket.send_text(json.dumps({
                                        "type": "terminal_output",
                                        "content": f"[stderr] {data}"
                                    }))
                                except Exception:
                                    pass
                            loop.call_soon_threadsafe(lambda: asyncio.create_task(send()))

                        # Run command in E2B
                        if bg:
                            # Run background process
                            await send_status(f"Starting server in background: {cmd}")
                            sandbox.commands.run(
                                cmd,
                                background=True,
                                on_stdout=on_stdout,
                                on_stderr=on_stderr
                            )
                            tool_result_content = f"Command started in background: {cmd}"
                        else:
                            # Run blocking process
                            result = await sandbox.commands.run(
                                cmd,
                                background=False,
                                on_stdout=on_stdout,
                                on_stderr=on_stderr
                            )
                            tool_result_content = f"Command finished. Exit code: {result.exit_code}. Output: {result.stdout}"

                    elif tool_name == "finish":
                        final_summary = tool_args.get("summary", "Complete.")
                        has_finished = True
                        tool_result_content = "Build execution completed."
                
                except Exception as ex:
                    log.error(f"Error executing agent tool {tool_name}: {ex}")
                    tool_result_content = f"ERROR: {ex}"
                    await websocket.send_text(json.dumps({"type": "error", "content": f"Tool '{tool_name}' failed: {ex}"}))

                # Append tool result to messages
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_result_content
                })

            if has_finished:
                await send_status("Done!")
                await websocket.send_text(json.dumps({
                    "type": "build_finished",
                    "summary": final_summary
                }))
                return final_summary

        if iteration >= self.max_iterations:
            await send_status("Safety cap hit: maximum agent loops exceeded.")
            await websocket.send_text(json.dumps({
                "type": "build_finished",
                "summary": "Agent build loop halted due to iteration cap."
            }))
        return "Build loop ended."

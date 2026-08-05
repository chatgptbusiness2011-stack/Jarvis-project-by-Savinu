import os
import asyncio
from e2b import AsyncSandbox
from utils.logger import get_logger

log = get_logger(__name__)

# Directory names we exclude from recursive listing to avoid high latency and noise
IGNORED_DIRS = {
    "node_modules",
    ".git",
    ".npm",
    ".cache",
    "__pycache__",
    ".venv",
    "dist",
    "build"
}

class E2BSandboxManager:
    """
    Manages E2B Sandbox lifecycle: creation, reconnecting, file listing,
    reading, writing, and hosting public URLs.
    """
    def __init__(self):
        self.active_sandbox = None
        self.sandbox_id = None
        self._lock = asyncio.Lock()

    async def get_sandbox(self, api_key: str = None) -> AsyncSandbox:
        """
        Get the current active sandbox, reconnect to it, or create a new one.
        """
        async with self._lock:
            # If already active, check if we can return it
            if self.active_sandbox:
                try:
                    # Quick check to see if connection is alive (a light command)
                    await self.active_sandbox.commands.run("echo 1", timeout=2)
                    return self.active_sandbox
                except Exception:
                    log.warning("Cached sandbox connection failed check, attempting reconnect or new creation.")
                    self.active_sandbox = None

            # Get API Key from arguments or environment
            key = api_key or os.getenv("E2B_API_KEY")
            if not key:
                raise ValueError("E2B_API_KEY is not configured or provided.")

            # Try to reconnect if we have a sandbox_id
            if self.sandbox_id:
                try:
                    log.info(f"Attempting to reconnect to sandbox: {self.sandbox_id}")
                    self.active_sandbox = await AsyncSandbox.connect(self.sandbox_id, api_key=key)
                    log.info(f"Reconnected successfully to sandbox: {self.sandbox_id}")
                    return self.active_sandbox
                except Exception as e:
                    log.error(f"Failed to reconnect to sandbox {self.sandbox_id}: {e}")
                    self.sandbox_id = None

            # Create new sandbox
            log.info("Creating a new E2B Sandbox...")
            self.active_sandbox = await AsyncSandbox.create(api_key=key)
            self.sandbox_id = self.active_sandbox.sandbox_id
            log.info(f"New E2B Sandbox created successfully. ID: {self.sandbox_id}")
            return self.active_sandbox

    async def reset_sandbox(self, api_key: str = None) -> AsyncSandbox:
        """
        Kill active sandbox (if any) and force-initiate a fresh one.
        """
        async with self._lock:
            if self.active_sandbox:
                try:
                    log.info(f"Killing active sandbox {self.sandbox_id}...")
                    await self.active_sandbox.kill()
                except Exception as e:
                    log.warning(f"Error killing sandbox: {e}")
                self.active_sandbox = None
                self.sandbox_id = None

            key = api_key or os.getenv("E2B_API_KEY")
            if not key:
                raise ValueError("E2B_API_KEY is not configured or provided.")

            log.info("Creating a fresh E2B Sandbox...")
            self.active_sandbox = await AsyncSandbox.create(api_key=key)
            self.sandbox_id = self.active_sandbox.sandbox_id
            log.info(f"Fresh E2B Sandbox created successfully. ID: {self.sandbox_id}")
            return self.active_sandbox

    async def list_files_recursive(self, api_key: str = None, path: str = "/home/user") -> list:
        """
        Recursively lists all files in the sandbox under a path, ignoring system directories.
        """
        sandbox = await self.get_sandbox(api_key)
        
        async def recurse(current_path):
            tree = []
            try:
                entries = await sandbox.files.list(current_path)
                # Sort entries: directories first, then alphabetically
                entries_sorted = sorted(entries, key=lambda e: (e.type != "dir", e.name.lower()))
                
                for entry in entries_sorted:
                    # Ignore standard hidden/cache/bulky folders
                    if entry.type == "dir" and entry.name in IGNORED_DIRS:
                        continue
                        
                    node = {
                        "name": entry.name,
                        "path": entry.path,
                        "type": entry.type
                    }
                    if entry.type == "dir":
                        node["children"] = await recurse(entry.path)
                    tree.append(node)
            except Exception as e:
                log.error(f"Error listing files under {current_path}: {e}")
            return tree

        return await recurse(path)

    async def read_file(self, path: str, api_key: str = None) -> str:
        """
        Read a file's full content from the sandbox.
        """
        sandbox = await self.get_sandbox(api_key)
        return await sandbox.files.read(path)

    async def write_file(self, path: str, content: str, api_key: str = None):
        """
        Write a file to the sandbox, auto-creating directory directories if needed.
        """
        sandbox = await self.get_sandbox(api_key)
        
        # Ensure parent directories exist
        parent_dir = os.path.dirname(path)
        if parent_dir and parent_dir != "/" and parent_dir != "/home" and parent_dir != "/home/user":
            try:
                # E2B Sandbox runs Linux. Running mkdir -p is standard.
                await sandbox.commands.run(f"mkdir -p {parent_dir}")
            except Exception as e:
                log.warning(f"Failed to run mkdir -p for parent: {e}")

        await sandbox.files.write(path, content)

    async def get_preview_url(self, port: int = 3000, api_key: str = None) -> str:
        """
        Get the public iframe URL mapping for a sandbox port.
        """
        sandbox = await self.get_sandbox(api_key)
        host = sandbox.get_host(port)
        return f"https://{host}"

# Global singleton manager
sandbox_manager = E2BSandboxManager()

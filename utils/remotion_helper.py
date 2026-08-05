"""
Remotion Helper Layer
Handles project initialization, code injection, rendering, and local serving.
"""

import os
import subprocess
import json
import http.server
import socketserver
import threading
from utils.logger import get_logger

log = get_logger(__name__)

class RemotionHelper:
    def __init__(self, project_path="remotion-project"):
        self.project_path = os.path.abspath(project_path)
        self.out_path = os.path.join(self.project_path, "out")
        self.public_path = os.path.join(self.project_path, "public")
        self.server_port = 8080
        self.server_thread = None
        
        # Ensure project root exists
        if not os.path.exists(self.project_path):
            os.makedirs(self.project_path, exist_ok=True)

    def is_initialized(self):
        """Check if node_modules and package.json exist."""
        return os.path.exists(os.path.join(self.project_path, "package.json")) and \
               os.path.exists(os.path.join(self.project_path, "node_modules"))

    async def initialize(self):
        """Scaffold a new Remotion project if not initialized."""
        if self.is_initialized():
            return True

        log.info("[bold yellow]Initializing Remotion project...[/bold yellow]")
        
        # Create folder structure
        os.makedirs(os.path.join(self.project_path, "src", "compositions"), exist_ok=True)
        os.makedirs(self.out_path, exist_ok=True)
        os.makedirs(self.public_path, exist_ok=True)

        # 1. package.json
        pkg_json = {
            "name": "jarvis-remotion-video",
            "version": "1.0.0",
            "scripts": {
                "start": "npx remotion studio src/index.tsx",
                "render": "npx remotion render src/index.tsx MyComposition out/video.mp4"
            },
            "dependencies": {
                "@remotion/cli": "4.0.291",
                "remotion": "4.0.291",
                "react": "18.3.1",
                "react-dom": "18.3.1"
            },
            "devDependencies": {
                "@types/react": "18.3.3",
                "typescript": "5.4.5"
            }
        }
        with open(os.path.join(self.project_path, "package.json"), "w") as f:
            json.dump(pkg_json, f, indent=2)

        # 2. tsconfig.json
        tsconfig = {
            "compilerOptions": {
                "lib": ["dom", "esnext"],
                "target": "esnext",
                "module": "esnext",
                "moduleResolution": "bundler",
                "jsx": "react-jsx",
                "allowSyntheticDefaultImports": True,
                "esModuleInterop": True,
                "strict": True,
                "resolveJsonModule": True
            }
        }
        with open(os.path.join(self.project_path, "tsconfig.json"), "w") as f:
            json.dump(tsconfig, f, indent=2)

        # 3. Entry point (src/index.tsx)
        with open(os.path.join(self.project_path, "src", "index.tsx"), "w") as f:
            f.write('import { registerRoot } from "remotion";\nimport { Root } from "./Root";\nregisterRoot(Root);\n')

        # 4. Root (src/Root.tsx) — Placeholder that will be updated
        self._write_root_file([])

        # 5. npm install
        log.info("Running npm install (this may take a minute)...")
        try:
            subprocess.run(["npm", "install", "--legacy-peer-deps"], cwd=self.project_path, check=True, shell=True)
            log.info("[bold green]Remotion project initialized successfully.[/bold green]")
            return True
        except subprocess.CalledProcessError as e:
            log.error(f"Failed to install dependencies: {e}")
            return False

    def _write_root_file(self, compositions):
        """Write src/Root.tsx with the current list of compositions."""
        # Use a more robust import strategy that handles named vs default vs case mismatches
        import_lines = []
        comp_tags = []
        
        for c in compositions:
            safe_var_name = c['name'].replace('-', '_').replace(' ', '_')
            var_name = f"__mod_{safe_var_name}"
            import_lines.append(f"import * as {var_name} from './compositions/{c['name']}';")
            
            # Resolve the component: try named export, then default, then first export
            res_line = f"const Comp_{safe_var_name} = {var_name}['{c['name']}'] || {var_name}.{safe_var_name} || {var_name}.default || Object.values({var_name}).find(v => typeof v === 'function');"
            import_lines.append(res_line)

            comp_tags.append(f"""      <Composition
        id="{c['id']}"
        component={{Comp_{safe_var_name}}}
        durationInFrames={{{c['duration']}}}
        fps={{{c['fps']}}}
        width={{{c['width']}}}
        height={{{c['height']}}}
        defaultProps={{{json.dumps(c['props'])}}}
      />""")

        imports = "\n".join(import_lines)
        tags = "\n".join(comp_tags)

        content = f"""import React from "react";
import {{ Composition }} from "remotion";
{imports}

export const Root: React.FC = () => {{
  return (
    <>
{tags}
    </>
  );
}};
"""
        with open(os.path.join(self.project_path, "src", "Root.tsx"), "w") as f:
            f.write(content)

    def inject_composition(self, name, code, duration_in_frames=300, fps=30, width=1920, height=1080, props=None):
        """Save specialized React code to a new composition file and register it in Root."""
        file_path = os.path.join(self.project_path, "src", "compositions", f"{name}.tsx")
        
        # Ensure directory exists
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(code)
        
        # Update Root.tsx to include this composition
        compositions = []
        comp_dir = os.path.join(self.project_path, "src", "compositions")
        if os.path.exists(comp_dir):
            for f in os.listdir(comp_dir):
                if f.endswith(".tsx"):
                    comp_name = f[:-4]
                    # We use the provided duration for the NEW composition, 
                    # for others we might need to store them or use a default.
                    # Current strategy: use current duration for the active one.
                    is_current = (comp_name == name)
                    compositions.append({
                        "id": comp_name,
                        "name": comp_name,
                        "duration": duration_in_frames if is_current else 300,
                        "fps": fps,
                        "width": width,
                        "height": height,
                        "props": props or {}
                    })
        
        self._write_root_file(compositions)
        return True

    async def render(self, comp_id, output_name="video.mp4", progress_callback=None):
        """Render a composition to MP4."""
        output_file = os.path.join("out", output_name)
        log.info(f"Rendering {comp_id} -> {output_file}...")
        
        if progress_callback:
            await progress_callback(f"Rendering {comp_id}...")

        try:
            # We use npx remotion render <entry> <id> <output>
            process = subprocess.Popen(
                ["npx", "remotion", "render", "src/index.tsx", comp_id, output_file, "--overwrite", '--browser-executable=C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'],
                cwd=self.project_path,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                shell=True,
                encoding='utf-8',
                errors='replace'
            )
            
            # Stream logs
            for line in process.stdout:
                clean_line = line.strip()
                if clean_line:
                    log.info(f"[Remotion] {clean_line}")
                    if progress_callback and ("Rendering" in clean_line or "Frame" in clean_line or "Progress" in clean_line):
                        await progress_callback(clean_line)
            
            process.wait()
            if process.returncode == 0:
                full_path = os.path.join(self.project_path, output_file)
                log.info(f"Render complete: {full_path}")
                return full_path
            else:
                log.error(f"Render failed with code {process.returncode}")
                return None
        except Exception as e:
            log.error(f"Error during render: {e}")
            return None

    def start_preview_server(self):
        """Start a local HTTP server to serve the 'out' directory."""
        if self.server_thread and self.server_thread.is_alive():
            return f"http://localhost:{self.server_port}"

        def serve():
            import functools
            Handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=self.out_path)
            with socketserver.TCPServer(("", self.server_port), Handler) as httpd:
                log.info(f"Preview server started on port {self.server_port}")
                httpd.serve_forever()

        self.server_thread = threading.Thread(target=serve, daemon=True)
        self.server_thread.start()
        return f"http://localhost:{self.server_port}"

    def get_studio_command(self):
        """Return the command to start Remotion Studio."""
        return f"cd {self.project_path} && npx remotion studio src/index.tsx"

    async def download_asset(self, url: str, filename: str) -> str:
        """Download an asset to the public folder with improved robustness."""
        import httpx
        import re
        
        # Clean URL (sometimes LLMs return markdown or trailing chars)
        url = url.strip().strip("`").strip("'").strip('"')
        if not url.startswith("http"):
            # Try to extract URL from text if it's messy
            match = re.search(r'(https?://[^\s)]+)', url)
            if match:
                url = match.group(1)
            else:
                log.error(f"Invalid URL for download: {url}")
                return ""

        target_path = os.path.join(self.public_path, filename)
        log.info(f"Downloading asset: {url} -> {target_path}")
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        }
        
        try:
            async with httpx.AsyncClient(follow_redirects=True, headers=headers) as client:
                response = await client.get(url, timeout=45.0)
                response.raise_for_status()
                with open(target_path, "wb") as f:
                    f.write(response.content)
            
            # Basic validation: ensure it's not an empty file or just an error page
            if os.path.getsize(target_path) < 100:
                log.warning(f"Downloaded file {filename} is suspiciously small ({os.path.getsize(target_path)} bytes).")
                
            return filename
        except Exception as e:
            log.error(f"Failed to download asset {url}: {e}")
            # If it's a logo, try Clearbit fallback
            if "logo" in filename and "clearbit" not in url:
                try:
                    from urllib.parse import urlparse
                    domain = urlparse(url).netloc
                    # Basic subdomain stripping (cdn., static., images., etc.)
                    parts = domain.split('.')
                    if len(parts) > 2:
                        # Keep only the last two parts (e.g., brand.com)
                        domain = ".".join(parts[-2:])
                    
                    fallback_url = f"https://logo.clearbit.com/{domain}"
                    log.info(f"Attempting Clearbit fallback for logo: {fallback_url}")
                    return await self.download_asset(fallback_url, filename)
                except Exception as ex:
                    log.error(f"Clearbit fallback logic failed: {ex}")
            return ""

    def get_assets(self):
        """List all files in the public folder."""
        if not os.path.exists(self.public_path):
            return []
        return os.listdir(self.public_path)

    def get_studio_command(self) -> str:
        """Return the CLI command to open this project in Remotion Studio."""
        return f'cd "{self.project_path}" && npx remotion studio src/index.tsx'

remotion_helper = RemotionHelper()

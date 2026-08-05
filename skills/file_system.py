"""
JARVIS Agent — File System Skill
Handles file operations with built-in safety (backups, trash staging).
"""

import os
import shutil
import datetime
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger

log = get_logger(__name__)

class FileSystemSkill(BaseSkill):
    def __init__(self):
        self.workspace_root = os.getcwd()
        self.trash_dir = os.path.join(self.workspace_root, "JARVIS_trash")

    @property
    def name(self) -> str:
        return "manage_files"

    @property
    def description(self) -> str:
        return "Perform file operations: list directory, read file, write file, move/rename, and delete. Includes automatic backups and trash staging."

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["list", "read", "write", "move", "copy", "delete", "mkdir", "search", "smart_organize", "open"],
                            "description": "The file operation to perform. 'smart_organize' automatically categorizes and moves all files in a folder into logical subdirectories (Images, Docs, etc.). 'open' opens a file with its default Windows application."
                        },
                        "path": {
                            "type": "string",
                            "description": "Target file(s) or directory."
                        },
                        "recursive": {
                            "type": "boolean",
                            "description": "If true, 'list', 'search', or 'smart_organize' will look through all subdirectories."
                        },
                        "query": {
                            "type": "string",
                            "description": "Filename pattern to search for (glob style, e.g. '*.py')."
                        },
                        "content": {
                            "type": "string",
                            "description": "Content for 'write' action."
                        },
                        "destination": {
                            "type": "string",
                            "description": "Destination path for 'move' action. If 'path' is a wildcard, this must be a directory."
                        },
                        "is_dir": {
                            "type": "boolean",
                            "description": "If true, forces the destination in 'move' to be treated as a directory and created if it doesn't exist."
                        },
                        "create_backup": {

                            "type": "boolean",
                            "description": "Whether to create a backup before modifying/overwriting."
                        }
                    },
                    "required": ["action", "path"]
                }
            }
        }

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        import glob
        action = kwargs.get("action")
        raw_path = kwargs.get("path")
        content = kwargs.get("content", "")
        destination = kwargs.get("destination")
        create_backup = kwargs.get("create_backup", True)
        recursive = kwargs.get("recursive", False)
        query = kwargs.get("query", "*")
        force_is_dir = kwargs.get("is_dir", False)

        # Resolve path to absolute, supporting ~ for home directory
        if not raw_path:
            return SkillResult(success=False, data="", error="Path is required.")

        raw_path = raw_path.replace("%USERPROFILE%", os.path.expanduser("~"))
        if raw_path.startswith("~"):
            raw_path = os.path.expanduser(raw_path)
            
        abs_path = os.path.abspath(raw_path)
        log.info(f"Targeting path: {abs_path}")
        
        try:
            if action == "list":
                return self._list_dir(abs_path, recursive)
            elif action == "search":
                return self._search(abs_path, query)
            elif action == "read":
                return self._read_file(abs_path)
            elif action == "write":
                return self._write_file(abs_path, content, create_backup)
            elif action == "mkdir":
                return self._mkdir(abs_path)
            elif action == "smart_organize":
                return self._smart_organize(abs_path, recursive)
            elif action == "open":
                return await self._open_file(abs_path)
            elif action in ["move", "copy", "delete"]:
                is_wildcard = ("*" in abs_path or "?" in abs_path)
                target_files = glob.glob(abs_path) if is_wildcard else [abs_path]
                
                if not target_files:
                    return SkillResult(success=False, data="", error=f"No files matched: {abs_path}")
 
                successes = []
                errors = []
                
                # Bulk move/copy logic
                if action in ["move", "copy"]:
                    if not destination:
                        return SkillResult(success=False, data="", error=f"Destination required for {action}.")
                    
                    dst_abs = os.path.abspath(destination)
                    treat_dst_as_dir = force_is_dir or is_wildcard or dst_abs.endswith(os.sep) or dst_abs.endswith("/")
                    
                    for f in target_files:
                        if action == "move":
                            res = self._move_file(f, dst_abs, treat_dst_as_dir)
                        else:
                            res = self._copy_file(f, dst_abs, treat_dst_as_dir)
                            
                        if res.success:
                            successes.append(res.data)
                        else:
                            errors.append(res.error)

                # Bulk delete logic
                elif action == "delete":
                    for f in target_files:
                        res = self._delete_file(f)
                        if res.success:
                            successes.append(res.data)
                        else:
                            errors.append(res.error)

                msg = ""
                if successes:
                    msg += f"Successfully processed {len(successes)} file(s).\n"
                if errors:
                    msg += f"Skipped {len(errors)} file(s) due to permissions or being in use. They were left in place.\n"
                    msg += "Sample skipped files: " + ", ".join(errors[:3])
                
                # We return success=True if at least some work was done, 
                # and we put the error info in 'data' so the brain doesn't treat it as a fatal failure.
                return SkillResult(success=True, data=msg)
            else:
                return SkillResult(success=False, data="", error=f"Unknown action: {action}")
        except Exception as e:
            log.error(f"File system error: {e}")
            return SkillResult(success=False, data="", error=str(e))

    def _list_dir(self, path: str, recursive: bool) -> SkillResult:
        if not os.path.exists(path):
            return SkillResult(success=False, data="", error=f"Path does not exist: {path}")
        
        if not os.path.isdir(path):
            return SkillResult(success=False, data="", error=f"Not a directory: {path}")

        details = []
        if recursive:
            for root, dirs, files in os.walk(path):
                rel_root = os.path.relpath(root, path)
                if rel_root == ".": rel_root = ""
                else: rel_root += "/"
                
                for d in dirs:
                    details.append(f"[DIR]  {rel_root}{d}/")
                for f in files:
                    size = os.path.getsize(os.path.join(root, f))
                    details.append(f"[FILE] {rel_root}{f} ({size})")
                
                if len(details) > 300: # Limit output
                    details.append("... [Output truncated due to size]")
                    break
        else:
            items = os.listdir(path)
            for item in items:
                item_path = os.path.join(path, item)
                is_dir = os.path.isdir(item_path)
                size = os.path.getsize(item_path) if not is_dir else "DIR"
                details.append(f"{'[DIR] ' if is_dir else '[FILE]'} {item} ({size})")
        
        return SkillResult(success=True, data="\n".join(details) or "Directory is empty.")

    def _search(self, path: str, query: str) -> SkillResult:
        import fnmatch
        if not os.path.exists(path):
            return SkillResult(success=False, data="", error=f"Search path does not exist: {path}")

        matches = []
        for root, dirs, files in os.walk(path):
            for name in files + dirs:
                if fnmatch.fnmatch(name.lower(), query.lower()):
                    full_p = os.path.join(root, name)
                    rel_p = os.path.relpath(full_p, path)
                    is_dir = os.path.isdir(full_p)
                    matches.append(f"{'[DIR] ' if is_dir else '[FILE]'} {rel_p}")
            
            if len(matches) > 100:
                matches.append("... [Too many matches, please refine query]")
                break
        
        return SkillResult(success=True, data="\n".join(matches) or f"No files found matching '{query}' in {path}")

    def _read_file(self, path: str) -> SkillResult:
        if not os.path.exists(path):
            return SkillResult(success=False, data="", error=f"File not found: {path}")
        
        if os.path.isdir(path):
            return SkillResult(success=False, data="", error="Cannot read a directory as a file.")

        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            data = f.read()
        
        return SkillResult(success=True, data=data)

    def _write_file(self, path: str, content: str, create_backup: bool) -> SkillResult:
        if os.path.exists(path) and create_backup:
            self._create_backup(path)
        
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        
        return SkillResult(success=True, data=f"Successfully written to {path}")

    def _move_file(self, src: str, dst: str, treat_dst_as_dir: bool = False) -> SkillResult:
        if not os.path.exists(src):
            return SkillResult(success=False, data="", error=f"Source not found: {src}")
        
        try:
            # If destination is explicitly a directory, or target is a directory
            if treat_dst_as_dir or os.path.isdir(dst):
                # Ensure the destination directory exists first
                os.makedirs(dst, exist_ok=True)
                # Appending the filename to the newly created/existing directory
                dst = os.path.join(dst, os.path.basename(src))

            # Handle Collision: If destination exists, find a unique name
            if os.path.exists(dst) and src != dst:
                base, ext = os.path.splitext(dst)
                counter = 1
                while os.path.exists(f"{base}_{counter}{ext}"):
                    counter += 1
                dst = f"{base}_{counter}{ext}"
                log.info(f"Collision detected. Renaming destination to: {dst}")

            # Ensure parent directory exists (if we didn't already make it)
            dst_dir = os.path.dirname(dst)
            if dst_dir and not os.path.exists(dst_dir):
                os.makedirs(dst_dir, exist_ok=True)

            import shutil
            shutil.move(src, dst)
            return SkillResult(success=True, data=f"Moved '{os.path.basename(src)}' to '{dst}'")
        except (PermissionError, OSError) as e:
            # Handle specific Windows/File errors gracefully
            err_str = str(e)
            if "Permission denied" in err_str or "being used by another process" in err_str:
                log.warning(f"Skipping {os.path.basename(src)}: {err_str}")
                return SkillResult(success=False, data="", error=os.path.basename(src))
            
            log.error(f"Move failed: {e}")
            return SkillResult(success=False, data="", error=f"Move failed: {str(e)}")
        except Exception as e:
            log.error(f"Move failed: {e}")
            return SkillResult(success=False, data="", error=f"Move failed: {str(e)}")

    def _copy_file(self, src: str, dst: str, treat_dst_as_dir: bool = False) -> SkillResult:
        if not os.path.exists(src):
            return SkillResult(success=False, data="", error=f"Source not found: {src}")
        
        try:
            if treat_dst_as_dir or os.path.isdir(dst):
                os.makedirs(dst, exist_ok=True)
                dst = os.path.join(dst, os.path.basename(src))

            if os.path.exists(dst) and src != dst:
                base, ext = os.path.splitext(dst)
                counter = 1
                while os.path.exists(f"{base}_{counter}{ext}"):
                    counter += 1
                dst = f"{base}_{counter}{ext}"

            dst_dir = os.path.dirname(dst)
            if dst_dir and not os.path.exists(dst_dir):
                os.makedirs(dst_dir, exist_ok=True)

            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            return SkillResult(success=True, data=f"Copied '{os.path.basename(src)}' to '{dst}'")
        except Exception as e:
            log.error(f"Copy failed: {e}")
            return SkillResult(success=False, data="", error=f"Copy failed: {str(e)}")
    def _delete_file(self, path: str) -> SkillResult:
        if not os.path.exists(path):
            return SkillResult(success=False, data="", error=f"Target not found: {path}")
        
        if not os.path.exists(self.trash_dir):
            os.makedirs(self.trash_dir)
            
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        name = os.path.basename(path)
        trash_path = os.path.join(self.trash_dir, f"{name}_{timestamp}")
        
        try:
            shutil.move(path, trash_path)
            return SkillResult(success=True, data=f"Moved to trash: {path}")
        except Exception as e:
            err_str = str(e)
            if "Permission denied" in err_str or "being used by another process" in err_str:
                log.warning(f"Skipping deletion of {os.path.basename(path)}: {err_str}")
                return SkillResult(success=False, data="", error=os.path.basename(path))
            raise e

    def _mkdir(self, path: str) -> SkillResult:
        os.makedirs(path, exist_ok=True)
        return SkillResult(success=True, data=f"Created directory: {path}")

    def _smart_organize(self, path: str, recursive: bool) -> SkillResult:
        """Categorize and move all files in a directory into specialized subfolders."""
        if not os.path.isdir(path):
            return SkillResult(success=False, data="", error=f"Target is not a directory: {path}")

        mappings = {
            "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp", ".tiff", ".ico"],
            "Videos": [".mp4", ".mkv", ".flv", ".mov", ".avi", ".wmv", ".webm", ".m4v"],
            "Documents": [".pdf", ".docx", ".doc", ".txt", ".xlsx", ".csv", ".pptx", ".ppt", ".epub", ".rtf"],
            "Audio": [".mp3", ".wav", ".aac", ".flac", ".ogg", ".m4a", ".wma"],
            "Archives": [".zip", ".rar", ".7z", ".tar", ".gz", ".iso"],
            "Code": [".py", ".js", ".ts", ".html", ".css", ".json", ".c", ".cpp", ".java", ".go"]
        }

        success_count = 0
        error_count = 0
        
        # Collect all files to move
        files_to_process = []
        if recursive:
            for root, _, files in os.walk(path):
                # Don't organize files already in one of our target category folders
                if os.path.basename(root) in mappings.keys(): continue
                for f in files:
                    files_to_process.append(os.path.join(root, f))
        else:
            for f in os.listdir(path):
                f_path = os.path.join(path, f)
                if os.path.isfile(f_path):
                    files_to_process.append(f_path)

        for f_path in files_to_process:
            ext = os.path.splitext(f_path)[1].lower()
            target_category = "Miscellaneous"
            for category, extensions in mappings.items():
                if ext in extensions:
                    target_category = category
                    break
            
            # Skip if file is already in the right place
            if os.path.basename(os.path.dirname(f_path)) == target_category:
                continue

            target_dir = os.path.join(path, target_category)
            res = self._move_file(f_path, target_dir, treat_dst_as_dir=True)
            if res.success:
                success_count += 1
            else:
                error_count += 1

        return SkillResult(
            success=True, 
            data=f"Smart Organization Complete. Moved {success_count} files into categories (Images, Videos, Docs, etc.). Errors: {error_count}"
        )

    def _create_backup(self, path: str):
        if not os.path.exists(path): return
        
        timestamp = datetime.datetime.now().strftime("%Y%m%d")
        base, ext = os.path.splitext(path)
        backup_path = f"{base}_JARVIS_backup_{timestamp}{ext}"
        
        try:
            shutil.copy2(path, backup_path)
            log.info(f"Created backup: {backup_path}")
        except Exception as e:
            log.error(f"Backup failed: {e}")

    async def _open_file(self, path: str) -> SkillResult:
        """Open a file with its default Windows application using os.startfile."""
        if not os.path.exists(path):
            return SkillResult(success=False, data="", error=f"File not found: {path}")

        try:
            import asyncio
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, lambda: os.startfile(path))
            return SkillResult(success=True, data=f"Opened '{os.path.basename(path)}' with its default application.")
        except OSError as e:
            return SkillResult(success=False, data="", error=f"OS could not open '{path}': {e}")
        except Exception as e:
            return SkillResult(success=False, data="", error=f"Failed to open file: {e}")

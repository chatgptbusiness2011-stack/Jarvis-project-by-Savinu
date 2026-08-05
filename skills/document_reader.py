"""
JARVIS Agent — Document Reader Skill
Extracts text and data from PDFs and Excel files.
"""

import os
import pandas as pd
from pypdf import PdfReader
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger

log = get_logger(__name__)

class DocumentReaderSkill(BaseSkill):
    def __init__(self):
        pass

    @property
    def name(self) -> str:
        return "document_skills"

    @property
    def description(self) -> str:
        return (
            "Extract content from documents like PDFs and Excel spreadsheets. "
            "Use this to read tax documents, financial reports, or any structured data files."
        )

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
                            "enum": ["read_pdf", "read_excel", "read_csv", "read_image"],
                            "description": "The extraction action to perform. Use 'read_image' to analyze image contents."
                        },
                        "path": {
                            "type": "string",
                            "description": "Path to the document file."
                        },
                        "pages": {
                            "type": "string",
                            "description": "For PDF: comma-separated list of pages (e.g. '0,1,5') or 'all'. Default is 'all'."
                        },
                        "sheet_name": {
                            "type": "string",
                            "description": "For Excel: name of the sheet to read. Default is first sheet."
                        }
                    },
                    "required": ["action", "path"]
                }
            }
        }

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        action = kwargs.get("action")
        path = kwargs.get("path")
        
        # Resolve path
        path = path.replace("%USERPROFILE%", os.path.expanduser("~"))
        if path.startswith("~"):
            path = os.path.expanduser(path)
        path = os.path.abspath(path)

        if not os.path.exists(path):
            return SkillResult(success=False, data="", error=f"File not found: {path}")

        try:
            if action == "read_pdf":
                return self._read_pdf(path, kwargs.get("pages", "all"))
            elif action == "read_excel":
                return self._read_excel(path, kwargs.get("sheet_name"))
            elif action == "read_csv":
                return self._read_csv(path)
            elif action == "read_image":
                return await self._read_image(path)
            else:
                return SkillResult(success=False, data="", error=f"Unknown action: {action}")
        except Exception as e:
            log.error(f"Document Reader error: {e}")
            return SkillResult(success=False, data="", error=str(e))

    def _read_csv(self, path: str) -> SkillResult:
        df = pd.read_csv(path)
        return SkillResult(success=True, data=df.to_csv(index=False))

    def _read_pdf(self, path: str, pages_str: str) -> SkillResult:
        reader = PdfReader(path)
        text = ""
        
        total_pages = len(reader.pages)
        if pages_str == "all":
            target_pages = range(total_pages)
        else:
            try:
                target_pages = [int(p.strip()) for p in pages_str.split(",") if p.strip().isdigit()]
            except:
                target_pages = range(total_pages)

        for i in target_pages:
            if 0 <= i < total_pages:
                page_text = reader.pages[i].extract_text()
                text += f"--- Page {i} ---\n{page_text}\n\n"

        return SkillResult(success=True, data=text or "No text could be extracted from this PDF.")

    def _read_excel(self, path: str, sheet_name: str) -> SkillResult:
        # Read Excel using pandas
        df = pd.read_excel(path, sheet_name=sheet_name if sheet_name else 0)
        # Convert to string (JSON or CSV style for the brain)
        csv_data = df.to_csv(index=False)
        return SkillResult(success=True, data=csv_data)

    async def _read_image(self, path: str) -> SkillResult:
        from utils.vision import vision_service
        analysis = await vision_service.analyze_image(path, "Describe this image in detail.")
        return SkillResult(success=True, data=analysis)

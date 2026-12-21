"""从上传的文件里提取纯文本。"""

import io
from pathlib import Path

TEXT_SUFFIXES = {".md", ".markdown", ".txt"}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | {".pdf", ".docx"}


def _decode(data: bytes) -> str:
    """先按 UTF-8 解，失败再按 GB18030（兼容 Windows 上的中文 txt）。"""
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def extract_text(filename: str, data: bytes) -> str:
    """按扩展名分发解析器，返回纯文本。"""
    suffix = Path(filename).suffix.lower()

    if suffix in TEXT_SUFFIXES:
        return _decode(data)

    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("服务端未安装 pypdf，暂时无法解析 PDF") from exc
        reader = PdfReader(io.BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages)

    if suffix == ".docx":
        try:
            from docx import Document as DocxDocument
        except ImportError as exc:
            raise ValueError("服务端未安装 python-docx，暂时无法解析 Word") from exc
        doc = DocxDocument(io.BytesIO(data))
        return "\n".join(paragraph.text for paragraph in doc.paragraphs)

    raise ValueError(f"不支持 {suffix or '无后缀'} 格式")

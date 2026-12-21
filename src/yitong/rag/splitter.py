"""文本切片：按字数切，尽量在句号或换行处断开。"""


def split_text(text: str, size: int = 500, overlap: int = 50) -> list[str]:
    """把长文本切成带重叠的小块。

    overlap 让相邻块共享一段文字，避免关键信息正好被切断。
    """
    text = text.strip()
    if not text:
        return []

    chunks: list[str] = []
    start = 0
    length = len(text)

    while start < length:
        end = min(start + size, length)

        # 未到结尾时，尝试在句号或换行处收尾，避免半句话
        if end < length:
            window = text[start:end]
            cut = max(window.rfind("。"), window.rfind("\n"))
            if cut > size * 0.6:
                end = start + cut + 1

        chunks.append(text[start:end].strip())

        if end >= length:
            break
        start = max(end - overlap, start + 1)

    return [c for c in chunks if c]

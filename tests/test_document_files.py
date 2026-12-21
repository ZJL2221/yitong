"""文档导出与软删除：删除只隐藏记录，保留切片到下次重建。"""

from yitong.db.models import Document


def _make_doc(db, tmp_path, rel_path: str, content: bytes = b"hello") -> Document:
    file_path = tmp_path / rel_path.replace("/", "_")
    file_path.write_bytes(content)
    doc = Document(
        batch_id="test-batch",
        filename=file_path.name,
        rel_path=rel_path,
        stored_path=str(file_path),
        size=len(content),
        status="done",
        chunk_count=1,
    )
    db.add(doc)
    db.commit()
    return doc


def test_export_document(client_with_admin, tmp_path):
    client, db, admin = client_with_admin
    doc = _make_doc(db, tmp_path, "测试/简介.md", b"hello export")

    response = client.get(f"/admin/documents/{doc.id}/export")

    assert response.status_code == 200
    assert response.content == b"hello export"


def test_soft_delete_hides_document_but_keeps_row(client_with_admin, tmp_path):
    client, db, admin = client_with_admin
    doc = _make_doc(db, tmp_path, "测试/删除.md")
    doc_id = doc.id
    stored = doc.stored_path

    response = client.delete(f"/admin/documents/{doc_id}")

    assert response.status_code == 204
    db.expire_all()
    row = db.get(Document, doc_id)
    assert row is not None
    assert row.deleted_at is not None

    listed = client.get("/admin/documents").json()
    assert all(item["id"] != doc_id for item in listed["documents"])
    assert not __import__("pathlib").Path(stored).exists()

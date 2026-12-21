"""文档上传接口测试。后台向量化会调用 Ollama，这里替换成空函数。"""

import json

import pytest

from yitong.db.models import Document, RagSettings


@pytest.fixture
def upload_env(tmp_path, monkeypatch):
    """上传目录放到临时目录，并让后台任务不真正跑向量化。"""
    monkeypatch.setattr("yitong.config.settings.upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr("yitong.api.documents.process_batch", lambda ids: None)


def enable_rag(db):
    """新装环境默认关闭 RAG，上传相关用例先显式打开并给一个向量模型。"""
    db.add(RagSettings(id=1, enabled=True, embedding_model="test-embed"))
    db.commit()


def test_upload_creates_pending_document(client_with_admin, upload_env):
    client, db, user = client_with_admin
    enable_rag(db)

    response = client.post(
        "/admin/documents",
        files=[("files", ("校历.md", b"# hello", "text/markdown"))],
        data={"paths": json.dumps(["资料/校历.md"], ensure_ascii=False)},
    )

    assert response.status_code == 200, response.text
    assert response.json()["created"] == 1

    listed = client.get("/admin/documents").json()
    assert listed["total_done"] == 0
    assert listed["documents"][0]["rel_path"] == "资料/校历.md"
    assert listed["documents"][0]["status"] == "pending"
    assert listed["batch"]["total"] == 1


def test_unsupported_file_is_skipped(client_with_admin, upload_env):
    client, db, user = client_with_admin
    enable_rag(db)

    response = client.post(
        "/admin/documents",
        files=[("files", ("setup.exe", b"MZ", "application/octet-stream"))],
        data={"paths": json.dumps(["setup.exe"])},
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["created"] == 0
    assert data["skipped"][0]["reason"] == "不支持的文件类型"


def test_retry_resets_failed_document(client_with_admin, upload_env):
    client, db, user = client_with_admin
    enable_rag(db)
    doc = Document(
        batch_id="b1",
        filename="旧文件.md",
        rel_path="旧文件.md",
        stored_path="unused",
        status="failed",
        error="模型没启动",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    response = client.post(f"/admin/documents/{doc.id}/retry")

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "pending"
    assert response.json()["error"] is None


def test_normal_user_forbidden(client_with_user, upload_env):
    client, db, user = client_with_user

    assert client.get("/admin/documents").status_code == 403
    response = client.post(
        "/admin/documents",
        files=[("files", ("a.md", b"# hi", "text/markdown"))],
        data={"paths": json.dumps(["a.md"])},
    )
    assert response.status_code == 403

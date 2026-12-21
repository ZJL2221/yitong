"""对话附件接口测试：上传、列表、删除、越权；不跑真实向量化。"""

import pytest

import yitong.api.attachments as attachments_module


@pytest.fixture(autouse=True)
def stub_pipeline(monkeypatch, tmp_path):
    """上传目录换到临时目录，后台解析替换掉。"""
    monkeypatch.setattr("yitong.config.settings.upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(attachments_module, "process_attachment", lambda att_id: None)


def _create_session(client) -> int:
    return client.post("/sessions", json={"title": "附件测试"}).json()["id"]


def _upload(client, session_id: int, name: str = "课表.txt", content: str = "周一 高等数学"):
    return client.post(
        f"/sessions/{session_id}/attachments",
        files={"file": (name, content.encode("utf-8"), "text/plain")},
    )


def test_upload_and_list_attachment(client_with_user):
    client, db, user = client_with_user
    session_id = _create_session(client)

    response = _upload(client, session_id)

    assert response.status_code == 201
    data = response.json()
    assert data["filename"] == "课表.txt"
    assert data["status"] == "pending"
    assert data["tokens"] == 0

    listed = client.get(f"/sessions/{session_id}/attachments").json()
    assert [item["filename"] for item in listed] == ["课表.txt"]


def test_list_attachment_estimates_tokens(client_with_user, tmp_path):
    client, db, user = client_with_user
    session_id = _create_session(client)
    attachment_id = _upload(client, session_id).json()["id"]

    from yitong.db.models import Attachment

    att = db.get(Attachment, attachment_id)
    text_path = tmp_path / "parsed.txt"
    text_path.write_text("周一 高等数学\n周二 大学英语", encoding="utf-8")
    att.status = "done"
    att.text_path = str(text_path)
    db.commit()

    listed = client.get(f"/sessions/{session_id}/attachments").json()
    assert listed[0]["status"] == "done"
    assert listed[0]["tokens"] > 0


def test_unsupported_type_rejected(client_with_user):
    client, db, user = client_with_user
    session_id = _create_session(client)

    response = _upload(client, session_id, name="图片.png", content="not a document")

    assert response.status_code == 400
    assert client.get(f"/sessions/{session_id}/attachments").json() == []


def test_empty_file_rejected(client_with_user):
    client, db, user = client_with_user
    session_id = _create_session(client)

    response = _upload(client, session_id, content="")

    assert response.status_code == 400


def test_delete_attachment(client_with_user):
    client, db, user = client_with_user
    session_id = _create_session(client)
    attachment_id = _upload(client, session_id).json()["id"]

    response = client.delete(f"/sessions/{session_id}/attachments/{attachment_id}")

    assert response.status_code == 204
    assert client.get(f"/sessions/{session_id}/attachments").json() == []


def test_attachment_belongs_to_session(client_with_user):
    client, db, user = client_with_user
    first = _create_session(client)
    second = client.post("/sessions", json={"title": "另一个"}).json()["id"]
    attachment_id = _upload(client, first).json()["id"]

    response = client.delete(f"/sessions/{second}/attachments/{attachment_id}")

    assert response.status_code == 404
    assert len(client.get(f"/sessions/{first}/attachments").json()) == 1

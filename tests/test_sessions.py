"""会话接口测试：增删改查、置顶排序、越权访问、消息删除。"""

from yitong.db.models import Message


def _seed_exchanges(db, session_id: int) -> dict[str, Message]:
    """写入两轮问答，返回按内容索引的消息对象。"""
    rows = [
        Message(session_id=session_id, role="user", content="第一问"),
        Message(session_id=session_id, role="assistant", content="第一答"),
        Message(session_id=session_id, role="user", content="第二问"),
        Message(session_id=session_id, role="assistant", content="第二答"),
    ]
    db.add_all(rows)
    db.commit()
    for row in rows:
        db.refresh(row)
    return {row.content: row for row in rows}


def test_create_and_list_sessions(client_with_user):
    client, db, user = client_with_user

    created = client.post("/sessions", json={"title": "新生报到"})
    assert created.status_code == 201

    listed = client.get("/sessions")
    assert listed.status_code == 200
    titles = [s["title"] for s in listed.json()]
    assert titles == ["新生报到"]


def test_search_matches_message_content(client_with_user):
    """搜索不只匹配标题：正文命中的会话要能查出来，并带回命中的那句话。"""
    client, db, user = client_with_user

    target = client.post("/sessions", json={"title": "随便聊聊"}).json()
    client.post("/sessions", json={"title": "报到流程"})
    db.add(Message(session_id=target["id"], role="user", content="宿舍几点关门"))
    db.commit()

    hits = client.get("/sessions", params={"q": "宿舍几点"}).json()

    assert [item["title"] for item in hits] == ["随便聊聊"]
    assert "宿舍几点关门" in (hits[0]["match"] or "")

    # 标题命中的排在前面，且不需要正文说明
    by_title = client.get("/sessions", params={"q": "报到"}).json()
    assert by_title[0]["title"] == "报到流程"
    assert by_title[0]["match"] is None


def test_pin_makes_session_first(client_with_user):
    client, db, user = client_with_user

    old = client.post("/sessions", json={"title": "旧会话"}).json()
    client.post("/sessions", json={"title": "新会话"})

    client.patch(f"/sessions/{old['id']}", json={"is_pinned": True})

    listed = client.get("/sessions").json()
    assert listed[0]["title"] == "旧会话"
    assert listed[0]["is_pinned"] is True


def test_rename_session(client_with_user):
    client, db, user = client_with_user

    session = client.post("/sessions", json={"title": "旧标题"}).json()
    updated = client.patch(f"/sessions/{session['id']}", json={"title": "新标题"})

    assert updated.status_code == 200
    assert updated.json()["title"] == "新标题"


def test_delete_session(client_with_user):
    client, db, user = client_with_user

    session = client.post("/sessions", json={"title": "待删除"}).json()
    deleted = client.delete(f"/sessions/{session['id']}")

    assert deleted.status_code == 204
    assert client.get("/sessions").json() == []


def test_missing_session_returns_404(client_with_user):
    client, db, user = client_with_user

    assert client.patch("/sessions/999", json={"title": "x"}).status_code == 404
    assert client.get("/sessions/999/messages").status_code == 404
    assert client.delete("/sessions/999").status_code == 404


def test_delete_user_message_removes_its_answer(client_with_user):
    client, db, user = client_with_user
    session = client.post("/sessions", json={"title": "测试"}).json()
    rows = _seed_exchanges(db, session["id"])

    response = client.delete(f"/sessions/{session['id']}/messages/{rows['第一问'].id}")

    assert response.status_code == 204
    contents = [m["content"] for m in client.get(f"/sessions/{session['id']}/messages").json()]
    assert contents == ["第二问", "第二答"]


def test_delete_from_message_removes_rest(client_with_user):
    client, db, user = client_with_user
    session = client.post("/sessions", json={"title": "测试"}).json()
    rows = _seed_exchanges(db, session["id"])

    response = client.delete(
        f"/sessions/{session['id']}/messages/{rows['第二问'].id}?mode=from"
    )

    assert response.status_code == 204
    contents = [m["content"] for m in client.get(f"/sessions/{session['id']}/messages").json()]
    assert contents == ["第一问", "第一答"]


def test_delete_message_from_other_session_404(client_with_user):
    client, db, user = client_with_user
    session = client.post("/sessions", json={"title": "A"}).json()
    other = client.post("/sessions", json={"title": "B"}).json()
    rows = _seed_exchanges(db, other["id"])

    response = client.delete(f"/sessions/{session['id']}/messages/{rows['第一问'].id}")

    assert response.status_code == 404

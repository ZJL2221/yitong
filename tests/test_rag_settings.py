"""文档检索设置接口测试。"""


def test_default_settings(client_with_admin):
    client, db, user = client_with_admin

    response = client.get("/admin/rag-settings")

    assert response.status_code == 200
    data = response.json()
    # 对外发布：不预置模型、不开启检索、切片 600/80
    assert data["embedding_model"] == ""
    assert data["embedding_dim"] is None
    assert data["enabled"] is False
    assert data["chunk_size"] == 600
    assert data["chunk_overlap"] == 80
    assert data["hybrid_search"] is False
    assert data["rerank_base_url"] is None


def test_update_settings_persists(client_with_admin):
    client, db, user = client_with_admin

    updated = client.put(
        "/admin/rag-settings",
        json={
            "hybrid_search": True,
            "top_k": 8,
            "rerank_base_url": "http://127.0.0.1:8080",
        },
    )
    again = client.get("/admin/rag-settings")

    assert updated.status_code == 200
    assert again.json()["hybrid_search"] is True
    assert again.json()["top_k"] == 8
    assert again.json()["rerank_base_url"] == "http://127.0.0.1:8080"


def test_normal_user_forbidden(client_with_user):
    client, db, user = client_with_user

    assert client.get("/admin/rag-settings").status_code == 403


def test_no_reindex_needed_before_first_index(client_with_admin):
    """空库还没建索引时，选非 1024 维模型不应该要求先重建。"""
    from yitong.db.models import RagSettings, RetrievalModel

    client, db, user = client_with_admin
    model = RetrievalModel(kind="embedding", name="test-embed", provider="ollama", dim=768)
    db.add(model)
    db.flush()
    db.add(
        RagSettings(
            id=1,
            enabled=True,
            embedding_model_id=model.id,
            embedding_model=model.name,
        )
    )
    db.commit()

    data = client.get("/admin/rag-settings").json()

    assert data["embedding_dim"] == 768
    assert data["needs_reindex"] is False


def test_chunk_overlap_must_be_smaller_than_size(client_with_admin):
    client, db, user = client_with_admin

    response = client.put(
        "/admin/rag-settings", json={"chunk_size": 600, "chunk_overlap": 600}
    )

    assert response.status_code == 400
    assert "块重叠" in response.json()["detail"]


def test_chunk_change_marks_index_outdated_and_revert_clears_it(client_with_admin):
    """改成新参数提示重建；改回原值后不需要重建。"""
    from yitong.db.models import RagSettings

    client, db, user = client_with_admin
    db.add(
        RagSettings(
            id=1,
            embedding_model="bge-m3",
            chunk_size=500,
            chunk_overlap=50,
            index_signature="bge-m3|ollama|1024|500|50",
            index_dim=1024,
        )
    )
    db.commit()

    changed = client.put("/admin/rag-settings", json={"chunk_size": 800}).json()
    assert changed["needs_reindex"] is True

    reverted = client.put("/admin/rag-settings", json={"chunk_size": 500}).json()
    assert reverted["needs_reindex"] is False


def test_blank_model_dim_does_not_fake_need_reindex(client_with_admin):
    """向量模型维度留空时，首次建索引不能把后续文档判成「需要重建」。

    模型维度为空时，签名必须用真实探测到的维度；否则第一篇文档写入的签名
    与 read_runtime 用 index_dim 反算的结果不一致，整批上传只有第一篇成功。
    """
    from yitong.db.models import RagSettings, RetrievalModel
    from yitong.rag.pipeline import record_index_baseline
    from yitong.rag.settings import read_runtime

    client, db, user = client_with_admin
    model = RetrievalModel(kind="embedding", name="any-embed", provider="ollama", dim=None)
    db.add(model)
    db.commit()
    db.add(
        RagSettings(
            id=1,
            embedding_model_id=model.id,
            embedding_model="any-embed",
            chunk_size=600,
            chunk_overlap=80,
        )
    )
    db.commit()

    # 还没建过索引：不应该提示重建
    assert read_runtime(db).needs_reindex is False

    # 第一篇文档处理完成，按真实返回的 768 维写签名
    row = db.get(RagSettings, 1)
    record_index_baseline(row, read_runtime(db), 768)
    db.commit()

    runtime = read_runtime(db)
    assert runtime.needs_reindex is False
    assert runtime.index_dim == 768
    # 维度留空表示不校验返回值，签名用 index_dim 反算
    assert runtime.embedding.dim is None

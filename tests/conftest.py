"""共用测试夹具：临时数据库 + 伪造用户 + 一个默认模型。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from yitong.db.base import Base
from yitong.db.models import ModelCatalog, ModelProvider, User
from yitong.db.session import get_db
from yitong.main import app
from yitong.rate_limit import reset as reset_rate_limit
from yitong.security.dependencies import get_current_user


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    """每个测试从空的限流计数开始，避免不同测试共用一个 user_id。"""
    reset_rate_limit()
    yield
    reset_rate_limit()


def _build_client(tmp_path, role: str):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = TestingSessionLocal()

    user = User(email=f"{role}@example.com", password_hash="not-used", role=role)
    provider = ModelProvider(kind="ollama", preset="ollama", name="Ollama")
    db.add(user)
    db.add(provider)
    db.flush()
    db.add(
        ModelCatalog(
            provider_id=provider.id,
            model_name="test-model",
            is_default=True,
        )
    )
    db.commit()
    db.refresh(user)

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: user

    return TestClient(app), db, user


def _teardown(db):
    app.dependency_overrides.clear()
    db.close()


@pytest.fixture
def client_with_user(tmp_path):
    client, db, user = _build_client(tmp_path, "user")
    yield client, db, user
    _teardown(db)


@pytest.fixture
def client_with_admin(tmp_path):
    client, db, user = _build_client(tmp_path, "admin")
    yield client, db, user
    _teardown(db)


@pytest.fixture
def auth_client(tmp_path):
    """真实认证链路：不覆盖 get_current_user，注册和登录都走接口。"""
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'auth.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()

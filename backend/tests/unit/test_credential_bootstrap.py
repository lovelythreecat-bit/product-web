from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.admin.models import TextServiceConnection
from app.agents.media_connection import MediaConnectionRecord
from app.catalog.models import ParameterConfig
from app.config import Settings
from app.credentials import key_path, prepare_credentials
from app.payments.models import AlipayControl


@pytest.fixture
def engine(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "test.sqlite"))
    for model in (TextServiceConnection, MediaConnectionRecord, ParameterConfig, AlipayControl):
        model.__table__.create(engine)
    yield engine
    engine.dispose()


def test_concurrent_bootstrap_reuses_one_file(engine, tmp_path):
    def run(_):
        settings = Settings(storage_root=tmp_path / "uploads", text_service_encryption_key=None)
        prepare_credentials(settings, engine)
        assert not key_path(settings).is_relative_to(settings.storage_root)
        return settings.text_service_encryption_key.get_secret_value()

    with ThreadPoolExecutor(max_workers=4) as pool:
        keys = list(pool.map(run, range(8)))
    assert len(set(keys)) == 1
    assert len(list((tmp_path / ".feima-keys").iterdir())) == 1


def test_missing_or_wrong_master_never_replaces_existing_key(engine, tmp_path):
    raw = Fernet.generate_key()
    with Session(engine) as db, db.begin():
        db.add(AlipayControl(environment="sandbox", config_ciphertext=Fernet(raw).encrypt(b"old")))
    settings = Settings(storage_root=tmp_path / "uploads", text_service_encryption_key=None)
    with pytest.raises(RuntimeError, match="Restore"):
        prepare_credentials(settings, engine)
    assert not key_path(settings).exists()
    wrong = Settings(
        storage_root=settings.storage_root, text_service_encryption_key=Fernet.generate_key()
    )
    with pytest.raises(RuntimeError, match="does not match"):
        prepare_credentials(wrong, engine)
    assert not key_path(settings).exists()
    legacy = Settings(storage_root=settings.storage_root, text_service_encryption_key=raw)
    prepare_credentials(legacy, engine)
    prepare_credentials(settings, engine)
    assert settings.text_service_encryption_key == legacy.text_service_encryption_key
    with pytest.raises(RuntimeError, match="differs"):
        prepare_credentials(wrong, engine)
    assert key_path(settings).read_bytes() == raw


def test_live_payment_key_is_separate_and_missing_key_fails_closed(engine, tmp_path):
    from app.credentials import prepare_production_payment_key

    root = tmp_path / "storage"
    live = Settings(mode="production", test_only=False, storage_root=root)
    prepare_credentials(live, engine)
    merchant = key_path(live).with_name("production-alipay.key")
    assert merchant.read_bytes() != key_path(live).read_bytes()
    assert "_production_payment_key" not in live.model_dump()
    with Session(engine) as session, session.begin():
        session.add(
            AlipayControl(
                environment="production",
                config_ciphertext=Fernet(merchant.read_bytes()).encrypt(b"test"),
            )
        )
    merchant.rename(merchant.with_suffix(".backup"))
    mock = Settings(storage_root=root)
    prepare_credentials(mock, engine)
    assert mock._production_payment_key is None
    with pytest.raises(RuntimeError, match="production mode"):
        prepare_production_payment_key(mock, engine)
    with pytest.raises(RuntimeError, match="does not match"):
        prepare_credentials(live, engine)
    assert not merchant.exists()

"""File bootstrap shared by API, workers and merchant maintenance. No credential logging."""

import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import TextServiceConnection
from app.agents.media_connection import MediaConnectionRecord
from app.catalog.models import ParameterConfig
from app.payments.models import AlipayControl


def key_path(settings) -> Path:
    root = settings.storage_root
    if root is None:
        if settings.mode != "mock":
            raise RuntimeError("Configure persistent storage before starting services")
        parent = Path(__file__).resolve().parents[1] / ".local-data"
    else:
        parent = root.resolve().parent
    return parent / ".feima-keys" / (settings.mode + ".key")


def _publish(path, value):
    # Never expose a partial file or replace a concurrent first writer's key.
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        out.write(value)
    try:
        if os.name == "nt":
            # Windows rename refuses to overwrite an existing file, even without hard links.
            os.rename(temp, path)
        else:
            os.link(temp, path)
    except FileExistsError:
        pass
    finally:
        temp.unlink(missing_ok=True)


def _check_samples(session, key, *, production=False):
    for column in (
        TextServiceConnection.key_ciphertext,
        MediaConnectionRecord.key_ciphertext,
        ParameterConfig.assist_key_ciphertext,
    ):
        value = session.scalar(select(column).where(column.is_not(None)).limit(1))
        _check_value(value, key)
    if not production:
        _check_value(_merchant_sample(session, "sandbox"), key)


def _merchant_sample(session, environment):
    return session.scalar(
        select(AlipayControl.config_ciphertext).where(AlipayControl.environment == environment)
    )


def _check_value(value, key):
    if value is not None:
        if key is None:
            raise RuntimeError("Encrypted data exists. Restore the original master key.")
        try:
            Fernet(key).decrypt(value)
        except InvalidToken:
            raise RuntimeError("Master key does not match stored credentials") from None


def _read_key(path):
    mode = path.lstat().st_mode
    if not stat.S_ISREG(mode) or (os.name == "posix" and mode & 0o077):
        raise RuntimeError("Restrict access to the master key file")
    raw = path.read_bytes().strip()
    Fernet(raw)
    return raw


def prepare_production_payment_key(settings, engine):
    """Isolate the live merchant while the existing site still runs in mock mode."""
    if settings.mode != "production" or settings.test_only:
        raise RuntimeError("Production payment credentials require production mode")
    path = key_path(settings).with_name("production-alipay.key")
    if path.parent.is_symlink() or (os.name == "posix" and path.parent.stat().st_mode & 0o077):
        raise RuntimeError("Restrict access to the master key directory")
    with Session(engine) as session:
        value = _merchant_sample(session, "production")
    if not path.exists() and not path.is_symlink():
        if value is not None:
            # Existing 0041 deployments may still use the original service key.
            old = settings.text_service_encryption_key
            _check_value(value, old.get_secret_value().encode("ascii") if old else None)
            settings._production_payment_key = old
            return
        _publish(path, Fernet.generate_key())
    raw = _read_key(path)
    _check_value(value, raw)
    settings._production_payment_key = SecretStr(raw.decode("ascii"))


def prepare_credentials(settings, engine):
    if engine is None:
        return
    path = key_path(settings)
    directory = path.parent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or (os.name == "posix" and directory.stat().st_mode & 0o077):
        raise RuntimeError("Restrict access to the master key directory")
    if path.is_symlink():
        raise RuntimeError("Master key must be a regular file")
    # One-time compatibility with installations that already have encrypted connections.
    old = settings.text_service_encryption_key
    legacy = old.get_secret_value().encode("ascii") if old is not None else None
    if not path.exists():
        if legacy is not None:
            Fernet(legacy)
        with Session(engine) as session:
            _check_samples(session, legacy, production=settings.mode == "production")
        _publish(path, legacy if legacy is not None else Fernet.generate_key())
    raw = _read_key(path)
    if legacy is not None and legacy != raw:
        raise RuntimeError("Existing master key differs from the legacy setting")
    with Session(engine) as session:
        _check_samples(session, raw, production=settings.mode == "production")
    settings.text_service_encryption_key = SecretStr(raw.decode("ascii"))
    if settings.mode == "production":
        prepare_production_payment_key(settings, engine)

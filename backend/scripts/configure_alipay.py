"""Import one protected JSON profile on stdin. Never print input or credential values."""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import load_runtime_settings
from app.credentials import prepare_credentials
from app.db import create_db_engine, database_schema_current
from app.payments.configuration import save_profile
from app.payments.schemas import AlipayConfig


def parse_profile(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid profile")
    data = data.copy()
    for name in ("private_key", "alipay_public_key"):
        field = name + "_file"
        if field in data:
            path = Path(data.pop(field))
            if name in data or not path.is_absolute() or not path.is_file():
                raise ValueError("Check key files")
            data[name] = path.read_text(encoding="ascii")
    return AlipayConfig.model_validate(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "staging", "production"), required=True)
    parser.add_argument("--expected-version", type=int, required=True)
    args = parser.parse_args()
    settings = load_runtime_settings()
    engine = create_db_engine(settings)
    if engine is None or args.mode != settings.mode:
        raise SystemExit("Check the target database and mode")
    try:
        profile = parse_profile(json.load(sys.stdin))
        with engine.connect() as conn:
            if not database_schema_current(conn):
                raise SystemExit("Migrate the database first")
        prepare_credentials(settings, engine)
        with Session(engine) as session, session.begin():
            version = save_profile(session, settings, profile, args.expected_version)
    except Exception:
        raise SystemExit(
            "Import failed. Check profile, keys, origin, migration, version, "
            "disabled checkout and pending orders."
        ) from None
    finally:
        engine.dispose()
    print("Merchant saved. Checkout remains closed.", args.mode, version)


if __name__ == "__main__":
    main()

"""Apply the approved launch tariff once, with an explicit mode and version guard."""

import argparse
from uuid import UUID

from sqlalchemy.orm import Session

from app.catalog.parameters import ParameterConfigUpdate, read_parameters, update_parameters
from app.config import load_runtime_settings
from app.db import create_db_engine, database_schema_current

PRICES = dict(
    text_price=5, image_price=15, video_price=120,
    video_price_10s=230, video_price_15s=330, video_price_30s=600,
)


def apply(session, settings, expected_version):
    current = read_parameters(session, settings.mode, write=True)
    if all(getattr(current, k) == v for k, v in PRICES.items()):
        return current
    dto = ParameterConfigUpdate(expected_version=expected_version, **PRICES)
    return update_parameters(session, settings.mode, dto, actor_id=None, settings=settings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["mock", "staging", "production"], required=True)
    parser.add_argument("--expected-version", required=True, type=UUID)
    args = parser.parse_args()
    settings = load_runtime_settings()
    engine = create_db_engine(settings)
    if engine is None or settings.mode != args.mode:
        raise SystemExit("Check the target database and mode")
    with Session(engine) as session, session.begin():
        if not database_schema_current(session.connection()):
            raise SystemExit("Migrate the database first")
        result = apply(session, settings, args.expected_version)
        if not all(getattr(result, k) == v for k, v in PRICES.items()):
            raise RuntimeError("Unexpected prices")
    print("Committed", args.mode, PRICES)


if __name__ == "__main__":
    main()

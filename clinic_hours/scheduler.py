"""Can run as its own persistent worker or alongside a local Streamlit server."""

import logging
import time

from sqlalchemy.exc import SQLAlchemyError

from . import db, invoicing


def run():
    engine = db.connect()
    while True:
        try:
            with engine.begin() as conn:
                count = invoicing.sync(conn)
            if count:
                logging.info("Prepared %d new draft(s)", count)
        except SQLAlchemyError:
            logging.warning("Invoice check failed. Retrying in five minutes.")
            time.sleep(300)
        else:
            time.sleep(3600)


if __name__ == "__main__":
    run()

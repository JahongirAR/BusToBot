import logging

from BotService import _handle_message
from BusBot import run_bot
from GtfsFeed import GTFSFeed


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_bot()

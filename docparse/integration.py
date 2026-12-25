"""Manage the two optional Linux relay registrations as one operation."""

import argparse

from . import bridge, registration


def configure(action):
    installed = registration.register("status") == "Installed"
    bridge.install("status")  # Validate both before changing either.
    if action == "install":
        registration.register("install")
        try:
            bridge.install()
        except (OSError, ValueError):
            if not installed:
                registration.register("remove")
            raise
    else:
        bridge.install("remove")
        registration.register("remove")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "remove"])
    try:
        configure(parser.parse_args().action)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

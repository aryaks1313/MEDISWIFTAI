"""Populate the isolated local demo database without starting the server."""

from backend.demo import configure_demo, seed_demo


def main():
    configure_demo()
    from backend import models
    from backend.migrate import initialize_database

    initialize_database()
    seed_demo()
    print("Local demo accounts and catalogue are ready.")


if __name__ == "__main__":
    main()

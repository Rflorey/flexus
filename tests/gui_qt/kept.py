"""What the app keeps in its settings file, read as the file holds it."""

import configparser


def on_disk(settings):
    """The appearance/ keys of ``settings``, an ini file's, as the file holds them once what
    it was given is written out, read by Python, not by Qt, which shares what it read among
    the QSettings of a file: by key, each value as written, "true" say."""
    settings.sync()
    file = configparser.RawConfigParser()
    file.optionxform = str  # its keys as written
    file.read(settings.fileName(), encoding="utf-8")
    held = file["appearance"] if file.has_section("appearance") else {}
    return {f"appearance/{key}": value for key, value in held.items()}

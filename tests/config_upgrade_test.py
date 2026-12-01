import configparser
import pathlib
import shutil

import pytest

from bot.config_upgrade import LAYOUT_MARKER, needs_upgrade, upgrade  # type: ignore
from bot.configuration import ConfigWrapper  # type: ignore

SOURCES = ["tests/resources/telegram.conf", "tests/resources/telegram_minimal.conf", "tests/resources/telegram_secrets.conf", "scripts/base_install_template"]


def _settings(path):
    conf = configparser.ConfigParser(allow_no_value=True, inline_comment_prefixes=(";", "#"), interpolation=None)
    conf.read(path, encoding="utf-8")
    return {sec: dict(conf.items(sec, raw=True)) for sec in conf.sections()}


@pytest.mark.parametrize("source", SOURCES)
@pytest.mark.parametrize("lang", ["en", "uk"])
def test_upgrade_keeps_settings(tmp_path, source, lang):
    src = pathlib.Path(source)
    for extra in src.parent.glob("secrets*.conf"):
        shutil.copy(extra, tmp_path / extra.name)
    conf = tmp_path / "telegram.conf"
    shutil.copy(src, conf)
    before = _settings(conf)
    errors_before = ConfigWrapper(conf.as_posix()).configuration_errors

    result = upgrade(conf, lang=lang)

    assert result is not None and result.backup.read_text(encoding="utf-8") == src.read_text(encoding="utf-8")
    assert LAYOUT_MARKER in conf.read_text(encoding="utf-8")
    assert _settings(conf) == before
    assert ConfigWrapper(conf.as_posix()).configuration_errors == errors_before
    assert not needs_upgrade(conf)
    assert upgrade(conf, lang=lang) is None
    # the user's own lines are all still there, in order
    new_lines = iter(conf.read_text(encoding="utf-8").splitlines())
    assert all(any(line == new for new in new_lines) for line in src.read_text(encoding="utf-8").splitlines() if line.strip())
    # running again adds nothing
    before_force = conf.read_text(encoding="utf-8")
    upgrade(conf, lang=lang, force=True)
    assert conf.read_text(encoding="utf-8").splitlines()[7:] == before_force.splitlines()[7:]

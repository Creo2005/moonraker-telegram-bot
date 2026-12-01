"""One-time upgrade of telegram.conf to the full option list.

The old file is kept as a timestamped backup next to it. The new file contains every option the bot
understands (taken from CONFIG.md / CONFIG.uk.md in the repository root): options the user had set are
carried over with their values, everything else stays commented out with its default and description,
so new options of the fork are visible right in the config.

Run by the bot once at start (files that already have the LAYOUT_MARKER are left alone), or by hand:
    python3 bot/config_upgrade.py -c ~/printer_data/config/telegram.conf [--lang uk] [--force]
"""

import argparse
import configparser
from dataclasses import dataclass, field
import datetime
import os
import pathlib
import re
import shutil
import sys
from typing import Dict, List, Optional, Tuple

LAYOUT_MARKER = "# layout: full-v1"
REFERENCE_URL = "https://github.com/Creo2005/moonraker-telegram-bot/blob/master/{}"
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

_SECTION_RE = re.compile(r"^#?\[([^\]]+)\]\s*$")
_OPTION_RE = re.compile(r"^#?([a-z_][a-z0-9_]*):(.*)$")

_HEADER = {
    "en": [
        "# moonraker-telegram-bot (Creo2005 fork) configuration",
        LAYOUT_MARKER,
        "# This file lists every option the bot understands. Options you had set were carried over from",
        "# {backup}.",
        "# Lines starting with # are options left at their default: remove the # to change one.",
        "# new! marks options added in the fork, changed! marks options that work differently from the original bot.",
        "# Full reference: {url}",
    ],
    "uk": [
        "# Конфігурація moonraker-telegram-bot (форк Creo2005)",
        LAYOUT_MARKER,
        "# У файлі є всі параметри, які розуміє бот. Ваші налаштування перенесено з",
        "# {backup}.",
        "# Рядки з # на початку — параметри зі значенням за замовчуванням: приберіть #, щоб змінити.",
        "# new! — параметр додано у форку, changed! — працює інакше, ніж в оригінальному боті.",
        "# Повний опис: {url}",
    ],
}
_KEPT_COMMENT = {
    "en": "#   kept from your previous config: not a known option of this section",
    "uk": "#   перенесено з попереднього конфігу: такого параметра в цій секції бот не знає",
}


@dataclass
class TemplateSection:
    name: str
    lines: List[str] = field(default_factory=list)  # template lines without the section header


@dataclass
class UpgradeResult:
    backup: pathlib.Path
    carried: List[str]  # "section.option" the user had set
    new_options: List[str]  # options of the fork the user did not have yet
    unknown: List[str]  # user options the bot does not know, kept as they were


def parse_template(md_path: pathlib.Path) -> List[TemplateSection]:
    sections: List[TemplateSection] = []
    in_block = False
    for line in md_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            in_block = line.strip() == "```ini" if not in_block else False
            continue
        if not in_block:
            continue
        match = _SECTION_RE.match(line)
        if match:
            sections.append(TemplateSection(match.group(1).strip()))
        elif sections:
            sections[-1].lines.append(line)
    return sections


def _new_options(md_path: pathlib.Path) -> Dict[Tuple[str, str], bool]:
    """(section, option) pairs whose description starts with new!"""
    result: Dict[Tuple[str, str], bool] = {}
    for sec in parse_template(md_path):
        pending: List[str] = []
        for line in sec.lines:
            match = _OPTION_RE.match(line)
            if match:
                pending.append(match.group(1))
            elif line.startswith("#   ") or line.startswith("#  "):
                if pending and line.lstrip("# ").startswith("new!"):
                    for opt in pending:
                        result[(sec.name, opt)] = True
                pending = []
            else:
                pending = []
    return result


def _format_option(name: str, value: Optional[str]) -> str:
    if value is None:
        return name
    lines = value.split("\n")
    out = f"{name}: {lines[0]}".rstrip()
    for extra in lines[1:]:
        out += "\n    " + extra
    return out


def _read_user_config(path: pathlib.Path) -> configparser.ConfigParser:
    # Same settings as configuration.ConfigWrapper, without following [include] sections:
    # the included files are not rewritten.
    config = configparser.ConfigParser(allow_no_value=True, inline_comment_prefixes=(";", "#"), interpolation=None)
    config.read(path, encoding="utf-8")
    return config


def build(user: configparser.ConfigParser, template: List[TemplateSection], header: List[str], kept_comment: str) -> Tuple[str, List[str], List[str]]:
    out: List[str] = list(header)
    carried: List[str] = []
    unknown: List[str] = []
    template_names = {sec.name for sec in template}

    for sec in template:
        has_section = user.has_section(sec.name)
        out.append("")
        out.append(f"[{sec.name}]" if has_section else f"#[{sec.name}]")
        known: List[str] = []
        for line in sec.lines:
            match = _OPTION_RE.match(line)
            if not match:
                out.append(line)
                continue
            opt = match.group(1)
            known.append(opt)
            if has_section and user.has_option(sec.name, opt):
                out.append(_format_option(opt, user.get(sec.name, opt, raw=True)))
                carried.append(f"{sec.name}.{opt}")
            else:
                default = match.group(2).strip()
                out.append(f"#{opt}: {default}".rstrip())
        if has_section:
            for opt in user.options(sec.name):
                if opt not in known:
                    out.append(_format_option(opt, user.get(sec.name, opt, raw=True)))
                    out.append(kept_comment)
                    unknown.append(f"{sec.name}.{opt}")

    for name in user.sections():
        if name in template_names:
            continue
        out.append("")
        out.append(f"[{name}]")
        for opt in user.options(name):
            out.append(_format_option(opt, user.get(name, opt, raw=True)))
            if not name.startswith("include"):
                unknown.append(f"{name}.{opt}")

    while out and out[-1] == "":
        out.pop()
    # strip the blank line that ends each template block before the next section
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)) + "\n"
    return text, carried, unknown


def _same_settings(old: configparser.ConfigParser, new: configparser.ConfigParser) -> bool:
    if set(old.sections()) != set(new.sections()):
        return False
    for sec in old.sections():
        if dict(old.items(sec, raw=True)) != dict(new.items(sec, raw=True)):
            return False
    return True


def needs_upgrade(path: pathlib.Path) -> bool:
    try:
        with open(path, encoding="utf-8") as file:
            head = [next(file, "") for _ in range(10)]
    except OSError:
        return False
    return not any(line.strip() == LAYOUT_MARKER for line in head)


def upgrade(path: pathlib.Path, lang: str = "en", force: bool = False) -> Optional[UpgradeResult]:
    """Rewrite telegram.conf in the full layout. Returns None if nothing was done."""
    path = pathlib.Path(path).expanduser()
    if not path.is_file() or (not force and not needs_upgrade(path)):
        return None
    md_name = "CONFIG.uk.md" if lang == "uk" else "CONFIG.md"
    md_path = REPO_ROOT / md_name
    template = parse_template(md_path)
    if not template:
        raise RuntimeError(f"no option list found in {md_path}")

    user = _read_user_config(path)
    backup = path.with_name(f"{path.name}.bak-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}")
    header = [line.format(backup=backup.name, url=REFERENCE_URL.format(md_name)) for line in _HEADER[lang]]
    text, carried, unknown = build(user, template, header, _KEPT_COMMENT[lang])

    check = configparser.ConfigParser(allow_no_value=True, inline_comment_prefixes=(";", "#"), interpolation=None)
    check.read_string(text)
    if not _same_settings(user, check):
        raise RuntimeError("generated config does not match the current settings, left unchanged")

    shutil.copy2(path, backup)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    shutil.copymode(path, tmp)
    os.replace(tmp, path)

    new_flags = _new_options(md_path)
    new_options = [f"{sec}.{opt}" for (sec, opt) in new_flags if f"{sec}.{opt}" not in carried]
    return UpgradeResult(backup=backup, carried=carried, new_options=new_options, unknown=unknown)


def main() -> int:
    parser = argparse.ArgumentParser(description="Rewrite telegram.conf with every option listed, keeping your settings")
    parser.add_argument("-c", "--configfile", default="~/printer_data/config/telegram.conf")
    parser.add_argument("--lang", choices=("en", "uk"), default="en", help="language of the option descriptions")
    parser.add_argument("--force", action="store_true", help="rewrite even if the file already has the full layout")
    args = parser.parse_args()
    result = upgrade(pathlib.Path(args.configfile), lang=args.lang, force=args.force)
    if result is None:
        print("Nothing to do: the file already has the full layout (use --force to rewrite it again).")
        return 0
    print(f"Backup: {result.backup}")
    print(f"Carried over ({len(result.carried)}): {', '.join(result.carried) or '-'}")
    print(f"New options, using defaults ({len(result.new_options)}): {', '.join(result.new_options) or '-'}")
    if result.unknown:
        print(f"Kept but not known to the bot: {', '.join(result.unknown)}")
    print("Restart the bot to apply: sudo systemctl restart moonraker-telegram-bot")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""One-time upgrade of telegram.conf so that it lists every option the bot understands.

The user's file is kept as it is, comments and order included: the bot only adds to it. Options the user set get
their description from CONFIG.md / CONFIG.uk.md below them, options the user doesn't have are added commented out,
with their defaults and descriptions, at the end of their section, and sections the user doesn't have are added
commented out at the end of the file. The old file is kept next to it as a timestamped backup.

Files written by the first version of this upgrade (layout full-v1) were rebuilt from scratch and lost the user's
comments. They are repaired: the comments and layout are taken from the backup that version made, the settings from
the current file.

Run by the bot once at start, or by hand:
    python3 bot/config_upgrade.py -c ~/printer_data/config/telegram.conf [--lang uk]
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
from typing import Dict, List, Optional, Set, Tuple

LAYOUT_MARKER = "# layout: full-v2"
_OLD_MARKER = "# layout: full-v1"
REFERENCE_URL = "https://github.com/Creo2005/moonraker-telegram-bot/blob/master/{}"
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

_SECTION_RE = re.compile(r"^#?\[([^\]]+)\]\s*$")
_TEMPLATE_OPTION_RE = re.compile(r"^#?([a-z_][a-z0-9_]*):(.*)$")
_USER_SECTION_RE = re.compile(r"^\[([^\]]+)\]")
_COMMENTED_SECTION_RE = re.compile(r"^#\[([^\]]+)\]\s*$")
_USER_OPTION_RE = re.compile(r"^([^\s#;\[][^:=]*?)\s*(?:[:=]|$)")
_COMMENTED_OPTION_RE = re.compile(r"^[#;]\s*([a-z_][a-z0-9_]*)\s*[:=]")
_INLINE_COMMENT_RE = re.compile(r"\s[#;].*$")
_OLD_BACKUP_RE = re.compile(r"^# (\S+\.bak-\d{8}-\d{6})\.\s*$")

_HEADER = {
    "en": [
        "# ---------------------------------------------------------------------------------------------------------",
        LAYOUT_MARKER,
        "# The bot added the description of every option you set, and every option you don't have, commented out with",
        "# its default value (remove the # to change one). Your own lines and comments are kept as they were.",
        "# new! marks options added in the fork, changed! marks options that work differently from the original bot.",
        "# Your previous file: {backup}. Full reference: {url}",
        "# ---------------------------------------------------------------------------------------------------------",
    ],
    "uk": [
        "# ---------------------------------------------------------------------------------------------------------",
        LAYOUT_MARKER,
        "# Бот додав опис до кожного вашого параметра і всі параметри, яких у вас не було, закоментованими, зі значенням",
        "# за замовчуванням (приберіть #, щоб змінити). Ваші рядки й коментарі лишилися як були.",
        "# new! — параметр додано у форку, changed! — працює інакше, ніж в оригінальному боті.",
        "# Ваш попередній файл: {backup}. Повний опис: {url}",
        "# ---------------------------------------------------------------------------------------------------------",
    ],
}


@dataclass
class OptionGroup:
    """Template options sharing one description (e.g. user and password)."""

    options: List[Tuple[str, str]] = field(default_factory=list)  # (name, default)
    desc: List[str] = field(default_factory=list)


@dataclass
class TemplateSection:
    name: str
    groups: List[OptionGroup] = field(default_factory=list)

    def group_of(self, option: str) -> Optional[OptionGroup]:
        for group in self.groups:
            if any(name == option for name, _ in group.options):
                return group
        return None


@dataclass
class UpgradeResult:
    backup: pathlib.Path
    carried: List[str]  # "section.option" the user had set
    new_options: List[str]  # options of the fork the user did not have yet
    unknown: List[str]  # user options the bot does not know, kept as they were
    repaired: bool = False  # a full-v1 file was rebuilt with the comments from its backup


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
            continue
        if not sections:
            continue
        sec = sections[-1]
        opt = _TEMPLATE_OPTION_RE.match(line)
        if opt:
            if not sec.groups or sec.groups[-1].desc:
                sec.groups.append(OptionGroup())
            sec.groups[-1].options.append((opt.group(1), opt.group(2).strip()))
        elif line.startswith("#") and sec.groups:
            sec.groups[-1].desc.append(line)
    return sections


def _new_option_names(template: List[TemplateSection]) -> List[str]:
    return [f"{sec.name}.{name}" for sec in template for group in sec.groups if group.desc and group.desc[0].lstrip("# ").startswith("new!") for name, _ in group.options]


def _parser() -> configparser.ConfigParser:
    # Same settings as configuration.ConfigWrapper, without following [include] sections: included files are not touched.
    return configparser.ConfigParser(allow_no_value=True, inline_comment_prefixes=(";", "#"), interpolation=None)


def _settings(text: str) -> Dict[str, Dict[str, Optional[str]]]:
    conf = _parser()
    conf.read_string(text)
    return {sec: dict(conf.items(sec, raw=True)) for sec in conf.sections()}


def _format_option(name: str, value: Optional[str]) -> List[str]:
    if value is None:
        return [name]
    lines = value.split("\n")
    return [f"{name}: {lines[0]}".rstrip()] + ["    " + extra for extra in lines[1:]]


@dataclass
class _Block:
    name: Optional[str]  # None for the lines before the first section
    lines: List[str]
    commented: bool = False  # a "#[section]" block added commented out by an earlier upgrade


def _split_blocks(text: str) -> List[_Block]:
    blocks = [_Block(None, [])]
    for line in text.splitlines():
        match = _USER_SECTION_RE.match(line)
        commented = _COMMENTED_SECTION_RE.match(line)
        if match:
            blocks.append(_Block(match.group(1).strip(), [line]))
        elif commented:
            blocks.append(_Block(commented.group(1).strip(), [line], commented=True))
        else:
            blocks[-1].lines.append(line)
    return blocks


def _option_spans(lines: List[str]) -> List[Tuple[str, int, int]]:
    """(option, first line, line after its last continuation line) for every option set in a section block."""
    spans = []
    i = 1
    while i < len(lines):
        line = lines[i]
        match = _USER_OPTION_RE.match(line) if line.strip() else None
        if not match:
            i += 1
            continue
        end = i + 1
        while end < len(lines) and lines[end][:1] in (" ", "\t") and lines[end].strip() and not lines[end].strip().startswith(("#", ";")):
            end += 1
        spans.append((match.group(1).strip().lower(), i, end))
        i = end
    return spans


def _insert_pos(lines: List[str]) -> int:
    """Index after the last non-empty line of a block, so additions come before the blank lines that end it."""
    pos = len(lines)
    while pos > 1 and not lines[pos - 1].strip():
        pos -= 1
    return pos


def merge(base_text: str, settings: Dict[str, Dict[str, Optional[str]]], template: List[TemplateSection], header: List[str]) -> Tuple[str, List[str], List[str]]:
    """Add descriptions and missing options to base_text, so that it parses to `settings`. Returns (text, carried, unknown)."""
    base_settings = _settings(base_text)
    tmpl = {sec.name: sec for sec in template}
    blocks = _split_blocks(base_text)
    carried: List[str] = []
    unknown: List[str] = []
    seen_sections: Set[str] = set()

    for block in blocks:
        if block.name is None:
            continue
        sec_name = block.name
        if block.commented:
            if sec_name in settings:
                raise RuntimeError(f"[{sec_name}] is both set and commented out, left unchanged")
            seen_sections.add(sec_name)
            continue
        seen_sections.add(sec_name)
        wanted = settings.get(sec_name, {})
        had = base_settings.get(sec_name, {})
        tsec = tmpl.get(sec_name)
        lines = block.lines
        present: Set[str] = set()
        # walk backwards so that inserting lines keeps earlier indices valid
        for opt, start, end in reversed(_option_spans(lines)):
            present.add(opt)
            if opt not in wanted:
                lines[start:end] = ["# " + line for line in lines[start:end]]
                continue
            if wanted[opt] != had.get(opt):
                inline = _INLINE_COMMENT_RE.search(lines[start]) if end - start == 1 else None
                new = _format_option(opt, wanted[opt])
                if inline:
                    new[-1] += inline.group(0)
                lines[start:end] = new
                end = start + len(new)
            group = tsec.group_of(opt) if tsec else None
            if group is None:
                if not sec_name.startswith("include"):
                    unknown.append(f"{sec_name}.{opt}")
                continue
            carried.append(f"{sec_name}.{opt}")
            if group.desc and group.desc[0].strip() not in (line.strip() for line in lines):
                lines[end:end] = group.desc
        if tsec is None:
            for opt, value in wanted.items():
                if opt not in present:
                    lines[_insert_pos(lines):_insert_pos(lines)] = _format_option(opt, value)
            continue
        mentioned = present | {m.group(1) for m in (_COMMENTED_OPTION_RE.match(line) for line in lines) if m}
        added: List[str] = []
        for group in tsec.groups:
            missing: List[str] = []
            for name, default in group.options:
                if name in mentioned:
                    continue
                if name in wanted:
                    missing += _format_option(name, wanted[name])
                    carried.append(f"{sec_name}.{name}")
                else:
                    missing.append(f"#{name}: {default}".rstrip())
            if missing and group.desc and group.desc[0].strip() not in (line.strip() for line in lines + added):
                missing += group.desc
            added += missing
        for opt, value in wanted.items():
            if opt not in mentioned and tsec.group_of(opt) is None:
                added += _format_option(opt, value)
                unknown.append(f"{sec_name}.{opt}")
        pos = _insert_pos(lines)
        lines[pos:pos] = added

    tail: List[str] = []
    for tsec in template:
        if tsec.name in seen_sections:
            continue
        wanted = settings.get(tsec.name)
        tail += ["", f"[{tsec.name}]" if wanted is not None else f"#[{tsec.name}]"]
        for group in tsec.groups:
            for name, default in group.options:
                if wanted is not None and name in wanted:
                    tail += _format_option(name, wanted[name])
                    carried.append(f"{tsec.name}.{name}")
                else:
                    tail.append(f"#{name}: {default}".rstrip())
            tail += group.desc
        seen_sections.add(tsec.name)
    for sec_name, wanted in settings.items():
        if sec_name in seen_sections:
            continue
        tail += ["", f"[{sec_name}]"]
        for opt, value in wanted.items():
            tail += _format_option(opt, value)

    out: List[str] = list(header) + [""]
    for block in blocks:
        out += block.lines
    while out and not out[-1].strip():
        out.pop()
    out += tail
    return "\n".join(out) + "\n", carried, unknown


def _layout(path: pathlib.Path) -> str:
    try:
        with open(path, encoding="utf-8") as file:
            head = [next(file, "").strip() for _ in range(12)]
    except OSError:
        return "missing"
    if LAYOUT_MARKER in head:
        return "v2"
    if _OLD_MARKER in head:
        return "v1"
    return "plain"


def needs_upgrade(path: pathlib.Path) -> bool:
    return _layout(pathlib.Path(path).expanduser()) in ("plain", "v1")


def _v1_backup(path: pathlib.Path) -> Optional[pathlib.Path]:
    with open(path, encoding="utf-8") as file:
        for _ in range(12):
            match = _OLD_BACKUP_RE.match(next(file, ""))
            if match:
                candidate = path.with_name(match.group(1))
                return candidate if candidate.is_file() else None
    return None


def _strip_header(text: str) -> str:
    """Remove a header block written by this module, so a re-run doesn't stack headers."""
    lines = text.splitlines()
    if LAYOUT_MARKER in [line.strip() for line in lines[:12]]:
        idx = [i for i, line in enumerate(lines[:12]) if line.startswith("# ------")]
        if len(idx) >= 2:
            lines = lines[idx[1] + 1:]
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(lines) + "\n"


def upgrade(path: pathlib.Path, lang: str = "en", force: bool = False) -> Optional[UpgradeResult]:
    """Add descriptions and missing options to telegram.conf. Returns None if nothing was done."""
    path = pathlib.Path(path).expanduser()
    layout = _layout(path)
    if layout == "missing" or (layout == "v2" and not force):
        return None
    md_name = "CONFIG.uk.md" if lang == "uk" else "CONFIG.md"
    md_path = REPO_ROOT / md_name
    template = parse_template(md_path)
    if not template:
        raise RuntimeError(f"no option list found in {md_path}")

    current_text = path.read_text(encoding="utf-8")
    settings = _settings(current_text)
    base_text = _strip_header(current_text)
    repaired = False
    original_backup: Optional[pathlib.Path] = None
    if layout == "v1":
        original_backup = _v1_backup(path)
        if original_backup is not None:
            base_text = original_backup.read_text(encoding="utf-8")
            repaired = True

    backup = path.with_name(f"{path.name}.bak-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}")
    shown_backup = original_backup or backup
    header = [line.format(backup=shown_backup.name, url=REFERENCE_URL.format(md_name)) for line in _HEADER[lang]]
    text, carried, unknown = merge(base_text, settings, template, header)

    if _settings(text) != settings:
        raise RuntimeError("generated config does not match the current settings, left unchanged")

    if not repaired:
        shutil.copy2(path, backup)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    shutil.copymode(path, tmp)
    os.replace(tmp, path)

    new_options = [name for name in _new_option_names(template) if name not in carried]
    return UpgradeResult(backup=shown_backup, carried=sorted(set(carried)), new_options=new_options, unknown=unknown, repaired=repaired)


def main() -> int:
    parser = argparse.ArgumentParser(description="Add the description of every option and the missing options to telegram.conf, keeping your lines and comments")
    parser.add_argument("-c", "--configfile", default="~/printer_data/config/telegram.conf")
    parser.add_argument("--lang", choices=("en", "uk"), default="en", help="language of the option descriptions")
    parser.add_argument("--force", action="store_true", help="run again on a file that was already upgraded (adds options that appeared since)")
    args = parser.parse_args()
    result = upgrade(pathlib.Path(args.configfile), lang=args.lang, force=args.force)
    if result is None:
        print("Nothing to do: the file is already upgraded (use --force to add options that appeared since).")
        return 0
    if result.repaired:
        print(f"Your comments and layout were restored from {result.backup}")
    else:
        print(f"Backup: {result.backup}")
    print(f"Your settings ({len(result.carried)}): {', '.join(result.carried) or '-'}")
    print(f"New options, using defaults ({len(result.new_options)}): {', '.join(result.new_options) or '-'}")
    if result.unknown:
        print(f"Kept but not known to the bot: {', '.join(result.unknown)}")
    print("Restart the bot to apply: sudo systemctl restart moonraker-telegram-bot")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Minimal gettext tooling that needs no GNU gettext (handy on Windows).

Run from the project root:

    python tools/i18n.py update    # scan the sources, update locale/fa/LC_MESSAGES/django.po
    python tools/i18n.py compile   # build django.mo from django.po
    python tools/i18n.py status    # list untranslated messages and broken placeholders

The .po file is the source of truth. New messages are seeded from
tools/fa_translations.py when an entry is still empty.
"""

import ast
import os
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALE_DIR = ROOT / "locale" / "fa" / "LC_MESSAGES"
PO_PATH = LOCALE_DIR / "django.po"
MO_PATH = LOCALE_DIR / "django.mo"

SKIP_DIRS = {
    ".git", ".venv", "venv", "env", "node_modules", "migrations", "locale",
    "static", "staticfiles", "__pycache__", "tools",
}
SINGULAR_FUNCS = {"_", "gettext", "gettext_lazy", "gettext_noop"}
PLURAL_FUNCS = {"ngettext", "ngettext_lazy"}
CONTEXT_FUNCS = {"pgettext", "pgettext_lazy"}

HEADER = (
    "Project-Id-Version: shiftplanner\n"
    "Language: fa\n"
    "MIME-Version: 1.0\n"
    "Content-Type: text/plain; charset=UTF-8\n"
    "Content-Transfer-Encoding: 8bit\n"
    "Plural-Forms: nplurals=2; plural=(n > 1);\n"
)

PLACEHOLDER = re.compile(r"%\(\w+\)[sdif]")


# ---------------------------------------------------------------- extraction


class Message:
    def __init__(self, msgid, plural=None, context=None):
        self.msgid = msgid
        self.plural = plural
        self.context = context
        self.msgstr = []  # one string, or one per plural form
        self.locations = []

    @property
    def key(self):
        return (self.context, self.msgid)

    @property
    def translated(self):
        return bool(self.msgstr) and all(s.strip() for s in self.msgstr)


def _func_name(node):
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _const(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def extract_python(path, found):
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _func_name(node)
        args = node.args
        if name in SINGULAR_FUNCS and args and _const(args[0]):
            add(found, _const(args[0]), path, node.lineno)
        elif name in PLURAL_FUNCS and len(args) >= 2 and _const(args[0]) and _const(args[1]):
            add(found, _const(args[0]), path, node.lineno, plural=_const(args[1]))
        elif name in CONTEXT_FUNCS and len(args) >= 2 and _const(args[0]) and _const(args[1]):
            add(found, _const(args[1]), path, node.lineno, context=_const(args[0]))


STRING = r"""("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')"""
TAG_RE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)
TRANSLATE_RE = re.compile(r"\{%\s*(?:translate|trans)\s+" + STRING)
INLINE_RE = re.compile(r"\b_\(\s*" + STRING + r"\s*\)")
BLOCK_RE = re.compile(
    r"\{%\s*(?:blocktranslate|blocktrans)\b([^%]*)%\}(.*?)\{%\s*end(?:blocktranslate|blocktrans)\s*%\}",
    re.DOTALL,
)
VARIABLE_RE = re.compile(r"\{\{\s*(\w+)\s*\}\}")
PLURAL_TAG_RE = re.compile(r"\{%\s*plural\s*%\}")


def _unquote(literal):
    body = literal[1:-1]
    return body.replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")


def _block_text(text):
    return VARIABLE_RE.sub(lambda m: "%(" + m.group(1) + ")s", text)


def extract_template(path, found):
    content = path.read_text(encoding="utf-8")

    def line_of(position):
        return content.count("\n", 0, position) + 1

    for match in TRANSLATE_RE.finditer(content):
        add(found, _unquote(match.group(1)), path, line_of(match.start()))
    for tag in TAG_RE.finditer(content):
        for match in INLINE_RE.finditer(tag.group(0)):
            add(found, _unquote(match.group(1)), path, line_of(tag.start()))
    for match in BLOCK_RE.finditer(content):
        args, body = match.group(1), match.group(2)
        parts = PLURAL_TAG_RE.split(body)
        line = line_of(match.start())
        if len(parts) == 2 and re.search(r"\bcount\b", args):
            add(found, _block_text(parts[0]), path, line, plural=_block_text(parts[1]))
        else:
            add(found, _block_text(body), path, line)


def add(found, msgid, path, line, plural=None, context=None):
    message = found.setdefault((context, msgid), Message(msgid, plural, context))
    if plural and not message.plural:
        message.plural = plural
    location = f"{path.relative_to(ROOT).as_posix()}:{line}"
    if location not in message.locations:
        message.locations.append(location)


def scan(root=ROOT):
    found = {}
    for current, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for filename in sorted(filenames):
            path = Path(current) / filename
            if path.suffix == ".py":
                if filename.startswith("test") or filename == "tests.py":
                    continue
                extract_python(path, found)
            elif path.suffix == ".html":
                extract_template(path, found)
    return found


# ------------------------------------------------------------------ PO files


def _escape(text):
    return (
        text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    )


def _unescape(text):
    out, i = [], 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
            i += 2
        else:
            out.append(char)
            i += 1
    return "".join(out)


def parse_po(path):
    """Return (header, {key: Message}) for a .po file; a missing file is empty."""
    if not path.exists():
        return HEADER, {}
    entries, current, field = {}, {}, None
    header = HEADER

    def flush():
        nonlocal header
        if "msgid" in current:
            msgid = current["msgid"]
            strs = [current[k] for k in sorted(current) if k.startswith("msgstr")]
            if msgid == "" and current.get("msgctxt") is None:
                header = strs[0] if strs else HEADER
            else:
                message = Message(msgid, current.get("msgid_plural"), current.get("msgctxt"))
                message.msgstr = strs
                message.locations = current.get("locations", [])
                entries[message.key] = message
        current.clear()

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            flush()
            field = None
            continue
        if line.startswith("#~"):
            continue
        if line.startswith("#:"):
            current.setdefault("locations", []).extend(line[2:].split())
            continue
        if line.startswith("#"):
            continue
        match = re.match(r"(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+(.*)", line)
        if match:
            field = match.group(1)
            if field == "msgid" and "msgid" in current:
                flush()
            current[field] = _unescape(match.group(2)[1:-1])
        elif line.startswith('"') and field:
            current[field] += _unescape(line[1:-1])
    flush()
    return header, entries


def _po_string(label, text):
    return f'{label} "{_escape(text)}"'


def write_po(path, header, messages):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ['msgid ""', 'msgstr ""']
    for line in header.rstrip("\n").split("\n"):
        lines.append(f'"{_escape(line)}\\n"')
    for message in sorted(messages, key=lambda m: (m.msgid, m.context or "")):
        lines.append("")
        if message.locations:
            lines.append("#: " + " ".join(message.locations[:3]))
        if message.context is not None:
            lines.append(_po_string("msgctxt", message.context))
        lines.append(_po_string("msgid", message.msgid))
        if message.plural is not None:
            lines.append(_po_string("msgid_plural", message.plural))
            forms = message.msgstr + [""] * (2 - len(message.msgstr))
            for index, text in enumerate(forms[:2]):
                lines.append(_po_string(f"msgstr[{index}]", text))
        else:
            lines.append(_po_string("msgstr", message.msgstr[0] if message.msgstr else ""))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# -------------------------------------------------------------------- merge


def seed_translations():
    try:
        from tools import fa_translations
    except ImportError:  # run as a script from another directory
        sys.path.insert(0, str(ROOT))
        from tools import fa_translations
    return fa_translations.TRANSLATIONS, fa_translations.PLURALS


def merge(found, existing, singles, plurals):
    """Combine extracted messages with existing translations and the seed."""
    result = []
    for key, message in found.items():
        old = existing.get(key)
        if old and old.translated:
            message.msgstr = old.msgstr
        elif message.plural is not None:
            message.msgstr = list(plurals.get(message.msgid, []))
        else:
            seed = singles.get(message.msgid)
            message.msgstr = [seed] if seed else []
        result.append(message)
    return result


def problems(messages):
    """Placeholder mismatches between a message and its translation."""
    found = []
    for message in messages:
        if not message.translated:
            continue
        expected = set(PLACEHOLDER.findall(message.msgid))
        if message.plural is not None:
            expected |= set(PLACEHOLDER.findall(message.plural))
        for text in message.msgstr:
            actual = set(PLACEHOLDER.findall(text))
            if message.plural is None and actual != expected or not actual <= expected:
                found.append(message)
                break
    return found


# ------------------------------------------------------------------ MO files


def build_mo(header, messages):
    """The bytes of a .mo file for the translated messages."""
    catalog = {b"": header.encode("utf-8")}
    for message in messages:
        if not message.translated:
            continue
        key = message.msgid
        if message.context is not None:
            key = message.context + "\x04" + key
        if message.plural is not None:
            key = key + "\0" + message.plural
            value = "\0".join(message.msgstr)
        else:
            value = message.msgstr[0]
        catalog[key.encode("utf-8")] = value.encode("utf-8")
    keys = sorted(catalog)
    ids = b""
    strs = b""
    offsets = []
    for key in keys:
        offsets.append((len(ids), len(key), len(strs), len(catalog[key])))
        ids += key + b"\0"
        strs += catalog[key] + b"\0"
    key_start = 7 * 4 + 16 * len(keys)
    value_start = key_start + len(ids)
    key_offsets, value_offsets = [], []
    for id_offset, id_length, str_offset, str_length in offsets:
        key_offsets += [id_length, id_offset + key_start]
        value_offsets += [str_length, str_offset + value_start]
    output = struct.pack("Iiiiiii", 0x950412DE, 0, len(keys), 7 * 4, 7 * 4 + len(keys) * 8, 0, 0)
    output += struct.pack(f"{len(key_offsets + value_offsets)}i", *(key_offsets + value_offsets))
    return output + ids + strs


# ------------------------------------------------------------------ commands


def load_current():
    header, existing = parse_po(PO_PATH)
    found = scan()
    singles, plurals = seed_translations()
    return header, existing, merge(found, existing, singles, plurals)


def cmd_update():
    header, existing, messages = load_current()
    removed = [key for key in existing if key not in {m.key for m in messages}]
    write_po(PO_PATH, header, messages)
    print(f"{len(messages)} messages written to {PO_PATH.relative_to(ROOT)}")
    if removed:
        print(f"{len(removed)} obsolete messages removed")
    report(messages)


def report(messages):
    missing = [m for m in messages if not m.translated]
    broken = problems(messages)
    if missing:
        print(f"\n{len(missing)} messages are NOT translated:")
        for message in missing:
            print("  -", repr(message.msgid), "|", message.locations[0] if message.locations else "")
    if broken:
        print(f"\n{len(broken)} translations have mismatching placeholders:")
        for message in broken:
            print("  -", repr(message.msgid))
    if not missing and not broken:
        print("All messages are translated.")
    return not missing and not broken


def cmd_compile():
    header, entries = parse_po(PO_PATH)
    messages = list(entries.values())
    MO_PATH.write_bytes(build_mo(header, messages))
    translated = sum(1 for m in messages if m.translated)
    print(f"{translated} translated messages compiled to {MO_PATH.relative_to(ROOT)}")


def cmd_status():
    _header, _existing, messages = load_current()
    ok = report(messages)
    sys.exit(0 if ok else 1)


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    commands = {"update": cmd_update, "compile": cmd_compile, "status": cmd_status}
    if len(argv) != 2 or argv[1] not in commands:
        print(__doc__)
        sys.exit(2)
    commands[argv[1]]()


if __name__ == "__main__":
    main(sys.argv)

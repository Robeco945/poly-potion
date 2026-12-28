from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
JS_DIR = STATIC_DIR / "js"

IMPORT_RE = re.compile(r"""import\s+(?:[^'";]+?\s+from\s+)?['"]([^'"]+)['"]""")
EXPORT_FROM_RE = re.compile(r"""export\s+[^'";]+?\s+from\s+['"]([^'"]+)['"]""")
DYNAMIC_IMPORT_RE = re.compile(r"""import\(\s*['"]([^'"]+)['"]\s*\)""")


def _read_sw() -> str:
    return (STATIC_DIR / "sw.js").read_text(encoding="utf-8")


def _shell_entries(sw: str) -> list[str]:
    consts = dict(re.findall(r"const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*'([^']+)'", sw))
    match = re.search(r"const\s+SHELL\s*=\s*\[([\s\S]*?)\]", sw)
    assert match is not None, "SHELL array not found in static/sw.js"
    entries: list[str] = []
    for raw in match.group(1).split(","):
        item = raw.strip()
        if not item:
            continue
        literal = re.fullmatch(r"'([^']+)'", item)
        if literal:
            entries.append(literal.group(1))
        elif item in consts:
            entries.append(consts[item])
        else:
            raise AssertionError(f"Unrecognized SHELL entry expression: {item!r}")
    return entries


def _entry_disk_path(entry: str) -> Path:
    if entry == "/":
        return STATIC_DIR / "index.html"
    rel = entry.lstrip("/")
    if rel.startswith("static/"):
        return ROOT / rel
    return STATIC_DIR / rel


def test_all_relative_imports_resolve():
    js_files = sorted(JS_DIR.rglob("*.js"))
    assert len(js_files) >= 10

    found: list[tuple[Path, str]] = []
    for path in js_files:
        text = path.read_text(encoding="utf-8")
        specs = (
            IMPORT_RE.findall(text)
            + EXPORT_FROM_RE.findall(text)
            + DYNAMIC_IMPORT_RE.findall(text)
        )
        for spec in specs:
            if spec.startswith("."):
                found.append((path, spec))

    assert len(found) >= 30, f"Import scanner matched only {len(found)} specifiers"
    root_resolved = JS_DIR.resolve()
    for source, spec in found:
        target = (source.parent / spec).resolve()
        assert target.is_file(), f"{source.relative_to(ROOT)} imports missing file {spec} -> {target}"
        assert target == root_resolved or root_resolved in target.parents, (
            f"{source.relative_to(ROOT)} import escapes static/js: {spec}"
        )


def test_sw_precache_covers_js_and_css_and_exists(client):
    sw = _read_sw()
    shell = _shell_entries(sw)
    assert len(shell) >= 20
    shell_set = set(shell)

    for js_file in sorted(JS_DIR.rglob("*.js")):
        url = f"/static/{js_file.relative_to(STATIC_DIR).as_posix()}"
        assert url in shell_set, f"Missing precache entry for JS module: {url}"

    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    stylesheet_hrefs: list[str] = []
    for tag in re.findall(r"<link\b[^>]*>", html, flags=re.IGNORECASE):
        attrs = {k.lower(): v for k, v in re.findall(r"([\w-]+)\s*=\s*['\"]([^'\"]*)['\"]", tag)}
        if attrs.get("rel", "").lower() == "stylesheet" and attrs.get("href"):
            stylesheet_hrefs.append(attrs["href"])
    assert stylesheet_hrefs, "No stylesheet <link> tags found in static/index.html"
    for href in stylesheet_hrefs:
        assert not href.startswith(("http://", "https://", "//")), f"External stylesheet: {href}"
        normalized = href if href.startswith("/") else f"/{href.lstrip('./')}"
        assert normalized in shell_set, f"Stylesheet not precached in SHELL: {normalized}"

    for entry in shell:
        assert entry == "/" or entry.startswith("/"), f"Unexpected SHELL path: {entry}"
        if entry.startswith("/static/"):
            assert (ROOT / entry.lstrip("/")).is_file(), f"SHELL file missing on disk: {entry}"
        else:
            assert _entry_disk_path(entry).is_file(), f"SHELL root alias missing target file: {entry}"
        resp = client.get(entry)
        assert resp.status_code == 200, f"Flask did not serve SHELL entry {entry}: {resp.status_code}"


def test_sw_cache_version_and_api_rules():
    sw = _read_sw()
    cache_match = re.search(r"const\s+CACHE\s*=\s*'([^']+)'", sw)
    assert cache_match is not None
    cache_name = cache_match.group(1)
    version_match = re.fullmatch(r"poly-potion-shell-v(\d+)", cache_name)
    assert version_match is not None, f"Unexpected CACHE name: {cache_name}"
    assert int(version_match.group(1)) >= 14

    shell = _shell_entries(sw)
    assert not any(entry.startswith("/api") for entry in shell)
    assert "url.pathname.startsWith('/api/')" in sw

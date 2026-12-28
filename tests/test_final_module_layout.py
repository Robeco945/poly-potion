from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
JS_DIR = STATIC_DIR / "js"
CSS_DIR = STATIC_DIR / "css"

EXEMPT_JS = {
    "shared/speech.js",
    "shared/quickask.js",
}

REQUIRED_MODULES = [
    "main.js",
    "shell/router.js",
    "shell/shell.js",
    "shared/api.js",
    "shared/ui.js",
    "shared/icons.js",
    "shared/lang.js",
    "shared/state.js",
    "shared/theme.js",
    "shared/quizprefs.js",
    "shared/tts.js",
    "shared/speech.js",
    "shared/tutorvoice.js",
    "shared/voicecapture.js",
    "shared/speak.js",
    "shared/feedback.js",
    "shared/quickask.js",
    "features/home/hub.js",
    "features/home/today.js",
    "features/lessons/view.js",
    "features/lessons/drill.js",
    "features/lessons/production.js",
    "features/core/view.js",
    "features/core/quiz.js",
    "features/phrasebook/view.js",
    "features/words/view.js",
    "features/words/quiz.js",
    "features/alphabet/view.js",
    "features/alphabet/quiz.js",
    "features/tutor/view.js",
    "features/tutor/threads.js",
    "features/tutor/messages.js",
    "features/tutor/memory.js",
    "features/session/view.js",
    "features/session/items.js",
    "features/progress/view.js",
    "features/settings/view.js",
    "features/onboarding/view.js",
]

MAX_JS_LINES = 650
MAX_MAIN_LINES = 200
MAX_CSS_LINES = 1500


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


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


def _stylesheet_hrefs() -> list[str]:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    hrefs: list[str] = []
    for tag in re.findall(r"<link\b[^>]*>", html, flags=re.IGNORECASE):
        attrs = {k.lower(): v for k, v in re.findall(r"([\w-]+)\s*=\s*['\"]([^'\"]*)['\"]", tag)}
        if attrs.get("rel", "").lower() == "stylesheet" and attrs.get("href"):
            hrefs.append(attrs["href"])
    return hrefs


def test_main_js_and_root_layout():
    main = JS_DIR / "main.js"
    assert main.is_file(), "static/js/main.js missing"
    assert _line_count(main) <= MAX_MAIN_LINES, (
        f"static/js/main.js is {_line_count(main)} lines, limit {MAX_MAIN_LINES}"
    )

    direct_files = sorted(p.name for p in JS_DIR.iterdir() if p.is_file())
    assert direct_files == ["main.js"], (
        f"Only main.js may live directly under static/js/, found: {direct_files}"
    )
    assert not (JS_DIR / "screens").exists(), "static/js/screens/ must be removed"
    for legacy in ("drill.js", "production.js", "quizprefs.js"):
        assert not (JS_DIR / legacy).exists(), f"legacy root module still present: {legacy}"
    for directory in ("shell", "shared", "features"):
        assert (JS_DIR / directory).is_dir(), f"static/js/{directory}/ missing"


def test_js_modules_exist_and_respect_size_limits():
    for rel in REQUIRED_MODULES:
        path = JS_DIR / rel
        assert path.is_file(), f"Required JS module missing: static/js/{rel}"

    for rel in sorted(EXEMPT_JS):
        assert (JS_DIR / rel).is_file(), f"Exempt module missing: static/js/{rel}"

    oversized: list[str] = []
    for path in sorted(JS_DIR.rglob("*.js")):
        rel = path.relative_to(JS_DIR).as_posix()
        lines = _line_count(path)
        if rel in EXEMPT_JS:
            continue
        if lines > MAX_JS_LINES:
            oversized.append(f"{rel} ({lines} lines)")
    assert not oversized, f"JS modules over {MAX_JS_LINES} lines: {oversized}"


def test_css_split_files_exist_linked_and_within_limit():
    assert not (CSS_DIR / "app.css").exists(), "static/css/app.css must be removed"
    css_files = sorted(CSS_DIR.glob("*.css"))
    assert len(css_files) >= 10, f"Expected split CSS files, found {len(css_files)}"

    oversized: list[str] = []
    for path in css_files:
        lines = _line_count(path)
        assert lines > 0, f"Empty CSS file: {path.name}"
        if lines > MAX_CSS_LINES:
            oversized.append(f"{path.name} ({lines} lines)")
    assert not oversized, f"CSS files over {MAX_CSS_LINES} lines: {oversized}"

    hrefs = _stylesheet_hrefs()
    assert hrefs, "No stylesheet <link> tags found in static/index.html"
    assert all("/static/css/" in href and href.endswith(".css") for href in hrefs)
    assert "/static/css/app.css" not in hrefs, "index.html still links app.css"

    linked_files = {href.rsplit("/", 1)[-1] for href in hrefs}
    disk_files = {p.name for p in css_files}
    missing_on_disk = sorted(linked_files - disk_files)
    assert not missing_on_disk, f"Linked CSS missing on disk: {missing_on_disk}"
    unlinked = sorted(disk_files - linked_files)
    assert not unlinked, f"CSS files not linked from index.html: {unlinked}"


def test_shell_precache_matches_final_layout():
    sw = _read_sw()
    shell = _shell_entries(sw)
    shell_set = set(shell)
    assert "/static/css/app.css" not in shell_set, "app.css still precached in SHELL"

    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert "/static/css/app.css" not in html, "index.html references removed app.css"

    for href in _stylesheet_hrefs():
        assert href in shell_set, f"Linked stylesheet not precached in SHELL: {href}"

    for js_file in sorted(JS_DIR.rglob("*.js")):
        url = f"/static/{js_file.relative_to(STATIC_DIR).as_posix()}"
        assert url in shell_set, f"Missing precache entry for JS module: {url}"

    for entry in shell:
        assert entry == "/" or entry.startswith("/"), f"Unexpected SHELL path: {entry}"
        if entry.startswith("/static/"):
            assert (ROOT / entry.lstrip("/")).is_file(), f"SHELL file missing on disk: {entry}"
        else:
            assert _entry_disk_path(entry).is_file(), f"SHELL root alias missing target file: {entry}"

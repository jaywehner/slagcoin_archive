import os
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(r"e:\ai\slagcoin").resolve()

WAYBACK_JS_PATTERNS = [
    "web-static.archive.org/_static/js/bundle-playback.js",
    "web-static.archive.org/_static/js/wombat.js",
    "web-static.archive.org/_static/js/ruffle/ruffle.js",
    "__wm.init(\"https://web.archive.org/web\")",
]

WAYBACK_CSS_PATTERNS = [
    "web-static.archive.org/_static/css/banner-styles.css",
    "web-static.archive.org/_static/css/iconochive.css",
]

IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".webp",
    ".svg",
    ".ico",
    ".tif",
    ".tiff",
}

BROKEN_LINK_RE = re.compile(r"<a\b[^>]*>\s*link\s*</a>")

# Matches src="URL" or href='URL'
ATTR_RE = re.compile(r"(src|href)(\s*=\s*[\"'])([^\"']+)(\"|')", re.IGNORECASE)

missing_assets = {}


def build_image_index() -> dict[str, list[Path]]:
    index: dict[str, list[Path]] = {}
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        index.setdefault(p.name.lower(), []).append(p)
    return index


def unwrap_wayback_url(url: str) -> str:
    m = re.match(r"^https?://web\.archive\.org/web/\d+(?:[a-z_]+)?/(.+)$", url, re.IGNORECASE)
    if m:
        return m.group(1)

    m = re.match(r"^/web/\d+(?:[a-z_]+)?/(.+)$", url, re.IGNORECASE)
    if m:
        return m.group(1)

    return url


def is_slagcoin_host(host: str) -> bool:
    host = host.lower().strip()
    return host in {"slagcoin.com", "www.slagcoin.com"}


def rel_url_from_target(current_file: Path, target: Path) -> str:
    rel_fs = os.path.relpath(target, current_file.parent)
    rel_url = rel_fs.replace(os.sep, "/")
    if rel_url.startswith("./"):
        rel_url = rel_url[2:]
    return rel_url


def candidate_from_site_path(site_rel: str) -> Path:
    rel = site_rel.lstrip("/")
    if rel.lower() == "slagcoin/sc_small.png":
        rel = "images/sc_small.png"
    if rel.lower().endswith("joyicon.ico"):
        rel = "joystick/nav/joyicon.ico"
    if rel:
        return ROOT.joinpath(*rel.split("/"))
    return ROOT / "index.html"


def choose_best_candidate(raw_path: str, candidates: list[Path]) -> Path:
    parts = [p.lower() for p in raw_path.replace("\\", "/").split("/") if p]
    best = candidates[0]
    best_key = (-1, 10**9, 10**9)

    for c in candidates:
        rel_parts = [p.lower() for p in c.relative_to(ROOT).as_posix().split("/") if p]
        suffix_match = 0
        max_cmp = min(len(parts), len(rel_parts))
        while suffix_match < max_cmp and parts[-1 - suffix_match] == rel_parts[-1 - suffix_match]:
            suffix_match += 1
        key = (suffix_match, len(rel_parts), len(c.as_posix()))
        if key > best_key:
            best_key = key
            best = c

    return best


def resolve_image_target(raw_path: str, image_index: dict[str, list[Path]]) -> Path | None:
    p = unquote(raw_path)
    rel = p.lstrip("/")
    if rel.lower() == "slagcoin/sc_small.png":
        rel = "images/sc_small.png"
    if rel.lower().endswith("joyicon.ico"):
        rel = "joystick/nav/joyicon.ico"

    if rel:
        direct = ROOT.joinpath(*rel.split("/"))
        if direct.exists() and direct.is_file():
            return direct

    name = Path(rel or p).name.lower()
    if not name:
        return None
    candidates = image_index.get(name, [])
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    return choose_best_candidate(rel or p, candidates)


def strip_wayback_blocks(text: str) -> str:
    def remove_wayback_toolbar_block(t: str) -> str:
        t = re.sub(
            r"<!-- BEGIN WAYBACK TOOLBAR INSERT -->.*?<!-- END WAYBACK TOOLBAR INSERT -->",
            "",
            t,
            flags=re.IGNORECASE | re.DOTALL,
        )
        t = re.sub(
            r"<div\s+id=[\"']wm-ipp-print[\"'][^>]*>.*?</div>",
            "",
            t,
            flags=re.IGNORECASE | re.DOTALL,
        )
        return t

    # Remove <script> blocks containing any WAYBACK_JS_PATTERNS
    def remove_script_blocks(t: str) -> str:
        pattern = re.compile(r"<script[^>]*>.*?</script>", re.DOTALL | re.IGNORECASE)

        def repl(m):
            block = m.group(0)
            if any(p in block for p in WAYBACK_JS_PATTERNS):
                return ""
            return block

        return pattern.sub(repl, t)

    def remove_link_tags(t: str) -> str:
        pattern = re.compile(r"<link[^>]*>", re.IGNORECASE)

        def repl(m):
            tag = m.group(0)
            if any(p in tag for p in WAYBACK_CSS_PATTERNS):
                return ""
            return tag

        return pattern.sub(repl, t)

    text = remove_wayback_toolbar_block(text)
    text = remove_script_blocks(text)
    text = remove_link_tags(text)
    return text


def replace_link_placeholders(text: str) -> str:
    """Replace anchors whose visible text is literally 'link' with BROKEN LINK.

    Example: <a href="http://example.com" target="_blank">link</a>
    becomes: <strong>BROKEN LINK</strong>
    """

    return BROKEN_LINK_RE.sub("<strong>BROKEN LINK</strong>", text)


def record_asset(rel_path: str, exists: bool, html_rel: str) -> None:
    info = missing_assets.setdefault(rel_path, {"exists": False, "files": set()})
    if exists:
        info["exists"] = True
    info["files"].add(html_rel)


def rewrite_archived_urls(path: Path, text: str, image_index: dict[str, list[Path]]) -> str:
    dirpath = path.parent
    html_rel = str(path.relative_to(ROOT))

    def repl(m: re.Match) -> str:
        attr = m.group(1)
        eq_quote = m.group(2)
        url = m.group(3).strip()
        tail_quote = m.group(4)

        if not url or url.startswith("#"):
            return m.group(0)

        lowered = url.lower()
        if lowered.startswith(("mailto:", "javascript:", "data:")):
            return m.group(0)

        unwrapped = unwrap_wayback_url(url)
        parsed = urlparse(unwrapped)
        scheme = parsed.scheme.lower()
        host = parsed.netloc.lower()
        raw_path = unquote(parsed.path or "")
        ext = Path(raw_path).suffix.lower()
        is_image_ref = ext in IMAGE_EXTENSIONS

        # Internal slagcoin URL: convert to local relative path where possible.
        if scheme in {"http", "https"} and is_slagcoin_host(host):
            target = candidate_from_site_path(raw_path)
            if is_image_ref and not target.exists():
                image_target = resolve_image_target(raw_path, image_index)
                if image_target is not None:
                    target = image_target

            # Keep track of internal assets/pages we attempted to resolve.
            rel_key = str(target.relative_to(ROOT)).replace("\\", "/") if target.is_absolute() else raw_path
            record_asset(rel_key, target.exists(), html_rel)
            return f"{attr}{eq_quote}{rel_url_from_target(path, target)}{tail_quote}"

        # Any image reference (including unwrapped external URLs): if found locally,
        # rewrite to local relative file.
        if is_image_ref:
            image_target = resolve_image_target(raw_path, image_index)
            if image_target is not None:
                rel_key = str(image_target.relative_to(ROOT)).replace("\\", "/")
                record_asset(rel_key, True, html_rel)
                return f"{attr}{eq_quote}{rel_url_from_target(path, image_target)}{tail_quote}"

        # Non-image links: just keep the unwrapped direct URL (removes web.archive wrapper).
        if unwrapped != url:
            return f"{attr}{eq_quote}{unwrapped}{tail_quote}"

        return m.group(0)

    return ATTR_RE.sub(repl, text)


def process_html(path: Path, image_index: dict[str, list[Path]]) -> None:
    try:
        original = path.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        print(f"ERROR reading {path}: {e}")
        return

    text = strip_wayback_blocks(original)
    text = rewrite_archived_urls(path, text, image_index)
    text = replace_link_placeholders(text)

    if text != original:
        try:
            path.write_text(text, encoding="utf-8")
            print(f"Updated {path.relative_to(ROOT)}")
        except Exception as e:
            print(f"ERROR writing {path}: {e}")


def main() -> None:
    image_index = build_image_index()

    for root, _, files in os.walk(ROOT):
        for name in files:
            if not name.lower().endswith('.html'):
                continue
            process_html(Path(root) / name, image_index)

    # Report asset existence summary
    print("\n=== Asset summary (slagcoin.com-derived URLs) ===")
    for rel, info in sorted(missing_assets.items()):
        status = "OK" if info["exists"] else "MISSING"
        files = ", ".join(sorted(info["files"]))
        print(f"{rel:70} {status}  used_in: {files}")


if __name__ == "__main__":
    main()

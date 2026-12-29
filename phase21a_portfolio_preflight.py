"""Phase 21A: offline, read-only checks for the standalone developer portfolio."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

RELEASE_HASHES = {'index.html': 'cd83f42ec8a8550261b8198f431cd09173f21125025f188e6c61ad8bb2e3377c', 'favicon.ico': '60e008538b9f98469537bc3f72703f12f789e89c8483c8842790a217aaed1e18', 'Jude_Chinonso_Chukwuemeka_Public_Portfolio_Resume.pdf': '1e0f97fec93676c0ab1a345ed92cec043b350a4f18510b9bcafd35b7efbaf999', 'assets/apple-touch-icon.png': 'b3a0b1526d52768c2184c6d06f9917b005900b4978da1afaff34cbc805370760', 'assets/favicon.png': '1d5fe7c4649dc1e277dbf99e2a9441437efb313b46d932b9091cee68103e6605', 'assets/jude-portrait.webp': '2aca298ba5c3799b4e168d7738b3ab2b4d8206340af78ba207ed7c1075745448', 'assets/social-preview.png': '167fe78eb4672d19ace5bfc7bc2aedc150dec45a115dc2de97b1793006862e68'}
SCREENSHOTS = {
    f"portfolio_screenshots/{name}"
    for name in (
        "01_homepage.png", "02_country_directory.png",
        "03_educational_calculator.png", "04_math_exercises.png",
        "05_french_guide.png",
    )
}
REQUIRED = set(RELEASE_HASHES) | SCREENSHOTS
RESUME = "Jude_Chinonso_Chukwuemeka_Public_Portfolio_Resume.pdf"


class PortfolioParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.title = []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, text):
        if self.in_title:
            self.title.append(text)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def image_header_ok(path):
    with path.open("rb") as f:
        header = f.read(32)
    suffix = path.suffix.lower()
    if suffix == ".png":
        return (
            len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n"
            and header[12:16] == b"IHDR"
            and all(struct.unpack(">II", header[16:24]))
        )
    if suffix == ".webp":
        return header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    if suffix == ".ico":
        return header[:4] == b"\x00\x00\x01\x00"
    if suffix == ".pdf":
        return header.startswith(b"%PDF-")
    return True


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--site", type=Path, default=Path.home() / "Jude_Portfolio_Website")
    args = cli.parse_args()
    root = args.site.expanduser().resolve()
    results = Counter()

    def report(level, title, detail=""):
        results[level] += 1
        print(f"[{level}] {title}" + (f" - {detail}" if detail else ""))

    def check(condition, title, detail=""):
        report("PASS" if condition else "FAIL", title, detail if not condition else "")

    print("PHASE 21A - LOCAL PORTFOLIO PREFLIGHT")
    print(f"Portfolio folder: {root}")
    print("Offline and read-only. No files uploaded, modified or deleted.\n")

    if (not root.is_dir() or not (root / "index.html").is_file()
            or not (root / "index.html").resolve().is_relative_to(root)):
        report("FAIL", "Portfolio folder or index.html not found")
        return 1

    present = set()
    for rel in sorted(REQUIRED):
        candidate = root / rel
        if candidate.is_file() and candidate.resolve().is_relative_to(root):
            present.add(rel)
    missing = sorted(REQUIRED - present)
    check(not missing, "All 12 expected website files exist", "; ".join(missing))
    invalid = []
    for rel in sorted(present):
        try:
            if not image_header_ok(root / rel):
                invalid.append(rel)
        except OSError:
            invalid.append(rel)
    check(not invalid, "Image/PDF file signatures", "; ".join(invalid))

    changed = []
    for rel, expected in RELEASE_HASHES.items():
        if rel in present and sha(root / rel) != expected:
            changed.append(rel)
    if changed:
        report("REVIEW", "Release fingerprint changes", "; ".join(changed))
    else:
        check(set(RELEASE_HASHES).issubset(present), "Phase 21A release fingerprints")

    source = (root / "index.html").read_text(encoding="utf-8-sig")
    parser = PortfolioParser()
    parser.feed(source)
    tags = parser.tags
    ids = [a["id"] for t, a in tags if "id" in a]
    check(len(set(ids)) == len(ids), "Unique HTML element IDs")

    unresolved = []
    invalid_local = []
    external = Counter()
    for tag, attr in tags:
        href = attr.get("href", "").strip()
        src = attr.get("src", "").strip()
        for value in (href, src):
            if not value:
                continue
            if value.startswith("#"):
                if value[1:] not in ids:
                    unresolved.append(value)
                continue
            split = urlsplit(value)
            if split.scheme or split.netloc:
                external[split.scheme or "relative-network"] += 1
                continue
            rel = PurePosixPath(unquote(split.path))
            if rel.is_absolute() or ".." in rel.parts or not (root / str(rel)).is_file():
                invalid_local.append(str(rel))
    check(not unresolved, "Internal navigation targets", f"{len(unresolved)} missing anchors")
    check(not invalid_local, "Referenced local resources", f"{len(invalid_local)} unresolved references")
    check(not (set(external) - {"https", "mailto", "tel"}),
          "Expected external-link protocols")
    check(any(t == "a" and a.get("href") == RESUME and "download" in a for t, a in tags)
          and any(t == "a" and a.get("href") == RESUME and a.get("target") == "_blank" for t, a in tags),
          "View and download resume links")
    check("footer-contact" in source and "#contact" in source
          and "site-nav" in ids and "menu-toggle" in ids, "Contact and responsive navigation markers")
    check("theme-toggle" in ids and "image-dialog" in ids and "floating-top" in ids,
          "Theme, screenshot viewer and back-to-top controls")
    check(sum(t == "h1" for t, a in tags) == 1
          and all(a.get("alt", "").strip() or a.get("id") == "viewer-image"
                  for t, a in tags if t == "img"),
          "Single H1 and image alternative-text markers")
    check("prefers-reduced-motion" in source and ":focus-visible" in source,
          "Reduced-motion and visible-focus stylesheet markers")
    check(not any(t == "form" or t == "iframe" or (t == "script" and a.get("src"))
                  for t, a in tags), "Standalone page - no forms, frames or external scripts")

    meta = {}
    for tag, attr in tags:
        if tag == "meta":
            key = attr.get("property") or attr.get("name")
            if key:
                meta[key] = attr.get("content", "")
    check(bool("".join(parser.title).strip()) and 1 <= len(meta.get("description", "")) <= 160,
          "Page title and meta description")
    check(meta.get("og:image") == "assets/social-preview.png"
          and meta.get("twitter:image") == "assets/social-preview.png"
          and (root / "assets/social-preview.png").is_file(), "Social preview metadata and artwork")
    ld = re.findall(r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
                    source, flags=re.I | re.S)
    try:
        person = json.loads(ld[0])
        structured = (person.get("@type") == "Person" and bool(person.get("name")))
    except (IndexError, ValueError, AttributeError):
        structured = False
    check(structured, "Professional profile structured data")
    check("noindex" in meta.get("robots", "").lower(), "Local review indexing restraint")
    report("REVIEW", "Public URL metadata", "Set real canonical URL and absolute sharing-image URLs before launch")

    # Inspect only names of unexpected files/directories, not their contents.
    allowed_top = {"index.html", "favicon.ico", RESUME, "assets", "portfolio_screenshots"}
    extras = sum(p.name not in allowed_top for p in root.iterdir())
    for folder in ("assets", "portfolio_screenshots"):
        directory = root / folder
        if directory.is_dir() and not directory.is_symlink():
            extras += sum(f"{folder}/{child.name}" not in REQUIRED for child in directory.iterdir())
    if extras:
        report("REVIEW", "Extra files or folders outside the website allowlist",
               f"{extras} item(s); retain only approved portfolio assets in a public copy")
    else:
        report("PASS", "Website folder allowlist")
    total = sum((root / rel).stat().st_size for rel in present)
    report("PASS", "Read-only file-size inventory", f"{total:,} bytes across {len(present)} expected files")
    # Do not print or transmit personal contact values, profile URLs, or image contents.
    check("contact-facebook" not in ids and not any("facebook.com" in a.get("href", "").lower() for t, a in tags if t == "a"),
          "Facebook profile removed")
    report("REVIEW", "Public contact and portrait review",
           "Remaining personal phone, email, professional profile and portrait are present in this local review copy")
    report("REVIEW", "Screenshot and resume privacy",
           "Visually check all screenshots and resume for personal details, credentials and accuracy")
    report("REVIEW", "Career details and project descriptions", "Confirm accuracy before public publication")
    report("REVIEW", "Manual browser acceptance", "See the seven checks below; this script is not a browser test")

    print("\nMANUAL BROWSER CHECKLIST")
    for n, item in enumerate((
        "Desktop, tablet and narrow mobile: no clipping or sideways scrolling.",
        "Light/dark mode toggle, menu opening and closing on mobile.",
        "Tab navigation, visible focus, Escape and reduced-motion preference.",
        "All five screenshots open, next/previous and close; back-to-top works.",
        "Header/footer contact and both resume buttons open the intended targets.",
        "Portrait and favicon render, and screenshots contain no private data.",
        "Confirm public contact choices, accurate credentials and file allowlist.",
    ), 1):
        print(f" {n}. {item}")
    print(f"\nSUMMARY: {results['PASS']} PASS | {results['FAIL']} FAIL | {results['REVIEW']} REVIEW")
    if results["FAIL"]:
        print("LOCAL FILE CHECKS REQUIRE CORRECTION - NOT READY FOR PUBLICATION")
        return 1
    print("PHASE 21A LOCAL FILE CHECKS PASSED - PUBLICATION REVIEW STILL REQUIRED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

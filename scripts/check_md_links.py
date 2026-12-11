"""Check relative links and anchors in the repo's markdown files. Usage: python scripts/check_md_links.py"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"(?<!\!)\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
IMG = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)")
VAGUE = {"here", "this", "link", "click here", "this link", "more"}


def slug(h):
    h = re.sub(r"[`*_]", "", h.strip().lower())
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")


def anchors(p):
    out, fence = set(), False
    for line in p.read_text(errors="replace").splitlines():
        if line.startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"#+\s+(.*)", line)
        if m:
            out.add(slug(m.group(1)))
    return out


files = [ROOT / f for f in subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "*.md"], cwd=ROOT, text=True).split()
         if not f.startswith(("third_party/", "tests/fixtures/"))]
bad = 0
for f in files:
    text = f.read_text(errors="replace")
    text_nofence = re.sub(r"```.*?```", "", text, flags=re.S)
    for label, target in LINK.findall(text_nofence):
        if label.strip().lower().strip("`") in VAGUE:
            print(f"{f.relative_to(ROOT)}: vague link text [{label}]"); bad += 1
        if re.match(r"[a-z]+:", target) or target == "...":
            continue
        path, _, frag = target.partition("#")
        dest = (f.parent / path).resolve() if path else f
        if not dest.exists():
            print(f"{f.relative_to(ROOT)}: missing {target}"); bad += 1
        elif frag and dest.suffix == ".md" and frag not in anchors(dest):
            print(f"{f.relative_to(ROOT)}: no anchor {target}"); bad += 1
    for alt, target in IMG.findall(text_nofence):
        if not alt.strip():
            print(f"{f.relative_to(ROOT)}: image without alt text {target}"); bad += 1
print("links ok" if not bad else f"{bad} problem(s)")
sys.exit(1 if bad else 0)

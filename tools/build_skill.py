"""Pack the Claude skill: `python tools/build_skill.py` writes docs/skill/xyplane-skill.zip."""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skill" / "xyplane"
OUT = ROOT / "docs" / "skill" / "xyplane-skill.zip"
MAX_FILES = 200


def files():
    """(path on disk, path in the zip). The program itself goes in unchanged, under app/."""
    for path in sorted(SKILL.rglob("*")):
        if path.is_file():
            yield path, path.relative_to(SKILL)
    yield ROOT / "LICENSE", Path("LICENSE")
    for path in sorted((ROOT / "xyplane").rglob("*.py")):
        yield path, Path("app") / path.relative_to(ROOT)


def main():
    OUT.parent.mkdir(exist_ok=True)
    # The icons stay out: only the window uses them, and they would pass the limit.
    packed = list(files())
    if len(packed) > MAX_FILES:
        raise SystemExit(f"{len(packed)} files; claude.ai accepts at most {MAX_FILES} in a zip.")
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, name in packed:
            data = path.read_bytes()
            if path.suffix in (".sh", ".md", ".txt"):
                # A checkout on Windows can have CRLF, which bash does not accept.
                data = data.replace(b"\r\n", b"\n")
            # A fixed date keeps the zip the same when its files are the same.
            entry = zipfile.ZipInfo((Path("xyplane") / name).as_posix(), (2026, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, data)
    print(f"{OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()

"""Clone the repositories in corpora.toml into .work/corpus, or update them to the latest commit."""

import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SOURCES = Path(__file__).with_name("corpora.toml")
CORPUS = Path(__file__).resolve().parents[1] / ".work" / "corpus"


def git(*args: str | Path) -> None:
    subprocess.run(["git", *args], check=True)


def sync(url: str, globs: list[str], dest: Path) -> None:
    if not dest.exists():
        # Without blobs and a checkout, git downloads only the files that match the globs.
        git("clone", "-q", "--depth=1", "--filter=blob:none", "--no-checkout", url, dest)
    git("-C", dest, "sparse-checkout", "set", "--no-cone", *globs)
    # A shallow clone cannot fast-forward. The reset also undoes changes by `mdlint check --fix`.
    git("-C", dest, "fetch", "-q", "--depth=1", "origin", "HEAD")
    git("-C", dest, "reset", "-q", "--hard", "FETCH_HEAD")


def sync_source(source: dict) -> bool:
    try:
        sync(source["url"], source["globs"], CORPUS / source["name"])
    except subprocess.CalledProcessError:
        print(f"Failed to sync {source['name']}", file=sys.stderr)
        return False
    print(f"Synced {source['name']}", flush=True)
    return True


def main() -> int:
    sources = tomllib.loads(SOURCES.read_text(encoding="utf-8"))["source"]
    with ThreadPoolExecutor(max_workers=5) as pool:
        return 0 if all(list(pool.map(sync_source, sources))) else 1


if __name__ == "__main__":
    sys.exit(main())

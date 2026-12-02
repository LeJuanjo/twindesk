import subprocess

from syncproject import manifest


def test_manifest_roundtrip_posix_paths(tmp_path):
    key = "data/sub dir/ünï.bin"
    manifest.write(tmp_path, {key: {"size": 5, "sha256": "ab" * 32}})
    out = manifest.read(tmp_path)
    assert out == {key: {"size": 5, "sha256": "ab" * 32}}
    assert "\\" not in (tmp_path / ".sync" / "large-files.txt").read_text(encoding="utf-8")


def test_read_missing_manifest_is_empty(tmp_path):
    assert manifest.read(tmp_path) == {}


def test_sha256_known_value(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"abc")
    assert manifest.sha256(f) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_find_large_skips_small_and_git_dir(tmp_path):
    (tmp_path / "small.bin").write_bytes(b"x" * 100)
    with open(tmp_path / "big.bin", "wb") as f:
        f.truncate(3 * 1024 * 1024)
    (tmp_path / ".git").mkdir()
    with open(tmp_path / ".git" / "huge", "wb") as f:
        f.truncate(3 * 1024 * 1024)
    found = manifest.find_large(tmp_path, 2)
    assert [p.name for p in found] == ["big.bin"]


def test_find_large_skips_git_tracked(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    with open(tmp_path / "tracked.bin", "wb") as f:
        f.truncate(3 * 1024 * 1024)
    subprocess.run(["git", "add", "tracked.bin"], cwd=tmp_path, check=True)
    assert manifest.find_large(tmp_path, 2) == []


def test_find_large_skips_gitignored_dirs(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("node_modules/\n")
    (tmp_path / "node_modules").mkdir()
    with open(tmp_path / "node_modules" / "native.node", "wb") as f:
        f.truncate(3 * 1024 * 1024)
    with open(tmp_path / "data.bin", "wb") as f:
        f.truncate(3 * 1024 * 1024)
    assert [p.name for p in manifest.find_large(tmp_path, 2)] == ["data.bin"]


def test_cached_hash_not_recomputed_when_unchanged(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.bin").write_bytes(b"abc")
    calls = []
    real = manifest.sha256
    monkeypatch.setattr(manifest, "sha256", lambda p: calls.append(p) or real(p))
    h1 = manifest.sha256_cached(tmp_path, "a.bin")
    h2 = manifest.sha256_cached(tmp_path, "a.bin")
    assert h1 == h2 and len(calls) == 1


def test_cached_hash_recomputed_when_file_changes(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.bin").write_bytes(b"abc")
    h1 = manifest.sha256_cached(tmp_path, "a.bin")
    (tmp_path / "a.bin").write_bytes(b"abcdef")
    assert manifest.sha256_cached(tmp_path, "a.bin") != h1


def test_cache_works_without_git_dir(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"abc")
    assert manifest.sha256_cached(tmp_path, "a.bin") == manifest.sha256(tmp_path / "a.bin")

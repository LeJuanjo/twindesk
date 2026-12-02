from pathlib import Path

from syncproject import drive


def make(project, rel, data):
    p = project / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def test_project_dir_layout(tmp_path):
    assert drive.project_dir(tmp_path, "myproj") == tmp_path / "ProjectSync" / "myproj"


def test_push_then_pull_roundtrip_other_project_dir(tmp_path):
    a, b, d = tmp_path / "a", tmp_path / "b", tmp_path / "drive"
    make(a, "data/big.bin", b"hello" * 100)
    entries = drive.push(a, d, ["data/big.bin"])
    assert entries["data/big.bin"]["size"] == 500
    report = drive.pull(b, d, entries)
    assert report.copied == ["data/big.bin"]
    assert (b / "data/big.bin").read_bytes() == b"hello" * 100


def test_pull_reports_pending_on_hash_mismatch(tmp_path):
    a, b, d = tmp_path / "a", tmp_path / "b", tmp_path / "drive"
    make(a, "big.bin", b"0123456789")
    entries = drive.push(a, d, ["big.bin"])
    (d / "big.bin").write_bytes(b"01234")  # Drive still syncing: truncated
    report = drive.pull(b, d, entries)
    assert report.pending == ["big.bin"]
    assert not (b / "big.bin").exists()


def test_pull_reports_pending_when_missing_on_drive(tmp_path):
    entries = {"big.bin": {"size": 3, "sha256": "00" * 32}}
    report = drive.pull(tmp_path / "b", tmp_path / "drive", entries)
    assert report.pending == ["big.bin"]


def test_pull_skips_unchanged(tmp_path):
    a, d = tmp_path / "a", tmp_path / "drive"
    make(a, "big.bin", b"abc")
    entries = drive.push(a, d, ["big.bin"])
    report = drive.pull(a, d, entries)
    assert report.unchanged == ["big.bin"] and report.copied == []


def test_paths_with_spaces_and_unicode(tmp_path):
    a, b, d = tmp_path / "a", tmp_path / "b", tmp_path / "drive"
    rel = "my data/ünï café.bin"
    make(a, rel, b"zz")
    entries = drive.push(a, d, [rel])
    assert drive.pull(b, d, entries).copied == [rel]


def test_no_temp_files_left_behind(tmp_path):
    a, b, d = tmp_path / "a", tmp_path / "b", tmp_path / "drive"
    make(a, "x.bin", b"1")
    entries = drive.push(a, d, ["x.bin"])
    drive.pull(b, d, entries)
    names = [p.name for p in list(d.rglob("*")) + list(b.rglob("*")) if p.is_file()]
    assert not any(n.endswith(".part") for n in names)

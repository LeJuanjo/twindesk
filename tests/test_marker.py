from syncproject import marker


def test_is_enabled_false_without_file(tmp_path):
    assert marker.is_enabled(tmp_path) is False


def test_write_read_roundtrip(tmp_path):
    marker.write(tmp_path, large_file_mb=20)
    assert marker.is_enabled(tmp_path) is True
    assert marker.read(tmp_path)["large_file_mb"] == 20


def test_read_defaults_threshold_50(tmp_path):
    (tmp_path / ".claude-sync").write_text("{}")
    assert marker.read(tmp_path)["large_file_mb"] == 50


def test_read_invalid_json_returns_defaults(tmp_path):
    (tmp_path / ".claude-sync").write_text("not json")
    assert marker.read(tmp_path)["large_file_mb"] == 50


def test_find_root_walks_up_to_marker(tmp_path):
    marker.write(tmp_path)
    sub = tmp_path / "src" / "deep"
    sub.mkdir(parents=True)
    assert marker.find_root(sub) == tmp_path
    assert marker.find_root(tmp_path) == tmp_path


def test_find_root_returns_start_when_no_marker(tmp_path):
    sub = tmp_path / "a"
    sub.mkdir()
    assert marker.find_root(sub) == sub


def test_auto_commit_defaults_on_and_roundtrips(tmp_path):
    (tmp_path / ".claude-sync").write_text("{}")
    assert marker.read(tmp_path)["auto_commit"] is True
    marker.write(tmp_path, auto_commit=False)
    assert marker.read(tmp_path)["auto_commit"] is False

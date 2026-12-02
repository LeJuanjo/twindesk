from syncproject import config


def test_load_defaults_when_missing(tmp_path):
    cfg = config.load(tmp_path / "nope.json")
    assert cfg["large_file_mb"] == 50
    assert cfg["drive_root"] is None


def test_save_load_roundtrip(tmp_path):
    p = tmp_path / "cfg.json"
    config.save({"large_file_mb": 10, "drive_root": "/x/y"}, p)
    cfg = config.load(p)
    assert cfg["large_file_mb"] == 10
    assert cfg["drive_root"] == "/x/y"


def test_env_var_overrides_default_path(tmp_path, monkeypatch):
    p = tmp_path / "elsewhere.json"
    monkeypatch.setenv("SYNC_PROJECT_CONFIG", str(p))
    config.save({"large_file_mb": 7, "drive_root": None})
    assert p.exists()
    assert config.load()["large_file_mb"] == 7

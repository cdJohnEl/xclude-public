"""Settings file handling for the tray app (runs on any OS)."""
import json

from app_settings import Settings, load_settings, save_settings
from screen_watcher import choose_action


def test_missing_or_broken_file_gives_defaults(tmp_path):
    assert load_settings(str(tmp_path / "none.json")) == Settings()
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert load_settings(str(bad)) == Settings()


def test_round_trip_and_unknown_keys_ignored(tmp_path):
    path = tmp_path / "s.json"
    save_settings(Settings(visual_threshold=0.8, required_strikes=3,
                           extra_protected_exes=[" OBS64.exe ", ""]), str(path))
    raw = json.loads(path.read_text())
    raw["something_old"] = 1
    path.write_text(json.dumps(raw))
    s = load_settings(str(path))
    assert s.visual_threshold == 0.8
    assert s.required_strikes == 3
    assert s.extra_protected_exes == ["obs64.exe"]


def test_out_of_range_values_are_clamped():
    s = Settings(visual_threshold=0.1, instant_threshold=0.2, required_strikes=0,
                 scan_interval_sec=0.0, ocr_every_n_ticks=0).clamp()
    assert s.visual_threshold == 0.5
    assert s.instant_threshold >= s.visual_threshold
    assert s.required_strikes == 1
    assert s.scan_interval_sec == 0.2
    assert s.ocr_every_n_ticks == 1


def test_guard_never_acts_on_its_own_windows():
    assert choose_action("xclude.exe", True, True) == "skip"
    assert choose_action("winword.exe", True, True, is_own_process=True) == "skip"


def test_settings_move_over_from_the_old_name(tmp_path):
    from app_settings import migrate_old_settings

    save_settings(Settings(required_strikes=4), str(tmp_path / "Shieldly" / "settings.json"))
    assert migrate_old_settings(str(tmp_path)) is True
    assert load_settings(str(tmp_path / "Xclude" / "settings.json")).required_strikes == 4
    assert not (tmp_path / "Shieldly").exists()
    # A second start leaves Xclude's own settings alone.
    save_settings(Settings(required_strikes=2), str(tmp_path / "Xclude" / "settings.json"))
    assert migrate_old_settings(str(tmp_path)) is False
    assert load_settings(str(tmp_path / "Xclude" / "settings.json")).required_strikes == 2

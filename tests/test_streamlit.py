from pathlib import Path

import pytest

streamlit_testing = pytest.importorskip("streamlit.testing.v1")


def test_streamlit_scans_folder_and_displays_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "example.txt").write_bytes(b"hello")
    monkeypatch.setattr("sys.argv", ["streamlit_app.py", str(tmp_path)])
    app_file = Path(__file__).parents[1] / "src" / "statsfolder" / "streamlit_app.py"
    app = streamlit_testing.AppTest.from_file(str(app_file), default_timeout=15).run()
    assert not app.exception
    app.sidebar.text_input[0].set_value(str(tmp_path))
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["5 B", "1", "0", "0"]
    assert len(app.dataframe) >= 3
    app.sidebar.text_input[0].set_value(str(tmp_path / "missing"))
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert len(app.error) == 1
    assert len(app.metric) == 0


def test_streamlit_include_patterns_and_recursive_size_sort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "z.exe").write_bytes(b"x" * 10)
    (tmp_path / "nested" / "note.txt").write_bytes(b"abc")
    (tmp_path / "a.exe").write_bytes(b"xx")
    (tmp_path / "other.txt").write_bytes(b"x" * 100)
    monkeypatch.setattr(
        "sys.argv",
        ["streamlit_app.py", str(tmp_path), "--include", "*.exe", "--sort", "size"],
    )
    app_file = Path(__file__).parents[1] / "src" / "statsfolder" / "streamlit_app.py"
    app = streamlit_testing.AppTest.from_file(str(app_file), default_timeout=15).run()
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["12 B", "2", "0", "0"]
    inventory = next(frame.value for frame in app.dataframe if "Kind" in frame.value.columns)
    assert list(inventory["Path"]) == ["nested/z.exe", "a.exe"]
    app.sidebar.text_area[1].set_value("nested/")
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["13 B", "2", "1", "0"]
    inventory = next(frame.value for frame in app.dataframe if "Kind" in frame.value.columns)
    assert list(zip(inventory["Path"], inventory["Bytes"], strict=True)) == [
        ("nested", 13),
        ("nested/z.exe", 10),
        ("nested/note.txt", 3),
    ]

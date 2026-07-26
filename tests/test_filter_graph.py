"""The ffmpeg filtergraph built from a resolved Timeline.

Asserted as structure rather than an exact string so the tests survive
formatting changes, but they do pin the filters that must be present: without
crop+scale there is no vertical output, and without sidechaincompress the music
bed sits on top of the dialogue.
"""

from __future__ import annotations

from elvideo.edit.render import Segment, Timeline, build_filter_graph


def _timeline(**kwargs) -> Timeline:
    tl = Timeline(segments=[Segment(0.0, 5.0, "beat_000"), Segment(10.0, 15.0, "beat_001")])
    for key, value in kwargs.items():
        setattr(tl, key, value)
    return tl


def test_graph_trims_and_concats_every_segment(tmp_path):
    graph, _, _ = build_filter_graph(_timeline(), 1280, 720, tmp_path)
    assert graph.count("]trim=") == 2      # ']' anchors it so 'atrim=' does not match
    assert graph.count("]atrim=") == 2
    assert "concat=n=2:v=1:a=0" in graph
    assert "concat=n=2:v=0:a=1" in graph


def test_graph_without_reframe_has_no_crop(tmp_path):
    graph, _, _ = build_filter_graph(_timeline(), 1280, 720, tmp_path)
    assert "crop=" not in graph


def test_reframe_adds_crop_and_scale_to_the_target_size(tmp_path):
    graph, _, _ = build_filter_graph(
        _timeline(reframe={"aspect": "9:16", "mode": "center"}), 1280, 720, tmp_path
    )
    assert "crop=404:720:438:0" in graph
    assert "scale=" in graph


def test_music_without_duck_mixes_but_does_not_sidechain(tmp_path):
    graph, _, _ = build_filter_graph(
        _timeline(music={"track": "bed.mp3", "gain_db": -18.0, "duck": False}),
        1280, 720, tmp_path,
    )
    assert "amix=" in graph
    assert "sidechaincompress" not in graph


def test_music_with_duck_sidechains_the_bed_under_the_dialogue(tmp_path):
    graph, _, _ = build_filter_graph(
        _timeline(music={"track": "bed.mp3", "gain_db": -18.0, "duck": True}),
        1280, 720, tmp_path,
    )
    assert "sidechaincompress" in graph
    assert "amix=" in graph


def test_music_gain_is_applied_to_the_bed(tmp_path):
    graph, _, _ = build_filter_graph(
        _timeline(music={"track": "bed.mp3", "gain_db": -20.0, "duck": False}),
        1280, 720, tmp_path,
    )
    assert "volume=-20.0dB" in graph


def test_captions_are_written_and_burned(tmp_path):
    tl = _timeline()
    tl.captions = [{"t0": 0.0, "t1": 2.0, "text": "hello, world", "style": "plain",
                    "source": (0.0, 2.0)}]
    graph, _, _ = build_filter_graph(tl, 1280, 720, tmp_path)
    assert "subtitles=" in graph
    ass = (tmp_path / "captions.ass").read_text()
    assert "hello, world" in ass


def test_overlay_uses_a_textfile_so_punctuation_needs_no_escaping(tmp_path):
    tl = _timeline()
    tl.overlays = [{"t0": 0.0, "t1": 2.0, "text": "from £22,500", "position": "top",
                    "style": "cta", "source": (0.0, 2.0)}]
    graph, _, _ = build_filter_graph(tl, 1280, 720, tmp_path)
    assert "drawtext=" in graph
    assert (tmp_path / "overlay_000.txt").read_text() == "from £22,500"


def test_graph_returns_the_final_video_and_audio_labels(tmp_path):
    graph, vlabel, alabel = build_filter_graph(_timeline(), 1280, 720, tmp_path)
    assert f"[{vlabel}]" in graph
    assert f"[{alabel}]" in graph

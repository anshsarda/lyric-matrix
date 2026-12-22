from lyric_matrix.services.playback import PlaybackState, Track

SONG = Track("a", "Song", "Artist", "Album", 200_000)
OTHER = Track("b", "Other", "Artist", "Album", 200_000)


def test_position_moves_between_polls(clock):
    state = PlaybackState(clock)
    state.apply_poll(SONG, 10_000, True)
    clock.now += 0.7
    assert abs(state.snapshot().position_ms - 10_700) < 1


def test_half_the_round_trip_is_accounted_for(clock):
    state = PlaybackState(clock)
    state.apply_poll(SONG, 10_000, True, round_trip=0.2)
    assert abs(state.snapshot().position_ms - 10_100) < 1


def test_small_drift_eases_and_large_drift_jumps(clock):
    state = PlaybackState(clock)
    state.apply_poll(SONG, 10_000, True)
    clock.now += 1
    assert state.apply_poll(SONG, 11_100, True) is False
    assert 11_000 < state.snapshot().position_ms < 11_050
    clock.now += 1
    assert state.apply_poll(SONG, 60_000, True) is True      # a seek
    assert abs(state.snapshot().position_ms - 60_000) < 1


def test_pause_freezes_position_and_times_the_gap(clock):
    state = PlaybackState(clock)
    state.apply_poll(SONG, 5_000, True)
    clock.now += 1
    state.apply_poll(SONG, 6_000, False)
    clock.now += 4
    now = state.snapshot()
    assert not now.is_playing
    assert now.position_ms == 6_000
    assert now.stopped_for == 4


def test_track_change_reanchors(clock):
    state = PlaybackState(clock)
    state.apply_poll(SONG, 100_000, True)
    clock.now += 1
    assert state.apply_poll(OTHER, 300, True) is True
    assert state.snapshot().track.id == "b"
    assert abs(state.snapshot().position_ms - 300) < 1


def test_nothing_ever_played(clock):
    state = PlaybackState(clock)
    state.apply_poll(None, 0, False)
    now = state.snapshot()
    assert now.track is None and now.stopped_for == float("inf")


def test_position_stops_at_the_end(clock):
    state = PlaybackState(clock)
    state.apply_poll(SONG, 199_500, True)
    clock.now += 5
    assert state.snapshot().position_ms == 200_000

import pytest

from referee.facts import (
    DEFAULT_RAM_MAP, KART_FIELDS, RAM_MAP_PATH, TELEMETRY_FIELDS, Phase, RamEntry, accepts_input, load_ram_map,
    read_facts, telemetry_row,
)

ITEM = {"mushroom": 0, "feather": 1, "green_shell": 4, "lightning": 8}
BOX = {"empty": 0, "roulette": 0xA0, "held": 0xC0}


def ram_with(**values) -> bytes:
    """128 KB of work RAM with the named map entries set (little-endian, two's complement)."""
    ram = bytearray(0x20000)
    for name, v in values.items():
        e = DEFAULT_RAM_MAP[name]
        ram[e.offset : e.offset + e.width] = (v % (1 << (8 * e.width))).to_bytes(e.width, "little")
    return bytes(ram)


RACING = {"phase": 6, "p1_lap": 128, "p2_lap": 128, "p2_driver": 2}


def test_entry_encodings():
    ram = bytes([0x99, 0x00, 0xFE, 0xFF, 9, 0, 4, 0])
    assert RamEntry(0, 1, "bcd").value(ram) == 99
    assert RamEntry(2, 2).value(ram) == 0xFFFE
    assert RamEntry(2, 2, signed=True).value(ram) == -2
    assert RamEntry(4, 2, "digits", digits=2).value(ram) == 94
    assert RamEntry(4, 2, map={9: "nine"}).name(ram) == "nine"
    assert RamEntry(6, 2, map={9: "nine"}).name(ram) == "unknown:4"


def test_race_fields():
    ram = ram_with(**{**RACING, "p1_lap": 130, "p2_lap": 131}, time_min=0x01, time_s=0x23, time_cs=0x45, p1_x=928, p1_y=571, p1_heading=0xC000,
                   p1_speed=-16, p1_place=2, p1_coins=17, p1_item=ITEM["green_shell"],
                   p1_item_box=BOX["held"], p2_x=944, p2_y=500, p2_speed=950, p2_place=0, p2_coins=3,
                   p2_item=ITEM["lightning"], p2_item_box=BOX["roulette"])  # fmt: skip
    f = read_facts(ram, "race", "mario_circuit_1")
    assert (f.mode, f.course, f.laps_total, f.race_time_cs, f.phase) == ("race", "mario_circuit_1", 5, 8345, Phase.RACING)
    p1, p2 = f.p1, f.p2
    assert (p1.driver, p1.x, p1.y, p1.heading, p1.speed) == ("mario", 928, 571, 0xC000, -16)
    assert (p1.lap, p1.place, p1.coins, p1.item, p1.balloons, p1.state, p1.finished) == (3, 2, 17, "green_shell", None, "driving", False)
    assert (p2.driver, p2.lap, p2.place, p2.coins, p2.item) == ("luigi", 4, 1, 3, "roulette")


def test_item_none_when_the_box_is_empty():
    f = read_facts(ram_with(**RACING, p1_item=ITEM["mushroom"], p1_item_box=BOX["empty"]), "race", "mario_circuit_1")
    assert f.p1.item is None
    f = read_facts(ram_with(**RACING, p1_item=ITEM["mushroom"], p1_item_box=BOX["held"]), "race", "mario_circuit_1")
    assert f.p1.item == "mushroom"


@pytest.mark.parametrize("raw, lap", [(127, 1), (126, 1), (128, 1), (129, 2), (132, 5), (133, 5)])
def test_lap_from_the_counter(raw, lap):
    assert read_facts(ram_with(**{**RACING, "p1_lap": raw}), "race", "mario_circuit_1").p1.lap == lap


def test_finishing_ends_the_race():
    f = read_facts(ram_with(**{**RACING, "p2_lap": 133}), "race", "donut_plains_1")
    assert f.p2.finished and f.p2.state == "finished" and not f.p1.finished
    assert f.phase == Phase.OVER


def test_countdown():
    f = read_facts(ram_with(phase=4, p1_lap=127, p2_lap=127), "race", "mario_circuit_1")
    assert f.phase == Phase.COUNTDOWN and f.p1.lap == 1 and f.race_time_cs == 0


@pytest.mark.parametrize("motion, hit, skid, state", [
    (0, 0, 0, "driving"), (2, 0x80, 0, "airborne"), (4, 0, 0, "fallen"), (8, 0, 0, "fallen"),
    (12, 0, 0, "rescued"), (14, 0, 0, "rescued"), (0, 3, 0, "spun_out"), (0, 2, 0, "spun_out"),
    (0, 0, 12, "spun_out"), (0, 0, 16, "spun_out"), (0, 0, 28, "driving"), (0, 0, 2, "driving"),
    (2, 0xA0, 24, "airborne"), (0, 0x20, 0, "driving"), (2, 0xA3, 0, "spun_out"),
])
def test_kart_state(motion, hit, skid, state):
    f = read_facts(ram_with(**RACING, p1_motion=motion, p1_hit=hit, p1_skid=skid), "race", "mario_circuit_1")
    assert f.p1.state == state


def test_legacy_feather_facts_are_available_for_historical_tapes():
    ram = ram_with(**RACING, p1_motion=0, p1_hit=0x20)
    assert read_facts(ram, "race", "mario_circuit_1", version=1).p1.state == "spun_out"
    assert read_facts(ram, "race", "mario_circuit_1", version=2).p1.state == "driving"


def test_unknown_facts_version_is_refused():
    with pytest.raises(ValueError, match="facts version"):
        read_facts(ram_with(**RACING), "race", "mario_circuit_1", version=99)


@pytest.mark.parametrize("raw, popped, balloons", [(1, 0, 3), (2, 4, 2), (1, 4, 1), (0, 4, 0), (0, 0, 0)])
def test_battle_balloons(raw, popped, balloons):
    f = read_facts(ram_with(phase=6, p2_balloons=raw, p2_popped=popped, p1_balloons=1, p2_driver=2), "battle", "battle_course_2")
    assert f.p2.balloons == balloons and f.p1.balloons == 3
    assert (f.p1.lap, f.p1.place, f.p1.coins, f.laps_total) == (None, None, None, None)
    assert f.phase == (Phase.OVER if balloons == 0 else Phase.RACING)
    assert not f.p2.finished


def test_to_json_keys():
    j = read_facts(ram_with(**RACING), "race", "mario_circuit_1").to_json()
    assert set(j) == {"mode", "course", "laps_total", "race_time_cs", "phase", "p1", "p2"}
    assert j["phase"] == "racing"
    assert set(j["p1"]) == {"driver", "x", "y", "heading", "speed", "lap", "place", "coins", "item", "balloons",
                            "state", "finished"}  # fmt: skip


def test_telemetry_row():
    f = read_facts(ram_with(**RACING, p1_x=10, p2_x=20, time_s=0x02), "race", "mario_circuit_1")
    row = telemetry_row(77, f)
    assert len(row) == 2 + 2 * len(KART_FIELDS) == len(TELEMETRY_FIELDS)
    assert row[:2] == [77, 200]
    assert row[TELEMETRY_FIELDS.index("p1_x")] == 10 and row[TELEMETRY_FIELDS.index("p2_x")] == 20
    assert "driver" not in KART_FIELDS


def test_accepts_input():
    assert accepts_input(Phase.COUNTDOWN) and accepts_input(Phase.RACING) and not accepts_input(Phase.OVER)


def test_missing_entry_refused(tmp_path):
    path = tmp_path / "map.toml"
    path.write_text(RAM_MAP_PATH.read_text().replace("[p2_lap]", "[p2_lap_renamed]"))
    with pytest.raises(ValueError, match="p2_lap"):
        load_ram_map(path)


def test_unknown_phase_is_racing_and_warned_once(caplog):
    import referee.facts as facts_mod
    facts_mod._warned_phases.clear()
    ram = ram_with(**{**RACING, "phase": 77})
    with caplog.at_level("WARNING", logger="referee.facts"):
        assert read_facts(ram, "race", "mario_circuit_1").phase == Phase.RACING
        assert read_facts(ram, "race", "mario_circuit_1").phase == Phase.RACING
        read_facts(ram_with(**{**RACING, "phase": 78}), "race", "mario_circuit_1")
    msgs = [r.getMessage() for r in caplog.records if "unknown phase" in r.getMessage()]
    assert len(msgs) == 2 and "unknown:77" in msgs[0] and "unknown:78" in msgs[1]

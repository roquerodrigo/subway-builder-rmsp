from shapely.geometry import Point, box

from rmsp.building_tags import is_described, kept_tags, match_tags, merged


def test_is_described_needs_a_building_and_a_describing_key():
    assert is_described({"building": "yes", "name": "Edifício Copan"})
    assert is_described({"building": "retail", "shop": "mall"})
    assert not is_described({"building": "yes", "levels": "3"})
    assert not is_described({"name": "Praça da Sé"})


def test_kept_tags_drops_unlisted_keys():
    assert kept_tags({"building": "yes", "name": "Copan", "building:levels": "38"}) == {
        "building": "yes",
        "name": "Copan",
    }


def test_merged_prefers_the_named_entry_and_keeps_the_other_keys():
    assert merged({"addr:street": "Avenida Ipiranga"}, {"name": "Copan"}) == {
        "name": "Copan",
        "addr:street": "Avenida Ipiranga",
    }


def test_match_tags_picks_the_smallest_containing_building():
    buildings = [(10, box(0, 0, 10, 10)), (20, box(2, 2, 4, 4))]
    tags = match_tags(
        buildings,
        [
            ({"building": "yes", "name": "Inner"}, Point(3, 3)),
            ({"building": "yes", "name": "Outer"}, Point(8, 8)),
            ({"building": "yes", "name": "Outside"}, Point(50, 50)),
        ],
    )
    assert tags == {
        20: {"building": "yes", "name": "Inner"},
        10: {"building": "yes", "name": "Outer"},
    }

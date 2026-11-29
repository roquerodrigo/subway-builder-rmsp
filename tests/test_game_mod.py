import json

from rmsp import game_mod


def test_city_carries_what_the_game_and_the_city_select_read():
    city = game_mod.city(1_234_567)
    assert city["code"] == "RMSP"
    assert city["population"] == 1_234_567
    assert city["country"] == "BR"
    assert city["difficulty"] in {"very-easy", "easy", "medium", "hard", "very-hard"}
    assert set(city["initialViewState"]) == {"latitude", "longitude", "zoom", "bearing"}


def test_manifest_requires_game_1_8():
    manifest = game_mod.manifest("6.0.0")
    assert manifest["id"] == "rmsp"
    assert manifest["version"] == "6.0.0"
    assert manifest["main"] == "index.js"
    assert manifest["dependencies"] == {"subway-builder": ">=1.8.0"}


def test_script_registers_the_city_and_its_tab():
    script = game_mod.script(42)
    city_literal = script.split("api.registerCity(", 1)[1].split(");\n", 1)[0]
    assert json.loads(city_literal) == game_mod.city(42)
    assert 'api.cities.registerTab({"id": "BR"' in script
    assert '"cityCodes": ["RMSP"]' in script


def test_city_points_the_preview_at_an_embedded_webp():
    city = game_mod.city(42, b"RIFF\x00\x00\x00\x00WEBP")
    assert city["mapImageUrl"] == "data:image/webp;base64,UklGRgAAAABXRUJQ"
    assert "mapImageUrl" not in game_mod.city(42)


def test_script_swaps_the_country_code_placeholder_for_its_flag():
    script = game_mod.script(42)
    assert 'const code = "BR";' in script
    assert "MutationObserver" in script
    assert 'viewBox=\\"0 0 513 342\\"' in script


def test_country_without_a_flag_gets_no_patch():
    assert game_mod.flag_patch("XX") == ""

from pathlib import Path


WEB_ROOT = Path(__file__).resolve().parents[1] / "web"


def test_web_has_no_mapping_or_navigation_workspace():
    index = (WEB_ROOT / "index.html").read_text(encoding="utf-8")
    for marker in (
        'id="view-map"',
        "地图管理",
        "导航管理",
        "SLAM & PATROL",
        "实时建图",
        "航点巡航",
    ):
        assert marker not in index


def test_web_javascript_has_no_mapping_or_navigation_requests():
    script = (WEB_ROOT / "app.js").read_text(encoding="utf-8")
    for marker in (
        "/api/navigation",
        "/api/slam",
        "/robot-api/navigation",
        "refreshMap",
        "startPatrol",
        "waypointForm",
    ):
        assert marker not in script

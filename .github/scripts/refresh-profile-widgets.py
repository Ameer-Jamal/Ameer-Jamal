"""Save the latest valid images produced by the profile's Vercel services."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

SVG = "{http://www.w3.org/2000/svg}"
ElementTree.register_namespace("", SVG[1:-1])

ASSETS = Path(__file__).resolve().parents[2] / "Assets" / "widgets"
STATS = "https://github-readme-stats-rosy-delta-12.vercel.app/api"
ACTIVITY = "https://ameer-readme-activity-graph-ge9y.vercel.app/graph"
STATS_STYLE = {
    "username": "Ameer-Jamal",
    "border_radius": 16,
    "disable_animations": "true",
    "title_color": "7DD3FC",
    "text_color": "C8D5E6",
    "icon_color": "A78BFA",
    "bg_color": "070D18",
    "border_color": "243247",
}
ACTIVITY_STYLE = {
    "username": "Ameer-Jamal",
    "bg_color": "070D18",
    "color": "C8D5E6",
    "line": "38BDF8",
    "point": "A78BFA",
    "area": "true",
    "area_color": "1D4ED8",
    "border_color": "243247",
    "radius": 16,
}
PROJECTS = {
    "material-dark": "ChatGpt-Material-Dark",
    "localpilot": "localPilot",
    "repolens": "RepoLens",
    "readable-sql": "readableSQL",
    "remove-image-bg": "RemoveImageBG",
    "pingpoint": "PingPoint",
}
WIDGETS = {
    name: (
        f"{STATS}/pin/",
        {**STATS_STYLE, "repo": repo, "show_owner": "false", "show_icons": "true"},
        repo,
    )
    for name, repo in PROJECTS.items()
}
WIDGETS.update(
    stats=(
        STATS,
        {**STATS_STYLE, "show_icons": "true", "include_all_commits": "true", "count_private": "true", "hide_rank": "true"},
        "GitHub Stats",
    ),
    languages=(
        f"{STATS}/top-langs/",
        {**STATS_STYLE, "layout": "compact", "langs_count": 10},
        "Most Used Languages",
    ),
    activity=(ACTIVITY, {**ACTIVITY_STYLE, "custom_title": "Contribution Activity"}, "Contribution Activity"),
)


def fetch_svg(endpoint, params, expected):
    request = Request(
        f"{endpoint}?{urlencode(params)}",
        headers={"Accept": "image/svg+xml", "User-Agent": "Ameer-Jamal-profile-widget-refresh"},
    )
    with urlopen(request, timeout=20) as response:
        if response.headers.get_content_type() != "image/svg+xml":
            raise ValueError("unexpected content type")
        payload = response.read(256_001)
    if len(payload) > 256_000 or b"<!DOCTYPE" in payload.upper():
        raise ValueError("unexpected SVG payload")
    svg = ElementTree.fromstring(payload)
    text = " ".join(svg.itertext())
    if svg.tag != f"{SVG}svg" or expected.casefold() not in text.casefold():
        raise ValueError(f"SVG is missing its expected label: {expected}")
    for element in svg.iter():
        if not element.tag.startswith(SVG) or element.tag in {f"{SVG}script", f"{SVG}foreignObject"}:
            raise ValueError("unexpected SVG element")
        for attribute in element.attrib:
            if attribute.lower().startswith("on"):
                raise ValueError("unexpected SVG event handler")
    return b"\n".join(line.rstrip() for line in payload.strip().splitlines()) + b"\n"


def mobile_activity(payload):
    """Retain the Vercel graph data while laying out its axes for a narrow screen."""
    svg = ElementTree.fromstring(payload)
    if svg.get("viewBox") != "0 0 900 300":
        raise ValueError("unrecognized activity graph dimensions")
    svg.set("width", "480")
    svg.set("viewBox", "0 0 480 300")
    frame = svg.find(f"{SVG}rect")
    group = svg.find(f"{SVG}g")
    title = svg.find(f"{SVG}text")
    if frame is None or group is None or title is None or group.find(f"{SVG}polyline") is None:
        raise ValueError("unrecognized activity graph elements")
    frame.set("width", "478")

    def compact_x(value):
        return f"{48 + (float(value) - 54) * 398 / 820:.2f}"

    ticks = [
        label for label in group.findall(f"{SVG}text")
        if label.get("text-anchor") == "middle"
    ]
    for label in ticks[1::2]:
        if label is not ticks[-1]:
            group.remove(label)

    for element in group:
        for attribute in ("x", "x1", "x2", "cx"):
            if attribute in element.attrib:
                element.set(attribute, compact_x(element.get(attribute)))
        if "points" in element.attrib:
            coordinates = [point.split(",") for point in element.get("points").split()]
            element.set("points", " ".join(f"{compact_x(x)},{y}" for x, y in coordinates))
        if element.tag == f"{SVG}text":
            element.set("font-size", "18")
    title.attrib.update({"x": "48", "font-size": "25"})
    return ElementTree.tostring(svg, encoding="utf-8") + b"\n"


def save_widget(target, payload):
    if not target.is_file() or target.read_bytes() != payload:
        target.write_bytes(payload)
        print(f"{target.stem}: refreshed")


def refresh(item):
    name, (endpoint, params, expected) = item
    target = ASSETS / f"{name}.svg"
    mobile_target = ASSETS / "activity-mobile.svg"
    try:
        payload = fetch_svg(endpoint, params, expected)
        if name == "activity":
            save_widget(mobile_target, mobile_activity(payload))
    except (OSError, ValueError, ElementTree.ParseError) as error:
        kept = target.is_file() and (name != "activity" or mobile_target.is_file())
        print(f"{name}: {'kept existing image' if kept else 'no image available'} ({error})")
        return kept

    save_widget(target, payload)
    return True


if __name__ == "__main__":
    ASSETS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(refresh, WIDGETS.items()))
    raise SystemExit(0 if all(results) else 1)

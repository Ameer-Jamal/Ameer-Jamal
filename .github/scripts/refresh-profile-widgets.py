"""Save the latest valid images produced by the profile's Vercel services."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from featured_projects import featured_markup, list_repositories, select_projects

SVG = "{http://www.w3.org/2000/svg}"
ElementTree.register_namespace("", SVG[1:-1])

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "Assets" / "widgets"
README = ROOT / "README.md"
FEATURED_START = "<!-- featured-projects:start -->"
FEATURED_END = "<!-- featured-projects:end -->"
STATS = "https://github-readme-stats-rosy-delta-12.vercel.app/api"
ACTIVITY = "https://ameer-readme-activity-graph-ge9y.vercel.app/graph"
STATS_STYLE = {
    "username": "Ameer-Jamal",
    "border_radius": 16,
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
WIDGETS = dict(
    stats=(
        STATS,
        {**STATS_STYLE, "show_icons": "true", "include_all_commits": "true", "count_private": "true", "hide_rank": "true"},
        "GitHub Stats",
    ),
    languages=(
        f"{STATS}/top-langs/",
        {**STATS_STYLE, "layout": "compact", "langs_count": 10, "exclude_repo": "codex-android"},
        "Most Used Languages",
    ),
    activity=(ACTIVITY, {**ACTIVITY_STYLE, "custom_title": "Contribution Activity"}, "Contribution Activity"),
)

MORE_PROJECTS = {
    "remove-image-bg": "RemoveImageBG",
    "pingpoint": "PingPoint",
    "readable-sql": "readableSQL",
}
WIDGETS.update({
    slug: (
        f"{STATS}/pin/",
        {**STATS_STYLE, "repo": name, "show_owner": "false", "show_icons": "true"},
        name,
    )
    for slug, name in MORE_PROJECTS.items()
})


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
    if endpoint.startswith(STATS):
        # The pin service disables motion even when the request omits that option.
        instant = b"* { animation-duration: 0s !important; animation-delay: 0s !important; }"
        reduced = b"@media (prefers-reduced-motion: reduce) { " + instant + b" }"
        payload = payload.replace(instant, b"").replace(b"</style>", reduced + b"\n        </style>", 1)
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


def refresh_featured():
    readme = README.read_text(encoding="utf-8")
    before, marker, rest = readme.partition(FEATURED_START)
    previous, end, after = rest.partition(FEATURED_END)
    if not marker or not end or FEATURED_START in rest or FEATURED_END in after:
        raise ValueError("README must contain exactly one featured-projects block")

    def fetch_project(project):
        name = project["name"]
        params = {**STATS_STYLE, "repo": name, "show_owner": "false", "show_icons": "true"}
        return fetch_svg(f"{STATS}/pin/", params, name)

    try:
        projects = select_projects(list_repositories())
        if not projects:
            raise ValueError("public repo list produced no eligible projects")
        with ThreadPoolExecutor(max_workers=4) as pool:
            payloads = list(pool.map(fetch_project, projects))
    except (OSError, RuntimeError, ValueError, ElementTree.ParseError) as error:
        print(f"featured projects: kept existing section ({error})")
        return bool(previous.strip())

    # Fetch the whole set before changing either the displayed cards or their links.
    for index, payload in enumerate(payloads, start=1):
        save_widget(ASSETS / f"featured-{index}.svg", payload)

    updated = f"{before}{marker}\n{featured_markup(projects)}\n{end}{after}"
    if updated != readme:
        README.write_text(updated, encoding="utf-8")
        print("README: refreshed featured projects")
    return True


if __name__ == "__main__":
    ASSETS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(refresh, WIDGETS.items()))
    featured = refresh_featured()
    raise SystemExit(0 if all(results) and featured else 1)

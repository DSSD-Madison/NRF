#!/usr/bin/env python3
"""Small demo of Will's task: find DNR sites and put their locations on a map.

    python -m pip install "shapely>=2,<3"
    python nrf_locations_demo.py --open

The inputs are three sample site names, not a grants spreadsheet. Each name
is looked up in Wisconsin DNR's public ArcGIS service. The site's parcel
polygons are combined and an interior point is used for its map marker.

The only output is nrf_demo_output/map.html. It contains Leaflet 1.9.4 and a
Wisconsin outline. The demo uses this geographic outline as its background,
without requesting street-map tiles. The generated HTML works offline.

Running this Python script needs internet access and the Shapely package.
No API key or required arguments. The generated HTML can be opened directly
in a browser. For React integration, use the same GeoJSON point features in
React Leaflet; GeoJSON is [longitude, latitude], Leaflet centers are [lat, lon].

This only demonstrates location lookup and placement. All dots have the same
size and color. An interior point represents the site, not an exact work area.
Sources: Wisconsin DNR public GIS; U.S. Census TIGERweb state boundary;
https://leafletjs.com/reference-1.9.4.html
"""

import argparse
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import webbrowser

try:
    from shapely.geometry import shape
    from shapely.ops import unary_union
except ImportError:
    raise SystemExit('Install Shapely: python -m pip install "shapely>=2,<3"')


SAMPLE_SITES = [
    ("Governor Dodge State Park", "park"),
    ("Wyalusing State Park", "park"),
    ("Parfrey's Glen", "sna"),
]

DNR = "https://dnrmaps.wi.gov/arcgis/rest/services/LF_DML/"
LAYERS = {
    "park": (DNR + "LF_AGOL_STAGING_WTM_Ext/MapServer/0/query", "PROP_NAME", "PROP_CODE"),
    "sna": (DNR + "ER_DNR_NA_StateNaturalAreas_WTM/MapServer/2/query", "SNA_NAME", "SNA_NO"),
}
STATE_URL = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/0/query"
LEAFLET_URL = "https://unpkg.com/leaflet@1.9.4/dist/"


def download(url):
    request = Request(url, headers={"User-Agent": "NRF-location-demo/1.0"})
    with urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def query(url, **parameters):
    data = json.loads(download(url + "?" + urlencode(parameters)))
    if "error" in data:
        raise ValueError(f"GIS query failed: {data['error']}")
    if data.get("exceededTransferLimit") or data.get("properties", {}).get("exceededTransferLimit"):
        raise ValueError("This sample query was truncated; pagination would be needed for this site.")
    if not data.get("features"):
        raise ValueError("No matching location was returned by the GIS service.")
    return data


def find_site(name, kind):
    url, name_field, id_field = LAYERS[kind]
    # Escape apostrophes in a name before placing it in the ArcGIS WHERE clause.
    escaped_name = name.upper().replace("'", "''")
    data = query(url, where=f"UPPER({name_field}) = '{escaped_name}'",
                 outFields=f"{name_field},{id_field}", returnGeometry="true",
                 outSR=4326, f="geojson")
    ids = {feature["properties"][id_field] for feature in data["features"]}
    if len(ids) != 1:
        raise ValueError(f"More than one DNR site matched {name}; choose a site ID.")
    # One site can have several parcel records. Combine them into one geometry.
    boundary = unary_union([shape(f["geometry"]) for f in data["features"]])
    point = boundary.representative_point()
    if point.is_empty or not boundary.contains(point):
        raise ValueError(f"Could not find a point inside {name}.")
    print(f"{name}: latitude {point.y:.5f}, longitude {point.x:.5f}")
    return {"type": "Feature", "properties": {"name": name, "site_type": kind},
            "geometry": {"type": "Point", "coordinates": [point.x, point.y]}}


HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Location mapping demo</title>
<style>__LEAFLET_CSS__
body{max-width:1050px;margin:24px auto;padding:0 16px;font:15px/1.5 Arial,sans-serif}
h1{font-size:22px;margin:0 0 6px}p{margin:0 0 12px}
#map{height:70vh;min-height:420px;background:#e9edf0;border:1px solid #bbb}
#status{font-size:12px;color:#555;margin-top:8px}
</style></head><body>
<h1>Location mapping demo</h1>
<p>Three sample DNR sites. Click a dot to see its name.</p>
<div id="map" aria-label="Wisconsin map with three sample locations"></div>
<p id="status">Site locations: Wisconsin DNR. State outline: U.S. Census Bureau.</p>
<script>__LEAFLET_JS__
</script>
<script id="locations" type="application/json">__POINTS__</script>
<script id="wisconsin" type="application/json">__WISCONSIN__</script>
<script>
const locations = JSON.parse(document.getElementById('locations').textContent);
const wisconsin = JSON.parse(document.getElementById('wisconsin').textContent);
const map = L.map('map');
// Use embedded geography so the demo does not depend on a tile server.
const outline = L.geoJSON(wisconsin, {
  style: {color:'#555', weight:1.5, fillColor:'#faf8ef', fillOpacity:1},
  interactive:false, attribution:'State outline: U.S. Census Bureau'
}).addTo(map);
map.fitBounds(outline.getBounds(), {padding:[15,15]});

L.geoJSON(locations, {
  pointToLayer:(feature,latlng) => L.circleMarker(latlng, {
    radius:7, color:'#174b8b', weight:1, fillColor:'#2878ce', fillOpacity:0.9
  }),
  onEachFeature:(feature,layer) => {
    const label = document.createElement('span');
    label.textContent = feature.properties.name;
    layer.bindPopup(label);
  },
  attribution:'Site locations: Wisconsin DNR'
}).addTo(map);
</script></body></html>
"""


def build_html(locations, wisconsin, leaflet_css, leaflet_js):
    def embedded_json(data):
        return json.dumps(data, allow_nan=False).replace("<", "\\u003c")
    return (HTML.replace("__LEAFLET_CSS__", leaflet_css)
            .replace("__LEAFLET_JS__", leaflet_js)
            .replace("__POINTS__", embedded_json(locations))
            .replace("__WISCONSIN__", embedded_json(wisconsin)))


def main():
    parser = argparse.ArgumentParser(description="Put three sample DNR locations on a map.")
    parser.add_argument("--open", action="store_true", help="open the map in a browser")
    args = parser.parse_args()
    locations = {"type": "FeatureCollection", "features": [find_site(*site) for site in SAMPLE_SITES]}
    # A simplified state boundary is enough geographic context for this demo.
    wisconsin = query(STATE_URL, where="STUSAB='WI'", outFields="NAME", outSR=4326,
                      returnGeometry="true", maxAllowableOffset=0.005, f="geojson")
    html = build_html(locations, wisconsin,
                      download(LEAFLET_URL + "leaflet.css"), download(LEAFLET_URL + "leaflet.js"))
    output = Path("nrf_demo_output/map.html").resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
    print(f"Created {output}")
    if args.open:
        webbrowser.open(output.as_uri())


if __name__ == "__main__":
    main()

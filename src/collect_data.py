# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "geopandas",
#     "requests",
# ]
# ///

import geopandas as gpd
import requests
from pyogrio.errors import DataSourceError

# -----------------------------
# URLs
# -----------------------------

MARTA_GEOJSON = (
    "https://services5.arcgis.com/"
    "buITjRsK0rZsAXbQ/arcgis/rest/services/"
    "MARTA_Stops/FeatureServer/0/query"
    "?where=1%3D1"
    "&outFields=*"
    "&f=geojson"
)

ACS_SERVICE = (
    "https://services1.arcgis.com/"
    "Ug5xGQbHsD8zuZzM/arcgis/rest/services/"
    "ACS%202024%20Demographic%20RaceEth/FeatureServer"
)

# -----------------------------
# Load MARTA stops
# -----------------------------

stops = gpd.read_file(MARTA_GEOJSON)

print(f"Loaded {len(stops)} MARTA stops")

# -----------------------------
# Discover demographic layers
# -----------------------------

service_json = requests.get(
    f"{ACS_SERVICE}?f=pjson"
).json()

layers = service_json["layers"]

print("\nFound layers:")
for layer in layers:
    print(layer["id"], layer["name"])

# -----------------------------
# Helper: identify GEOID field
# -----------------------------

GEOID_CANDIDATES = [
    "GEOID",
    "GEOIDFQ",
    "ID",
    "AREAID",
    "SOURCE_ID",
    "FIPS",
]

# -----------------------------
# Process each layer
# -----------------------------

for layer in layers:

    layer_id = layer["id"]
    layer_name = layer["name"]

    print(f"\nProcessing: {layer_name}")

    geojson_url = (
        f"{ACS_SERVICE}/{layer_id}/query"
        "?where=1%3D1"
        "&outFields=*"
        "&f=geojson"
    )

    try:
        polygons = gpd.read_file(geojson_url)

        if len(polygons) == 0:
            continue

        if stops.crs == None:
            continue

        polygons = polygons.to_crs(stops.crs)

        # -------------------------
        # Find GEOID column
        # -------------------------

        geoid_field = None

        for candidate in GEOID_CANDIDATES:
            if candidate in polygons.columns:
                geoid_field = candidate
                break

        if geoid_field is None:
            geoid_like = [
                c
                for c in polygons.columns
                if "geo" in c.lower()
                or "id" in c.lower()
            ]

            if geoid_like:
                geoid_field = geoid_like[0]

        if geoid_field is None:
            print(
                f"Skipping {layer_name}: "
                "could not identify GEOID field"
            )
            continue

        # -------------------------
        # Spatial join
        # -------------------------

        stops_geometry = stops[["geometry"]]
        polygons_geometry = polygons[[geoid_field, "geometry"]]

        if not isinstance(stops_geometry, gpd.GeoDataFrame):
            continue

        if not isinstance(polygons_geometry, gpd.GeoDataFrame):
            continue

        joined = gpd.sjoin(
            stops_geometry,
            polygons_geometry,
            predicate="within",
            how="left",
        )

        new_col = (
            layer_name
            .lower()
            .replace(" ", "_")
            .replace("/", "_")
            + "_geoid"
        )

        stops[new_col] = joined[geoid_field].values

        print(
            f"Added column: {new_col}"
        )

    except (
        DataSourceError,
        ValueError,
        TypeError,
        KeyError,
    ) as ex:
        print(
            f"Layer failed: {layer_name}"
        )
        print(ex)

# -----------------------------
# Save result
# -----------------------------

stops.to_file(
    "marta_stops_with_demographic_geoids.geojson",
    driver="GeoJSON"
)

stops.drop(
    columns="geometry"
).to_csv(
    "marta_stops_with_demographic_geoids.csv",
    index=False
)

print("\nDone.")

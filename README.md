# DATA-404-01

Pharmacy access analysis for Atlanta's NSAs (Neighborhood Statistical Areas).

- `mise run collect` — pull MARTA stops with demographic GEOIDs
- `mise run pharmacies` — build all data files below

Distances are in miles. Pharmacies are identified everywhere by `name` plus
OSM `type/id` (e.g. `node/9176612021`) and come from OpenStreetMap. Transit
distances ride the MARTA GTFS network with at most 2 transfers; walking
distances follow the OSM street network. Caches live in `data/cache/`
(gitignored).

## data/nsa_pharmacy_access.csv

One row per NSA (City of Atlanta). Two access models are reported:

- **Centroid model** — nearest pharmacy by straight line from the NSA
  representative point, with bus/rail trips to it from stops within ¼ mile
  of that point.
- **Intersection model** — every intersection in the NSA has its own
  nearest pharmacy per mode; best/avg/worst summarize them. Generally the
  best- and worst-case intersections have different pharmacies.

| Column | Meaning |
| --- | --- |
| `nsa_name` | NSA name (e.g. `NSA I03`); join key across tables |
| `tot_pop_2024` | ACS 2024 total population |
| `pharmacy_count` | pharmacies whose point falls inside the NSA |
| `nearest_pharmacy_name`, `nearest_pharmacy_osm` | straight-line-nearest pharmacy (centroid model) |
| `straight_line_mi` | straight-line distance to it |
| `bus_total_mi` | shortest bus trip to that pharmacy (≤2 transfers) |
| `bus_ride_mi` | portion of that trip spent riding |
| `bus_walk_mi` | walking portion (to/from stops and between stops) |
| `bus_transfers` | bus changes (= ride legs − 1; walk-only trips = 0) |
| `bus_first_hop_stop`, `bus_second_hop_stop`, `bus_third_hop_stop` | GTFS `stop_id` where each ride leg boards; empty if the trip has fewer legs |
| `rail_total_mi`, `rail_ride_mi`, `rail_walk_mi`, `rail_transfers`, `rail_first_hop_stop`, `rail_second_hop_stop`, `rail_third_hop_stop` | same six, on the rail network |
| `walk_best_pharmacy_name`, `walk_best_pharmacy_osm`, `walk_best_mi` | best-case intersection: walking distance to its nearest pharmacy |
| `walk_avg_mi` | mean walking-nearest distance over all the NSA's intersections |
| `walk_worst_pharmacy_name`, `walk_worst_pharmacy_osm`, `walk_worst_mi` | worst-case intersection: same, longest |
| `bus_best_pharmacy_name`, `bus_best_pharmacy_osm`, `bus_best_mi` | same three statistics for bus trips |
| `bus_avg_mi` | mean bus-trip distance over the NSA's intersections |
| `bus_worst_pharmacy_name`, `bus_worst_pharmacy_osm`, `bus_worst_mi` | worst-case intersection, bus |
| `rail_best_pharmacy_name`, `rail_best_pharmacy_osm`, `rail_best_mi` | same three statistics for rail trips |
| `rail_avg_mi` | mean rail-trip distance over the NSA's intersections |
| `rail_worst_pharmacy_name`, `rail_worst_pharmacy_osm`, `rail_worst_mi` | worst-case intersection, rail |
| `pct_hispanic_2024`, `pct_nh_white_2024`, `pct_nh_black_2024`, `pct_nh_amind_2024`, `pct_nh_asian_2024`, `pct_nh_pacisl_2024`, `pct_nh_other_2024`, `pct_nh_two_plus_2024` | ACS 2024 race/ethnicity shares of population (`nh` = not Hispanic; `other` = some other race alone); sum ≈ 100 |
| `total_households_2024` | ACS 2024 households |
| `med_hh_income_2024`, `med_hh_income_moe_2024` | median household income ± margin of error |
| `per_capita_income_2024` | ACS 2024 per-capita income |
| `pct_hh_income_under_35k_2024` | share of households with income under $35k |

Nulls: trip columns are null when no route exists within 2 transfers; race
and income are blank for zero-population NSAs and where ACS suppresses the
estimate.

## data/intersection_pharmacy_access.csv

One row per city intersection (walk-network node meeting 3+ street
segments).

| Column | Meaning |
| --- | --- |
| `osmid` | OSM node id of the intersection |
| `longitude`, `latitude` | location (WGS 84) |
| `nsa_name` | NSA containing the intersection; blank when it sits on an NSA boundary |
| `walk_mi`, `walk_nearest_pharmacy_name`, `walk_nearest_pharmacy_osm` | street-network walking distance to the walking-nearest pharmacy, wherever it is |
| `bus_mi`, `bus_nearest_pharmacy_name`, `bus_nearest_pharmacy_osm` | shortest bus trip (walk to stop + ride + walk, ≤2 transfers) to the bus-nearest pharmacy |
| `rail_mi`, `rail_nearest_pharmacy_name`, `rail_nearest_pharmacy_osm` | same on the rail network |

## data/bus_stop_pharmacy_walk.csv

One row per MARTA bus stop inside an NSA.

| Column | Meaning |
| --- | --- |
| `stop_id` | GTFS stop id |
| `stop_name` | GTFS stop name |
| `nsa_name` | NSA containing the stop |
| `nearest_pharmacy_name`, `nearest_pharmacy_osm` | walking-nearest pharmacy, wherever it is |
| `walk_mi` | street-network walking distance to it |

## data/pharmacies.geojson

One feature per OSM pharmacy in the metro bounding box.

| Property | Meaning |
| --- | --- |
| `osm_type`, `osm_id` | OSM element type and id; the identity used by all tables |
| `name` | OSM name, else street address |
| `dispensing` | OSM `dispensing` tag |
| `kinds` | matched tags: `amenity`/`healthcare` = pharmacy, `shop` = chemist |

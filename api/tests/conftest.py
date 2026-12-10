"""Integration fixture: throwaway PostGIS DB -> raw rows -> real dbt models -> API.

Needs TEST_DATABASE_URL (see foodie_common.testing); skipped otherwise.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from foodie_common.testing import temporary_database

REPO_ROOT = Path(__file__).resolve().parents[2]
DBT_DIR = REPO_ROOT / "transformations" / "dbt"

PORTO, LISBON, PORTO_ALEGRE, GAIA = 2735943, 2267057, 3452925, 2732649
# VIANA: a municipality main city with no restaurants. Not offered: Foz do Douro (neighbourhood,
# PPLX), Paranhos and Vialonga (PT places that are not a municipality's main city, now that PT is
# collected), Portland (US has no traditional rule).
VIANA, FOZ_DO_DOURO, PORTLAND, PARANHOS, VIALONGA = 2732773, 2738707, 5746545, 2736215, 2261697
TRADITIONAL_RULE = {"cuisines": ["portuguese", "regional", "local"], "name_keywords": ["tasca"]}

RUN_PT, RUN_PT_BOUNDARIES, RUN_GEONAMES, RUN_PT_OLD, RUN_CITY_BOX = (
    f"00000000-0000-0000-0000-00000000000{n}" for n in range(1, 6)
)

RAW_SQL = """
INSERT INTO raw.ingestion_runs (run_id, source, target, status, parameters, started_at, finished_at)
VALUES
  (:run_pt, 'osm_overpass', 'PT', 'succeeded', CAST(:pt_params AS JSONB),
   now() - interval '1 hour', now() - interval '59 minutes'),
  (:run_pt_boundaries, 'osm_overpass_boundaries', 'PT', 'succeeded', CAST(:boundary_params AS JSONB),
   now() - interval '1 hour', now() - interval '59 minutes'),
  (:run_geonames, 'geonames_cities', 'cities1000', 'succeeded', '{}',
   now() - interval '2 hours', now() - interval '2 hours'),
  (:run_pt_old, 'osm_overpass', 'PT', 'succeeded', CAST(:pt_params AS JSONB),
   now() - interval '30 days', now() - interval '30 days'),
  (:run_city_box, 'osm_overpass', 'Porto', 'succeeded', CAST(:city_box_params AS JSONB),
   now() - interval '2 hours', now() - interval '2 hours');

INSERT INTO raw.geonames_countries (iso_alpha2, name, _payload_hash, _run_id, _last_seen_run_id)
VALUES ('PT', 'Portugal', 'h', :run_geonames, :run_geonames),
       ('BR', 'Brazil', 'h', :run_geonames, :run_geonames);

INSERT INTO raw.geonames_cities
  (geonameid, name, asciiname, alternatenames, latitude, longitude, feature_code, country_code, population,
   _payload_hash, _run_id, _last_seen_run_id)
VALUES
  (:porto, 'Porto', 'Porto', 'Oporto,Porto', 41.14961, -8.61099, 'PPLA', 'PT', 249633, 'h',
   :run_geonames, :run_geonames),
  (:lisbon, 'Lisbon', 'Lisbon', 'Lisboa,Lisbonne', 38.72509, -9.1498, 'PPLC', 'PT', 517802, 'h',
   :run_geonames, :run_geonames),
  -- Placed well south of the river, so riverside Gaia restaurants are closer to Porto's centre.
  (:gaia, 'Vila Nova de Gaia', 'Vila Nova de Gaia', 'Gaia', 41.07, -8.61, 'PPLA2', 'PT', 70811, 'h',
   :run_geonames, :run_geonames),
  (:viana, 'Viana do Castelo', 'Viana do Castelo', '', 41.69323, -8.83287, 'PPLA', 'PT', 36148, 'h',
   :run_geonames, :run_geonames),
  (:paranhos, 'Paranhos', 'Paranhos', '', 41.17, -8.60, 'PPL', 'PT', 300000, 'h',
   :run_geonames, :run_geonames),
  (:foz_do_douro, 'Foz do Douro', 'Foz do Douro', '', 41.15, -8.67, 'PPLX', 'PT', 10997, 'h',
   :run_geonames, :run_geonames),
  (:vialonga, 'Vialonga', 'Vialonga', '', 38.87, -9.08, 'PPL', 'PT', 16088, 'h',
   :run_geonames, :run_geonames),
  (:porto_alegre, 'Porto Alegre', 'Porto Alegre', '', -30.03283, -51.23019, 'PPLA', 'BR', 1488252, 'h',
   :run_geonames, :run_geonames),
  (:portland, 'Portland', 'Portland', '', 45.52345, -122.67621, 'PPLA2', 'US', 652503, 'h',
   :run_geonames, :run_geonames);

INSERT INTO raw.osm_boundaries
  (osm_id, country_code, admin_level, tags, members, _payload_hash, _run_id, _last_seen_run_id)
VALUES
  (3372453, 'PT', 7, '{"name": "Porto"}', CAST(:porto_members AS JSONB), 'h',
   :run_pt_boundaries, :run_pt_boundaries),
  (3372454, 'PT', 7, '{"name": "Vila Nova de Gaia"}', CAST(:gaia_members AS JSONB), 'h',
   :run_pt_boundaries, :run_pt_boundaries),
  (5400890, 'PT', 7, '{"name": "Lisboa"}', CAST(:lisbon_members AS JSONB), 'h',
   :run_pt_boundaries, :run_pt_boundaries),
  (3372455, 'PT', 7, '{"name": "Viana do Castelo"}', CAST(:viana_members AS JSONB), 'h',
   :run_pt_boundaries, :run_pt_boundaries);

INSERT INTO raw.osm_restaurants
  (osm_type, osm_id, latitude, longitude, tags, _payload_hash, _run_id, _last_seen_run_id, _last_seen_at)
VALUES
  ('node', 1, 41.1450, -8.6110, '{"name": "Tasca A", "cuisine": "portuguese", "addr:street": "Rua A",
    "addr:housenumber": "1", "website": "tasca-a.pt", "opening_hours": "Mo-Sa 12:00-22:00"}',
   'h', :run_pt, :run_pt, now()),
  ('node', 2, 41.1460, -8.6120, '{"name": "Tasca B", "cuisine": "regional;seafood"}', 'h',
   :run_pt, :run_pt, now()),
  ('way', 3, 41.1600, -8.6300, '{"name": "Adega C", "cuisine": "portuguese"}', 'h', :run_pt, :run_pt, now()),
  ('node', 4, 41.1470, -8.6130, '{"cuisine": "portuguese"}', 'h', :run_pt, :run_pt, now()),
  ('node', 5, 41.1480, -8.6140, '{"name": "Closed long ago", "cuisine": "portuguese"}', 'h',
   :run_pt_old, :run_pt_old, now() - interval '30 days'),
  ('node', 6, 38.7100, -9.1400, '{"name": "Taberna Lisboa", "cuisine": "portuguese"}', 'h',
   :run_pt, :run_pt, now()),
  -- In Gaia, on the river: 2.3 km from Porto's centre, 6.4 km from Gaia's.
  ('node', 7, 41.1280, -8.6110, '{"name": "Tasca do Cais", "cuisine": "portuguese"}', 'h',
   :run_pt, :run_pt, now()),
  -- Outside every municipality polygon (offshore): falls back to the nearest main city, Porto.
  ('node', 8, 41.1600, -8.7200, '{"name": "Tasca do Mar", "cuisine": "portuguese"}', 'h',
   :run_pt, :run_pt, now()),
  -- Only ever seen by an old per-city box run.
  ('node', 9, 41.1500, -8.6000, '{"name": "Box-only Tasca", "cuisine": "portuguese"}', 'h',
   :run_city_box, :run_city_box, now() - interval '2 hours')
"""


def _ring(south: float, west: float, north: float, east: float, split: bool = False) -> str:
    """Boundary members for a rectangle, optionally as two ways that meet (as OSM often has)."""
    corners = [(south, west), (south, east), (north, east), (north, west), (south, west)]
    points = [{"lat": lat, "lon": lon} for lat, lon in corners]
    ways = [points[:3], points[2:]] if split else [points]
    members = [{"type": "way", "ref": i + 1, "role": "outer", "geometry": way} for i, way in enumerate(ways)]
    members.append({"type": "node", "ref": 99, "role": "admin_centre", "lat": south, "lon": west})
    return json.dumps(members)


def _dbt(args: list[str], env: dict[str, str]) -> None:
    dbt = Path(sys.executable).parent / "dbt"
    command = [str(dbt), *args, "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"dbt {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}")


@pytest.fixture(scope="session")
def mart_database_url():
    admin_url = os.getenv("TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("set TEST_DATABASE_URL to run PostGIS integration tests")
    with temporary_database(admin_url, REPO_ROOT / "db" / "init") as engine:
        with engine.begin() as connection:
            params = {
                "porto": PORTO,
                "lisbon": LISBON,
                "gaia": GAIA,
                "viana": VIANA,
                "paranhos": PARANHOS,
                "foz_do_douro": FOZ_DO_DOURO,
                "vialonga": VIALONGA,
                "porto_alegre": PORTO_ALEGRE,
                "portland": PORTLAND,
                "run_pt": RUN_PT,
                "run_pt_boundaries": RUN_PT_BOUNDARIES,
                "run_geonames": RUN_GEONAMES,
                "run_pt_old": RUN_PT_OLD,
                "run_city_box": RUN_CITY_BOX,
                "pt_params": json.dumps(
                    {"scope": "country", "country_code": "PT", "traditional_rule": TRADITIONAL_RULE}
                ),
                "boundary_params": json.dumps({"scope": "country", "country_code": "PT", "admin_level": 7}),
                "city_box_params": json.dumps({"geonameid": PORTO, "traditional_rule": TRADITIONAL_RULE}),
                "porto_members": _ring(41.13, -8.70, 41.19, -8.55, split=True),
                "gaia_members": _ring(41.03, -8.70, 41.13, -8.55),
                "lisbon_members": _ring(38.69, -9.23, 38.80, -9.09),
                "viana_members": _ring(41.66, -8.87, 41.73, -8.78),
            }
            # psycopg runs one parameterized statement per call.
            for statement in RAW_SQL.split(";\n"):
                if statement.strip():
                    connection.execute(text(statement), params)
        url = engine.url
        env = {
            **os.environ,
            "DBT_POSTGRES_HOST": url.host or "localhost",
            "POSTGRES_PORT": str(url.port or 5432),
            "POSTGRES_USER": url.username or "",
            "POSTGRES_PASSWORD": url.password or "",
            "POSTGRES_DB": url.database or "",
        }
        if not (DBT_DIR / "dbt_packages").exists():
            _dbt(["deps"], env)
        # build = run + data tests + unit tests, so the fixture also checks the dbt tests on real rows.
        _dbt(["build", "--quiet"], env)
        yield url.render_as_string(hide_password=False)

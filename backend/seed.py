import json
from psycopg.types.json import Jsonb

from backend.config import ROOT_DIR
from backend.db import get_conn, init_db


def seed_catalog() -> tuple[int, int]:
    data_dir = ROOT_DIR / "data"
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))

    init_db()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO restaurants (
                    id, name, city, cuisine, description,
                    lat, lng, rating, open_hours, is_open, price_band
                )
                VALUES (
                    %(id)s, %(name)s, %(city)s, %(cuisine)s, %(description)s,
                    %(lat)s, %(lng)s, %(rating)s, %(open_hours)s, %(is_open)s, %(price_band)s
                )
                ON CONFLICT (id) DO UPDATE SET
                    name = EXCLUDED.name,
                    city = EXCLUDED.city,
                    cuisine = EXCLUDED.cuisine,
                    description = EXCLUDED.description,
                    lat = EXCLUDED.lat,
                    lng = EXCLUDED.lng,
                    rating = EXCLUDED.rating,
                    open_hours = EXCLUDED.open_hours,
                    is_open = EXCLUDED.is_open,
                    price_band = EXCLUDED.price_band
                """,
                restaurants,
            )

            dish_rows = [
                {**d, "allergens": Jsonb(d["allergens"])}
                for d in dishes
            ]
            cur.executemany(
                """
                INSERT INTO dishes (
                    id, restaurant_id, name, veg_type, jain_friendly,
                    spice_level, allergens, price, prep_minutes, rating
                )
                VALUES (
                    %(id)s, %(restaurant_id)s, %(name)s, %(veg_type)s, %(jain_friendly)s,
                    %(spice_level)s, %(allergens)s, %(price)s, %(prep_minutes)s, %(rating)s
                )
                ON CONFLICT (id) DO UPDATE SET
                    restaurant_id = EXCLUDED.restaurant_id,
                    name = EXCLUDED.name,
                    veg_type = EXCLUDED.veg_type,
                    jain_friendly = EXCLUDED.jain_friendly,
                    spice_level = EXCLUDED.spice_level,
                    allergens = EXCLUDED.allergens,
                    price = EXCLUDED.price,
                    prep_minutes = EXCLUDED.prep_minutes,
                    rating = EXCLUDED.rating
                """,
                dish_rows,
            )

    return len(restaurants), len(dishes)


if __name__ == "__main__":
    r_count, d_count = seed_catalog()
    print(f"SEED OK: {r_count} restaurants, {d_count} dishes")

import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Allow running as a script before package install
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from warehouse.config import get_db_path, get_data_dir


DB_PATH = get_db_path()


def init_db(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()

    # Enable foreign keys
    cur.execute("PRAGMA foreign_keys = ON;")

    # Drop existing tables (for repeatable seeding during development)
    cur.executescript(
        """
        DROP TABLE IF EXISTS shipment;
        DROP TABLE IF EXISTS "order";
        DROP TABLE IF EXISTS inventory_item;
        DROP TABLE IF EXISTS product;
        DROP TABLE IF EXISTS warehouse;
        """
    )

    # Core tables
    cur.executescript(
        """
        CREATE TABLE warehouse (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            location TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE product (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            sku TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL CHECK (category IN ('electronics', 'clothing', 'food', 'furniture', 'tools')),
            unit_price REAL NOT NULL,
            reorder_threshold INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE inventory_item (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            warehouse_id INTEGER NOT NULL REFERENCES warehouse(id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES product(id) ON DELETE CASCADE,
            quantity INTEGER NOT NULL,
            last_restocked_at TEXT,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE "order" (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES product(id),
            quantity INTEGER NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending', 'processing', 'shipped', 'delivered', 'cancelled')),
            destination TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE shipment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL REFERENCES "order"(id),
            warehouse_id INTEGER NOT NULL REFERENCES warehouse(id),
            status TEXT NOT NULL CHECK (status IN ('preparing', 'in_transit', 'delivered')),
            shipped_at TEXT,
            delivered_at TEXT
        );
        """
    )

    conn.commit()


def seed_data(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    now = datetime.utcnow()

    # Warehouses (4+)
    warehouses = [
        ("Seattle Central Warehouse", "Seattle, WA", 10_000),
        ("New York Fulfillment Center", "New York, NY", 8_000),
        ("Dallas Regional Hub", "Dallas, TX", 12_000),
        ("Chicago Cold Storage", "Chicago, IL", 6_000),
    ]
    cur.executemany(
        "INSERT INTO warehouse (name, location, capacity, created_at) VALUES (?, ?, ?, ?)",
        [(name, loc, cap, now.isoformat()) for name, loc, cap in warehouses],
    )

    # Products (15+ across categories)
    products = [
        ("4K TV 55\"", "ELEC-4KTV-55", "electronics", 599.99, 5),
        ("Noise Cancelling Headphones", "ELEC-NC-HEAD", "electronics", 199.99, 10),
        ("Smartphone X", "ELEC-PHONE-X", "electronics", 899.0, 8),
        ("Winter Jacket", "CLOTH-WJACKET", "clothing", 149.5, 15),
        ("Jeans Slim Fit", "CLOTH-JEANS-SLIM", "clothing", 79.0, 20),
        ("T-Shirt Pack (3)", "CLOTH-TSHIRT-3PK", "clothing", 29.99, 25),
        ("Organic Apples (1kg)", "FOOD-APPLE-1KG", "food", 3.49, 30),
        ("Frozen Pizza", "FOOD-FPIZZA", "food", 5.99, 40),
        ("Ground Coffee 1lb", "FOOD-COFFEE-1LB", "food", 12.99, 20),
        ("Office Desk", "FURN-DESK-OAK", "furniture", 249.0, 3),
        ("Ergonomic Chair", "FURN-CHAIR-ERGO", "furniture", 329.0, 4),
        ("Bookshelf 5-Tier", "FURN-SHELF-5", "furniture", 119.0, 5),
        ("Cordless Drill", "TOOLS-DRILL-18V", "tools", 89.0, 10),
        ("Hammer", "TOOLS-HAMMER", "tools", 19.99, 25),
        ("Screwdriver Set", "TOOLS-SCREW-SET", "tools", 24.99, 20),
    ]
    cur.executemany(
        "INSERT INTO product (name, sku, category, unit_price, reorder_threshold, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [
            (*p, (now - timedelta(days=idx)).isoformat())
            for idx, p in enumerate(products)
        ],
    )

    # Inventory items (40+)
    # Distribute products across warehouses with some below threshold
    cur.execute("SELECT id FROM warehouse ORDER BY id")
    warehouse_ids = [row[0] for row in cur.fetchall()]
    cur.execute("SELECT id, reorder_threshold FROM product ORDER BY id")
    product_rows = cur.fetchall()

    inventory_rows = []
    for idx, (prod_id, reorder_threshold) in enumerate(product_rows):
        for w_idx, warehouse_id in enumerate(warehouse_ids):
            # Alternate between healthy and low stock
            if (idx + w_idx) % 4 == 0:
                quantity = max(0, reorder_threshold - 2)  # below threshold
            else:
                quantity = reorder_threshold + 10  # above threshold
            last_restock = now - timedelta(days=(idx + w_idx))
            inventory_rows.append(
                (
                    warehouse_id,
                    prod_id,
                    quantity,
                    last_restock.isoformat(),
                    now.isoformat(),
                )
            )

    # We now have len(products) * len(warehouses) = 60 inventory rows (>= 40)
    cur.executemany(
        "INSERT INTO inventory_item (warehouse_id, product_id, quantity, last_restocked_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?)",
        inventory_rows,
    )

    # Orders (20+)
    order_statuses = ["pending", "processing", "shipped", "delivered", "cancelled"]
    destinations = [
        "Seattle, WA",
        "Portland, OR",
        "San Francisco, CA",
        "New York, NY",
        "Boston, MA",
        "Chicago, IL",
        "Austin, TX",
        "Miami, FL",
    ]

    orders = []
    for i in range(20):
        product_id = product_rows[i % len(product_rows)][0]
        quantity = (i % 7) + 1
        status = order_statuses[i % len(order_statuses)]
        dest = destinations[i % len(destinations)]
        created = now - timedelta(days=i)
        updated = created + timedelta(hours=i % 6)
        orders.append(
            (product_id, quantity, status, dest, created.isoformat(), updated.isoformat())
        )

    cur.executemany(
        "INSERT INTO \"order\" (product_id, quantity, status, destination, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        orders,
    )

    # Shipments (10+)
    cur.execute('SELECT id, status FROM "order" ORDER BY id')
    order_rows = cur.fetchall()
    shipments = []
    for idx, (order_id, status) in enumerate(order_rows[:10]):
        warehouse_id = warehouse_ids[idx % len(warehouse_ids)]
        if status in ("shipped", "delivered"):
            ship_status = "in_transit" if status == "shipped" else "delivered"
            shipped_at = now - timedelta(days=idx)
            delivered_at = (
                shipped_at + timedelta(days=1) if ship_status == "delivered" else None
            )
        else:
            ship_status = "preparing"
            shipped_at = None
            delivered_at = None
        shipments.append(
            (
                order_id,
                warehouse_id,
                ship_status,
                shipped_at.isoformat() if shipped_at else None,
                delivered_at.isoformat() if delivered_at else None,
            )
        )

    cur.executemany(
        "INSERT INTO shipment (order_id, warehouse_id, status, shipped_at, delivered_at) "
        "VALUES (?, ?, ?, ?, ?)",
        shipments,
    )

    conn.commit()


def main() -> None:
    get_data_dir().mkdir(parents=True, exist_ok=True)
    DB_PATH.unlink(missing_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        init_db(conn)
        seed_data(conn)
        print(f"Seeded database at {DB_PATH}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()


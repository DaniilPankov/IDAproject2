CREATE TABLE IF NOT EXISTS predictions
(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actual_price REAL,
    predicted_price REAL,
    ram_gb REAL,
    ssd_gb REAL,
    rating REAL,
    reviews INTEGER,
    is_gaming INTEGER,
    prediction_date DATETIME DEFAULT CURRENT_TIMESTAMP
)
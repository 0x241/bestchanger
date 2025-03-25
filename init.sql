CREATE TABLE IF NOT EXISTS exchangers (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(255),
    url VARCHAR(255),
    reserve BIGINT,
    active INT,
    bestchange_url VARCHAR(255),
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    platform VARCHAR(255),
    waf_status VARCHAR(255),
    headers TEXT
);

CREATE TABLE IF NOT EXISTS history (
    id INT AUTO_INCREMENT PRIMARY KEY,
    scan_name VARCHAR(255),
    changed_rows INT,
    start_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    end_time TIMESTAMP
);

CREATE TABLE IF NOT EXISTS history_add (
    id INT AUTO_INCREMENT PRIMARY KEY,
    scan_id INT,
    exchanger_id INT,
    field VARCHAR(255),
    old_value VARCHAR(255),
    new_value VARCHAR(255),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(scan_id) REFERENCES history(id),
    FOREIGN KEY(exchanger_id) REFERENCES exchangers(id)
);

CREATE TABLE IF NOT EXISTS rating (
    id INT AUTO_INCREMENT PRIMARY KEY,
    exchanger_id INT,
    bc_rating INT,
    reviews_claim INT,
    reviews_closed INT,
    reviews_neutral INT,
    reviews_positive INT,
    FOREIGN KEY(exchanger_id) REFERENCES exchangers(id)
);

CREATE TABLE IF NOT EXISTS dns_records (
    id INT AUTO_INCREMENT PRIMARY KEY,
    exchanger_id INT NOT NULL,
    record_type VARCHAR(10) NOT NULL,
    record_value VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (exchanger_id) REFERENCES exchangers(id) ON DELETE CASCADE,
    UNIQUE (exchanger_id, record_value)
);
import mysql.connector
import os
import datetime
import json

DB_HOST = os.getenv("DB_HOST")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_NAME = os.getenv("DB_NAME")

# Функция для подключения к базе
def get_db_connection():
    try:
        connection = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USER,
            password=DB_PASSWORD,
            database=DB_NAME
        )
        return connection
    except mysql.connector.Error as err:
        logger.error(f"Error: {err}")
        raise

# Функция для добавления записи о новом сканировании
def insert_history(scan_name):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('INSERT INTO history (scan_name) VALUES (%s)', (scan_name,))
            scan_id = cursor.lastrowid
            conn.commit()
        return scan_id
    except mysql.connector.Error as err:
        print(f"Error: {err}")
        return None

# Функция для обновления истории сканирования
def update_history(scan_id, changed_rows):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE history SET end_time = CURRENT_TIMESTAMP, changed_rows = %s WHERE id = %s', (changed_rows, scan_id))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

# Функция для получения текущего обменника
def get_existing_exchanger(id):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT name, url, reserve, active, bestchange_url FROM exchangers WHERE id = %s', (id,))
            existing_record = cursor.fetchone()
        return existing_record
    except mysql.connector.Error as err:
        print(f"Error: {err}")
        return None

# Функция для обновления обменника
def update_exchanger(id, name, url, reserve, active, bestchange_url):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE exchangers
                SET name = %s, url = %s, reserve = %s, active = %s, bestchange_url = %s
                WHERE id = %s
            ''', (name, url, reserve, active, bestchange_url, id))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

# Функция для добавления обменника
def insert_exchanger(id, name, url, reserve, active, bestchange_url):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO exchangers (id, name, url, reserve, active, bestchange_url)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (id, name, url, reserve, active, bestchange_url))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

# Функция для получения текущего рейтинга у обменника
def get_existing_rating(exchanger_id):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT bc_rating, reviews_claim, reviews_closed, reviews_neutral, reviews_positive
                FROM rating
                WHERE exchanger_id = %s
            ''', (exchanger_id,))
            result = cursor.fetchone()
        return result if result else None
    except mysql.connector.Error as err:
        print(f"Error: {err}")
        return None

# Функция для обновления рейтинга у обменника
def update_rating(id, bc_rating, reviews_claim, reviews_closed, reviews_neutral, reviews_positive):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE rating
                SET bc_rating = %s, reviews_claim = %s, reviews_closed = %s, reviews_neutral = %s, reviews_positive = %s
                WHERE exchanger_id = %s
            ''', (bc_rating, reviews_claim, reviews_closed, reviews_neutral, reviews_positive, id))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

# Функция для добавления рейтинга обменника
def insert_rating(id, bc_rating, reviews_claim, reviews_closed, reviews_neutral, reviews_positive):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO rating (exchanger_id, bc_rating, reviews_claim, reviews_closed, reviews_neutral, reviews_positive)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (id, bc_rating, reviews_claim, reviews_closed, reviews_neutral, reviews_positive))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

# Функция для добавления записи в таблицу с историей изменений
def insert_history_add(scan_id, exchanger_id, field, old_value, new_value):
    try:
        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO history_add (scan_id, exchanger_id, field, old_value, new_value, timestamp)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (scan_id, exchanger_id, field, old_value, new_value, timestamp))
            cursor.execute('''
                UPDATE exchangers
                SET last_updated = %s
                WHERE id = %s
            ''', (timestamp, exchanger_id))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

# Функция для подсчета количества изменений в истории
def count_history_changes(scan_id):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM history_add WHERE scan_id = %s", (scan_id,))
            total_changes = cursor.fetchone()[0]
        return total_changes
    except mysql.connector.Error as err:
        print(f"Error: {err}")
        return 0

# Функция для получения всех обменников в базе
def get_exchangers():
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, url FROM exchangers")
            exchangers = cursor.fetchall()
        return exchangers
    except mysql.connector.Error as err:
        print(f"Error: {err}")
        return []

# Функция для получения текущей платформы и waf у обменника
def get_existing_platform_and_waf(exchanger_id):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT platform, waf_status FROM exchangers WHERE id = %s", (exchanger_id,))
            result = cursor.fetchone()
        return result if result else ("Unknown", "Not used")
    except mysql.connector.Error as err:
        print(f"Error: {err}")
        return ("Unknown", "Not used")

# Функция для обновления платформы и waf у обменника
def update_platform_and_waf(id, platform, waf_status):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE exchangers
                SET platform = %s, waf_status = %s
                WHERE id = %s
            ''', (platform, waf_status, id))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

# Функция для вставки header'ов полученных при запросе к обменнику
def update_exchanger_headers(exchanger_id, headers_data):
    """
    Обновляет колонку 'headers' в таблице exchangers для заданного exchanger_id.
    :param exchanger_id: ID обменника
    :param headers_data: JSON-объект с заголовками и cookies
    """
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE exchangers
                SET headers = %s
                WHERE id = %s
            ''', (json.dumps(headers_data), exchanger_id))
            conn.commit()
    except Exception as e:
        print(f"❌ Ошибка при обновлении заголовков для ID {exchanger_id}: {e}")

# Функция для вставки DNS записей
def insert_dns_record(exchanger_id, record_type, record_value):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO dns_records (exchanger_id, record_type, record_value)
                VALUES (%s, %s, %s)
            ''', (exchanger_id, record_type, record_value))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

# Функция для получения DNS записей для обменника
def get_existing_dns_and_asn(exchanger_id):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT record_type, record_value
                FROM dns_records
                WHERE exchanger_id = %s
            ''', (exchanger_id,))
            records = cursor.fetchall()
        return records if records else []
    except mysql.connector.Error as err:
        print(f"Error: {err}")
        return []

# Функция для вставки ASN записи
def insert_asn_record(exchanger_id, asn):
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO dns_records (exchanger_id, record_type, record_value)
                VALUES (%s, %s, %s)
            ''', (exchanger_id, "ASN", asn))
            conn.commit()
    except mysql.connector.Error as err:
        print(f"Error: {err}")

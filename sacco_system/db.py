import mysql.connector
from config import DB_CONFIG

def get_db_connection():
    return mysql.connector.connect(
        host=DB_CONFIG["host"],
        user=DB_CONFIG["user"],
        password=DB_CONFIG["password"],
        database=DB_CONFIG["database"],
        charset='utf8',
        collation='utf8_general_ci',
        use_unicode=True
    )
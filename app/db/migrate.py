from sqlalchemy import inspect, text
from app.db.session import engine

# Lightweight additive migration so existing SQLite databases from the starter release remain usable.
COLUMNS = {
 'users': {'is_active': "BOOLEAN NOT NULL DEFAULT 1", 'is_verified': "BOOLEAN NOT NULL DEFAULT 0"},
 'jobs': {'employment_type': "VARCHAR(40) NOT NULL DEFAULT 'Full-time'", 'experience_level': "VARCHAR(80) NOT NULL DEFAULT 'Any'", 'salary_min': 'INTEGER', 'salary_max': 'INTEGER', 'moderation_status': "VARCHAR(30) NOT NULL DEFAULT 'approved'"},
 'resume_analyses': {'version_label': "VARCHAR(100) NOT NULL DEFAULT 'Current'", 'is_current': 'BOOLEAN NOT NULL DEFAULT 1', 'missing_skills': "TEXT NOT NULL DEFAULT ''"},
 'applications': {'recruiter_note': "TEXT NOT NULL DEFAULT ''", 'updated_at': 'DATETIME'},
}

def migrate_additive():
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, columns in COLUMNS.items():
            if table not in inspector.get_table_names():
                continue
            present = {c['name'] for c in inspect(engine).get_columns(table)}
            for name, ddl in columns.items():
                if name not in present:
                    conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {ddl}'))

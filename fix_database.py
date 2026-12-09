
import sqlite3
from pathlib import Path

DB_PATH = Path("data/complaints.db")

if not DB_PATH.exists():
    raise FileNotFoundError(
        f"Database not found: {DB_PATH.resolve()}"
    )

db = sqlite3.connect(DB_PATH)

try:
    db.execute("BEGIN")

    # Read existing complaints-table columns.
    columns = {
        row[1]
        for row in db.execute(
            "PRAGMA table_info(complaints)"
        ).fetchall()
    }

    if not columns:
        raise RuntimeError(
            "The complaints table was not found. "
            "No database changes were committed."
        )

    # Add user_id only if it does not already exist.
    # Existing columns and complaint records are preserved.
    if "user_id" not in columns:
        db.execute(
            "ALTER TABLE complaints ADD COLUMN user_id INTEGER"
        )
        print("Added missing user_id column.")
    else:
        print("user_id column already exists.")

    # Link old complaints to registered accounts using email.
    # Only links when exactly one account matches the email.
    # Does not overwrite an existing user_id.
    db.execute("""
        UPDATE complaints
        SET user_id = (
            SELECT MIN(users.id)
            FROM users
            WHERE LOWER(TRIM(users.email)) =
                  LOWER(TRIM(complaints.student_email))
            GROUP BY LOWER(TRIM(users.email))
            HAVING COUNT(*) = 1
        )
        WHERE user_id IS NULL
          AND student_email IS NOT NULL
          AND TRIM(student_email) != ''
          AND (
              SELECT COUNT(*)
              FROM users
              WHERE LOWER(TRIM(users.email)) =
                    LOWER(TRIM(complaints.student_email))
          ) = 1
    """)

    linked = db.execute("""
        SELECT COUNT(*)
        FROM complaints
        WHERE user_id IS NOT NULL
    """).fetchone()[0]

    unlinked = db.execute("""
        SELECT COUNT(*)
        FROM complaints
        WHERE user_id IS NULL
    """).fetchone()[0]

    # Verify the column before committing.
    updated_columns = {
        row[1]
        for row in db.execute(
            "PRAGMA table_info(complaints)"
        ).fetchall()
    }

    if "user_id" not in updated_columns:
        raise RuntimeError("Database verification failed.")

    db.commit()

    print("\nDatabase migration completed successfully.")
    print("Complaints linked to student accounts:", linked)
    print("Complaints not linked to an account:", unlinked)
    print("Existing complaint records have been preserved.")

except Exception:
    db.rollback()
    print("Migration failed. Changes were rolled back.")
    raise

finally:
    db.close()
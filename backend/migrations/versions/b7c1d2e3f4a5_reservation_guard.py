"""reservation guard trigger

Revision ID: b7c1d2e3f4a5
Revises: a9f0bbbee4ed
Create Date: 2026-12-01

Database-level concurrency guard for exclusive resource reservations. Uses an advisory
xact lock + overlap check trigger because the sandbox PostgreSQL build ships without the
btree_gist contrib module (needed for a GiST EXCLUDE constraint mixing equality and range
operators). On standard Docker `postgres:16` images the equivalent EXCLUDE constraint can
be enabled optionally; the trigger remains valid on both.
"""
from alembic import op

revision = "b7c1d2e3f4a5"
down_revision = "4c59b459ef66"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE OR REPLACE FUNCTION fn_check_reservation_overlap() RETURNS trigger AS $fn$
DECLARE
    conflicts int;
BEGIN
    IF NEW.state IN ('HELD','CONFIRMED') THEN
        PERFORM pg_advisory_xact_lock(hashtext(NEW.resource_type || ':' || NEW.resource_id::text));
        SELECT count(*) INTO conflicts
        FROM resource_reservations r
        WHERE r.resource_type = NEW.resource_type
          AND r.resource_id = NEW.resource_id
          AND r.id <> NEW.id
          AND r.state IN ('HELD','CONFIRMED')
          AND r.starts_at < NEW.ends_at
          AND r.ends_at > NEW.starts_at;
        IF conflicts > 0 THEN
            RAISE EXCEPTION 'resource reservation overlap: % % already reserved in interval',
                NEW.resource_type, NEW.resource_id
                USING ERRCODE = '23P01';
        END IF;
    END IF;
    RETURN NEW;
END;
$fn$ LANGUAGE plpgsql;

CREATE TRIGGER trg_reservation_overlap
BEFORE INSERT OR UPDATE OF resource_type, resource_id, starts_at, ends_at, state
ON resource_reservations
FOR EACH ROW EXECUTE FUNCTION fn_check_reservation_overlap();
"""

DOWNGRADE_SQL = """
DROP TRIGGER IF EXISTS trg_reservation_overlap ON resource_reservations;
DROP FUNCTION IF EXISTS fn_check_reservation_overlap();
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)

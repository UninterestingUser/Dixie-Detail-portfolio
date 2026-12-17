"""PostgreSQL triggers that mark a customer for the Quo contacts sync
(decision 0174) whenever something a contact shows changes: a customer,
second contact, address or vehicle added, edited, switched between current
and previous, moved to another customer or removed.

Triggers rather than Django signals, so every path marks it: a screen, a
website booking, quiet matching, a Customer matches choice, the importer,
a bulk update (QuerySet.update, which sends no signal), a cascade and the
Django admin. A change to anything else, such as notes, marks nothing.
"""

from django.db import migrations

FUNCTION = """
CREATE FUNCTION contacts_mark_customer(customer bigint) RETURNS void AS $$
BEGIN
    IF customer IS NOT NULL THEN
        INSERT INTO contacts_contactchange (customer_id, marked_at) VALUES (customer, now())
        ON CONFLICT (customer_id) DO UPDATE SET marked_at = EXCLUDED.marked_at;
    END IF;
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION contacts_customer_changed() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        PERFORM contacts_mark_customer(OLD.id);
        RETURN OLD;
    END IF;
    PERFORM contacts_mark_customer(NEW.id);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION contacts_part_changed() RETURNS trigger AS $$
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        PERFORM contacts_mark_customer(OLD.customer_id);
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        IF TG_OP = 'INSERT' OR NEW.customer_id IS DISTINCT FROM OLD.customer_id THEN
            PERFORM contacts_mark_customer(NEW.customer_id);
        END IF;
        RETURN NEW;
    END IF;
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;
"""

# (table, the columns a contact shows, whether only a current row counts)
TABLES = [
    ("customers_customer", "first_name, last_name, company, mobile, email, is_test, keep_out_of_quo", False),
    ("customers_secondcontact", "customer_id, name, phone, relationship", False),
    ("customers_address", "customer_id, line1, line2, city, state, zip_code, active", True),
    ("vehicles_vehicle", "customer_id, year, make, model, color, active", True),
]


def triggers():
    statements = []
    for table, columns, current_only in TABLES:
        function = "contacts_customer_changed" if table == "customers_customer" else "contacts_part_changed"
        old = ", ".join(f"OLD.{name.strip()}" for name in columns.split(","))
        new = ", ".join(f"NEW.{name.strip()}" for name in columns.split(","))
        insert_when = " WHEN (NEW.active)" if current_only else ""
        delete_when = " WHEN (OLD.active)" if current_only else ""
        statements += [
            f"CREATE TRIGGER contacts_{table}_insert AFTER INSERT ON {table} FOR EACH ROW{insert_when} EXECUTE FUNCTION {function}();",
            f"CREATE TRIGGER contacts_{table}_update AFTER UPDATE ON {table} FOR EACH ROW "
            f"WHEN (ROW({old}) IS DISTINCT FROM ROW({new})) EXECUTE FUNCTION {function}();",
            f"CREATE TRIGGER contacts_{table}_delete AFTER DELETE ON {table} FOR EACH ROW{delete_when} EXECUTE FUNCTION {function}();",
        ]
    return "\n".join(statements)


def drop():
    statements = []
    for table, _, _ in TABLES:
        statements += [f"DROP TRIGGER IF EXISTS contacts_{table}_{event} ON {table};" for event in ("insert", "update", "delete")]
    statements += [
        "DROP FUNCTION IF EXISTS contacts_part_changed();",
        "DROP FUNCTION IF EXISTS contacts_customer_changed();",
        "DROP FUNCTION IF EXISTS contacts_mark_customer(bigint);",
    ]
    return "\n".join(statements)


class Migration(migrations.Migration):
    dependencies = [
        ("contacts", "0001_initial"),
        ("customers", "0009_keep_out_of_quo"),
        ("vehicles", "0014_vehicle_active"),
    ]

    operations = [migrations.RunSQL(FUNCTION + triggers(), drop())]

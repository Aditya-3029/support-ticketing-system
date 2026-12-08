from django.db import migrations


FORWARD_SQL = """
CREATE FUNCTION tickets_reject_history_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'ticket history records are immutable';
END;
$$;
CREATE TRIGGER tickets_reply_immutable
BEFORE UPDATE OR DELETE ON tickets_reply
FOR EACH ROW EXECUTE FUNCTION tickets_reject_history_mutation();
CREATE TRIGGER tickets_event_immutable
BEFORE UPDATE OR DELETE ON tickets_ticketevent
FOR EACH ROW EXECUTE FUNCTION tickets_reject_history_mutation();
"""

REVERSE_SQL = """
DROP TRIGGER IF EXISTS tickets_event_immutable ON tickets_ticketevent;
DROP TRIGGER IF EXISTS tickets_reply_immutable ON tickets_reply;
DROP FUNCTION IF EXISTS tickets_reject_history_mutation();
"""


class Migration(migrations.Migration):
    dependencies = [("tickets", "0002_reply_ticketevent_reply_reply_ticket_created_idx_and_more")]

    operations = [migrations.RunSQL(FORWARD_SQL, REVERSE_SQL)]

-- On a restored copy of the throwaway database (P360): the rule came back with it, and a renamed column stops only new tokens.
-- psql -v ON_ERROR_STOP=1; every DO block raises when something is not so. Written with AI assistance (Claude).
DO $$
DECLARE r record;
BEGIN
    INSERT INTO authentik_core_token (token_uuid, identifier, key, intent, user_id, description, expires, expiring)
        SELECT gen_random_uuid(), 'copy-1', 'made-up', 'app_password', id, '', NULL, false FROM authentik_core_user WHERE username = 'app-pw-ann' RETURNING * INTO r;
    IF r.expiring IS NOT TRUE OR r.expires > now() + interval '2 minutes' THEN RAISE EXCEPTION 'the copy lost the rule'; END IF;
    IF (SELECT tgenabled::text FROM pg_trigger WHERE tgname = 'unformat_app_passwords') <> 'A' THEN RAISE EXCEPTION 'not always on'; END IF;
    RAISE NOTICE 'ok a restored copy has the rule';
END $$;

ALTER TABLE authentik_core_token ALTER COLUMN intent TYPE varchar(100);
ALTER TABLE authentik_core_token ADD COLUMN something text NOT NULL DEFAULT '';
ALTER TABLE authentik_core_token RENAME COLUMN intent TO purpose;
UPDATE authentik_core_token SET description = 'rewritten by an update', something = 'x';

DO $$
BEGIN
    BEGIN
        INSERT INTO authentik_core_token (token_uuid, identifier, key, purpose, user_id, description, expiring)
            SELECT gen_random_uuid(), 'copy-2', 'made-up', 'app_password', id, '', false FROM authentik_core_user WHERE username = 'app-pw-ann';
        RAISE EXCEPTION 'stored without the rule';
    EXCEPTION WHEN OTHERS THEN
        IF SQLERRM NOT LIKE 'APP_PASSWORDS_TABLE_CHANGED%' THEN RAISE; END IF;
    END;
    BEGIN
        UPDATE authentik_core_token SET purpose = 'app_password' WHERE identifier LIKE 'app-pw-api-%';
        RAISE EXCEPTION 'turned into one without the rule';
    EXCEPTION WHEN OTHERS THEN
        IF SQLERRM NOT LIKE 'APP_PASSWORDS_TABLE_CHANGED%' THEN RAISE; END IF;
    END;
    RAISE NOTICE 'ok a renamed column: the table can be changed and rewritten, new tokens fail';
END $$;

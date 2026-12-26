"""The archive for old files (P397): hook fragment. Loaded unless `cloud_features.file_archive` is false; with every kind
switched off (the default) and nothing in the archive the job ends at once."""
scheduler_events = {'cron': {'*/10 * * * *': ['erpnext_drive_integrations.file_archive.service.tick']}}

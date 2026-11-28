"""Team tasks (P121) hook fragment: Frappe's own lists and forms show a person only their slice."""
permission_query_conditions = {"Team Task": "erpnext_drive_integrations.team_tasks.permissions.task_query"}
has_permission = {"Team Task": "erpnext_drive_integrations.team_tasks.permissions.has_permission"}

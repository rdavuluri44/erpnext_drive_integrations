"""Team tasks (P121) hook fragment: Frappe's own lists and forms show a person only their slice."""
permission_query_conditions = {"Team Task": "erpnext_drive_integrations.team_tasks.permissions.task_query",
                               # P141 review: the trail rows follow their task
                               "Team Task Step": "erpnext_drive_integrations.team_tasks.permissions.step_query"}
has_permission = {"Team Task": "erpnext_drive_integrations.team_tasks.permissions.has_permission",
                  "Team Task Step": "erpnext_drive_integrations.team_tasks.permissions.step_has_permission"}

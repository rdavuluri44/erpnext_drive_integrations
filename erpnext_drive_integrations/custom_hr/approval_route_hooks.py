"""Hooks of the approval routes (P118; custom_hr/approval_routes.py). Loaded always, like the presence rules: each does
nothing while the type's route is off."""
R = "erpnext_drive_integrations.custom_hr.approval_routes."
TYPES = ("Leave Application", "Expense Claim", "Shift Request")
doc_events = {each: {"before_validate": R + "fill", "validate": R + "hold", "on_update": R + "after_save",
                     "before_discard": R + "before_withdraw", "on_discard": R + "withdrawn", "on_cancel": R + "cancelled"}
              for each in TYPES}
# Somebody changed, switched off, replaced or deleted one of the routes. What goes around these events is found within the hour.
doc_events["Workflow"] = {"on_update": R + "route_saved", "after_delete": R + "route_saved"}
hourly = R + "look"
after_migrate = R + "bring_up_to_date"
extend_doctype_class = {each: R + "OneNotice" for each in TYPES}

"""The people already on record who are under 18 or have no date of birth (P421): a list for a person to settle. Nothing is
switched off by itself. The server makes it once a day, nobody is alerted, and it never shows a date of birth.
The HR Head sees who they are. An administrator never does (owner, 27 December 2026: no business with people's records): while there is
no HR Head they get the number only."""
import frappe

from erpnext_drive_integrations.custom_hr import access, age_rules, teams

KEY = 'custom_hr_age_list'


def make():
    """The daily job. Everybody whose employment has not ended."""
    rows = frappe.get_all('Employee', filters={'status': ['!=', 'Left']}, fields=['name', 'employee_name', 'date_of_birth'],
                          order_by='name asc', limit=0)
    found = [(row, age_rules.problem(row.date_of_birth)) for row in rows]
    answer = {'day': str(age_rules.today()),
              'people': [{'employee': row.name, 'employee_name': row.employee_name, 'reason': code} for row, code in found if code]}
    frappe.cache.set_value(KEY, answer, expires_in_sec=2 * 24 * 3600)
    return answer


@frappe.whitelist(methods=['GET'])
def people():
    """As made today: `day`, `count`, and for the HR Head `people` (`employee`, `employee_name`, `reason`: `under_18` or
    `birth_date_missing`). Anyone else is refused, an administrator too once there is an HR Head."""
    user = access.require_user()
    head = access.is_hr_head(user)
    if not head and not (access.is_manager(user) and not teams.hr_heads()):
        frappe.throw('Only the HR Head can open this list.', frappe.PermissionError)
    kept = frappe.cache.get_value(KEY)
    found = kept if kept and kept.get('day') == str(age_rules.today()) else make()
    answer = {'day': found['day'], 'count': len(found['people'])}
    return dict(answer, people=found['people']) if head else answer

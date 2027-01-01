"""The site of the trial (.github/workflows/form-copy.yml): the apps, the setup wizard, two buyers, a supplier, items with a price rule, taxes. Made-up names.
Written with AI assistance (Claude)."""
import os
import secrets
import subprocess
import sys
import time

sys.path[:0] = ['/src/tools/new_site', '/src/tools/form_copy_trial']
import requests  # noqa: E402
import trial  # noqa: E402
from site_words import WORD  # noqa: E402

PEOPLE = '''
import json, frappe
frappe.init(site="new.localhost"); frappe.connect(); frappe.set_user("Administrator")
from frappe.utils.password import update_password
company = frappe.get_all("Company", pluck="name")[0]
abbr = frappe.db.get_value("Company", company, "abbr")
for email, first in (("buyer@example.com", "Buyer"), ("other@example.com", "Other")):
    doc = frappe.get_doc({"doctype": "User", "email": email, "first_name": first, "send_welcome_email": 0, "roles": [{"role": r} for r in ("Purchase User", "Purchase Manager", "Stock User", "Item Manager")]})
    doc.insert(ignore_permissions=True)
    update_password(email, "%(word)s")
def make(**values):
    doc = frappe.get_doc(values); doc.insert(ignore_permissions=True, ignore_if_duplicate=True); return doc
group = frappe.get_all("Supplier Group", {"is_group": 0}, pluck="name")[0]
make(doctype="Supplier", supplier_name="Example Supplier", supplier_group=group)
items = frappe.get_all("Item Group", {"is_group": 0}, pluck="name")[0]
hsn = frappe.get_all("GST HSN Code", limit=1, pluck="name") if frappe.db.exists("DocType", "GST HSN Code") else []
for code in ("Cement", "Sand"):
    make(doctype="Item", item_code=code, item_name=code, item_group=items, stock_uom="Nos", is_stock_item=0, **({"gst_hsn_code": hsn[0]} if hsn else {}))
    make(doctype="Item Price", item_code=code, price_list="Standard Buying", buying=1, price_list_rate=100 if code == "Cement" else 40)
make(doctype="Pricing Rule", title="Cement ten percent", apply_on="Item Code", items=[{"item_code": "Cement"}], buying=1, selling=0, company=company, currency="INR", rate_or_discount="Discount Percentage",
     price_or_product_discount="Price", discount_percentage=10)
tax = frappe.get_all("Account", {"company": company, "is_group": 0, "account_type": "Tax"}, pluck="name", order_by="name")[0]
make(doctype="Purchase Taxes and Charges Template", title="Works tax", company=company, taxes=[{"category": "Total", "add_deduct_tax": "Add", "charge_type": "On Net Total", "account_head": tax, "description": "Works tax", "rate": 18}])
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
create_custom_fields({"Purchase Order": [
    {"fieldname": "trial_file", "label": "Trial file", "fieldtype": "Attach", "insert_after": "supplier"},
    {"fieldname": "trial_note", "label": "Trial note", "fieldtype": "Data", "insert_after": "trial_file"},
    {"fieldname": "trial_hidden", "label": "Trial hidden", "fieldtype": "Data", "permlevel": 4, "insert_after": "trial_note"}],
  "Purchase Order Item": [{"fieldname": "trial_row_hidden", "label": "Row hidden", "fieldtype": "Data", "permlevel": 4, "insert_after": "item_code"}]})
frappe.db.commit()
print("LOOK" + json.dumps({"company": company, "tax": f"Works tax - {abbr}"}))
'''


def main():
    for command in (('new-site', trial.SITE, '--db-root-password', 'throwaway', '--admin-password', trial.BUILT_IN, '--mariadb-user-host-login-scope=%'),
                    *(('--site', trial.SITE, 'install-app', app) for app in ('erpnext', 'hrms', 'india_compliance', 'india_payroll', 'payment_integration_utils', 'razorpayx_integration',
                                                                             'insights', 'erpnext_drive_integrations'))):
        print(' '.join(command[:4]) if command[0] != 'new-site' else 'new-site')
        trial.frappe_command(*command)
    with open('/bench/logs/web.txt', 'w') as web:
        server = subprocess.Popen([sys.executable, '-m', 'frappe.utils.bench_helper', 'frappe', '--site', trial.SITE, 'serve', '--port', '8000', '--noreload'], stdout=web, stderr=web)
        try:
            for _ in range(60):
                try:
                    requests.get(trial.WEB + '/api/method/ping', headers={'Host': trial.SITE}, timeout=5)
                    break
                except requests.RequestException:
                    time.sleep(1)
            answer = trial.Browser('Administrator', trial.BUILT_IN).post(trial.W + 'setup_complete', args=trial.wizard_args(trial.FIRST, secrets.token_hex(12) + 'Aa!'))
            trial.check('the wizard ends well', answer.status_code == 200 and (answer.json().get('message') or {}).get('status') == 'ok', answer.text[-3000:])
        finally:
            server.terminate()
            server.wait()
    if not trial.failed:
        print(trial.in_the_site(PEOPLE % {'word': WORD}))
    trial.frappe_command('--site', trial.SITE, 'clear-cache')
    sys.exit(bool(trial.failed))


if __name__ == '__main__':
    os.chdir('/bench/sites')
    main()

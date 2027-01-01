"""What some of the ERP's own mails say, and the ways around the queue's rule that are closed (P17, P182; owner, 29 December 2026).
The files themselves become links in one place, `erp_queue.py`. Everything here is Frappe's own while the switch is off.

* A payslip's mail says only that it is ready: no amount, no template, no password.
* A scheduled report's table does not stand in its mail (setting `erp_report_in_text`, off by default); its file is a link in any case.
* "Download your data": the link asks for the sign-in.
* Off and held off: Frappe's "Attach view link" (a link that opens the document without signing in), "Store sent PDF" (a second copy beside
  the one in Drive), and the mail with the links of a backup.

**Refusal code:** `backup_mail_off`. Written with AI assistance (Claude).
"""
import frappe
from frappe.utils import formatdate, get_url, getdate

from erpnext_drive_integrations.file_links import erp_mail, erp_mail_rules as mails, quiet, service

HELD = ('attach_view_link', 'store_attached_pdf_document')


class Slip:
    """Mixed into Frappe HR's Salary Slip."""

    def email_salary_slip(self):
        address = frappe.db.get_value('Employee', self.employee, 'prefered_email')
        if not erp_mail.on() or not address:
            return super().email_salary_slip()
        text, day = mails.SLIP_TEXT.format(month=formatdate(self.end_date, 'MMMM yyyy')), getdate(self.posting_date)
        # The PDF is made when the mail leaves, so a mail whose PDF cannot be made waits.
        frappe.sendmail(sender=frappe.db.get_single_value('Payroll Settings', 'sender_email') or None, recipients=[address], subject=text, message=text,
                        attachments=[{'print_format_attachment': 1, 'doctype': self.doctype, 'name': self.name, 'file_name': self.name}],
                        print_letterhead=True, reference_doctype=self.doctype, reference_name=self.name,
                        send_after=day if day > getdate() else None)
        return None


class ScheduledReport:
    """Mixed into Frappe's Auto Email Report."""

    def get_html_table(self, *args, **more):
        if self.flags.erp_mail_bare:
            return mails.REPORT_TEXT.format(report=frappe.utils.escape_html(self.report))
        return super().get_html_table(*args, **more)

    def send(self):
        if not erp_mail.on() or service.settings()['erp_report_in_text']:
            return super().send()
        was, self.flags.erp_mail_bare = self.format, True
        try:
            if was == 'HTML':       # that one has no file: its table is its text
                self.format = 'XLSX'
            return super().send()
        finally:
            self.flags.erp_mail_bare, self.format = False, was


class OwnData:
    """Mixed into Frappe's Personal Data Download Request, whose mail had a link that opened without signing in."""

    def generate_file_and_send_mail(self, personal_data):
        if not erp_mail.on():
            return super().generate_file_and_send_mail(personal_data)
        file = frappe.get_doc({'doctype': 'File', 'file_name': f"Personal-Data-{self.user_name.replace(' ', '-')}-{self.name}.json",
                               'attached_to_doctype': self.doctype, 'attached_to_name': self.name, 'content': str(personal_data), 'is_private': 1})
        file.flags.skip_file_size_check = True
        file.save(ignore_permissions=True)
        frappe.db.set_value('File', file.name, 'owner', self.user)
        self.db_set('owner', self.user)
        title = frappe._('Download Your Data')
        # an account's name need not be its mail address
        frappe.sendmail(recipients=frappe.utils.get_email_address(self.user), subject=title, template='download_data', header=[title, 'green'], args={
            'user': frappe.utils.get_user_display_id(self.user), 'user_name': self.user_name, 'link': get_url(file.file_url), 'host_name': frappe.local.site})
        return None


@frappe.whitelist()
@quiet.call(keep=True)
def schedule_files_backup(user_email=None):
    """In front of Frappe's call that mails the links of a backup. Refusal: `backup_mail_off`."""
    frappe.only_for('System Manager')
    if erp_mail.on():
        service.refuse('Backups are not sent by mail.', 'backup_mail_off')
    return frappe.get_attr('frappe.desk.page.backups.backups.schedule_files_backup')(user_email)


def hold(doc, method=None):
    """System Settings, validate: the two switches stay off."""
    if erp_mail.on():
        for field in HELD:
            doc.set(field, 0)


def held_off():
    """After an update and every hour: also when they were set around the form."""
    if erp_mail.on():
        for field in HELD:
            if int(frappe.db.get_single_value('System Settings', field) or 0):
                frappe.db.set_single_value('System Settings', field, 0)

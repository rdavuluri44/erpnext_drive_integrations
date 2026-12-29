"""Our own link page (P182) and the Drive file functions it needs (P181): hook fragment. Feature switch `file_links`
in cloud_features, off unless it is set to true."""
# A link past its time is marked Ended every hour (the page refuses it from the minute it ends, with or without
# this job).
scheduler_events = {
    "hourly": ["erpnext_drive_integrations.file_links.service.sweep",
               "erpnext_drive_integrations.file_links.file_requests.sweep",
               # P182: files in mails: references past their time end, files that nobody sent go.
               "erpnext_drive_integrations.file_links.mail_sending.sweep",
               # The ERP's own mails: what is kept beside a mail that has left; two switches of Frappe that stay off.
               "erpnext_drive_integrations.file_links.erp_queue.sweep",
               "erpnext_drive_integrations.file_links.erp_senders.held_off",
               # P17: old numbers of mails between colleagues go.
               "erpnext_drive_integrations.file_links.inside_mail.sweep"],
    # P182: small pictures on file cards that nobody looked at go.
    "daily": ["erpnext_drive_integrations.file_links.pictures.sweep"],
    # File requests (P397): the mails with file links that the mail server put aside. Does nothing while its switch
    # (cloud_features.file_requests) is off.
    "cron": {"* * * * *": ["erpnext_drive_integrations.file_links.file_requests.every_minute",
                             # P182: a sent file that somebody deleted is copied out of Drive's bin.
                             "erpnext_drive_integrations.file_links.sent_files.every_minute",
                             # P182: did each mail with files leave? One that only some have is told to its sender.
                             "erpnext_drive_integrations.file_links.mail_sending.every_minute"],
             # A mail of the ERP that waits too long for its files.
             "*/5 * * * *": ["erpnext_drive_integrations.file_links.erp_queue.look"]},
}
# The address a recipient opens (www/file_link); the link's secret is in its fragment.
website_route_rules = [{'from_route': '/file-link', 'to_route': 'file_link'},
                       # P397: where a sender uploads a file to us, and where a colleague opens it.
                       {'from_route': '/file-request', 'to_route': 'file_request'},
                       {'from_route': '/received-file', 'to_route': 'received_file'}]
# The page of a received file answers with the file itself, so its id stands in no second address.
page_renderer = ["erpnext_drive_integrations.www.received_file.Page"]
# Mail and ERP attachments (P17, P20). Both calls hand over to Frappe's own unless their rule applies: a mail from
# the Desk only while `cloud_features.erp_mail_links` is true too (FRAPPE-39); an upload only for a record type on
# the admin's list, which starts empty (FRAPPE-38).
override_whitelisted_methods = {
    "frappe.core.doctype.communication.email.make": "erpnext_drive_integrations.file_links.erp_mail.make",
    "upload_file": "erpnext_drive_integrations.file_links.erp_files.upload_file",
    "frappe.handler.upload_file": "erpnext_drive_integrations.file_links.erp_files.upload_file",
    "frappe.desk.page.backups.backups.schedule_files_backup": "erpnext_drive_integrations.file_links.erp_senders.schedule_files_backup",
}
# The Desk's file row of a Drive-kept attachment is deleted: its pointer is marked removed (the file stays in Drive).
doc_events = {"File": {"on_trash": "erpnext_drive_integrations.file_links.erp_files.file_removed"},
              # Which mail of a request is the full copy (FRAPPE-39).
              "Communication": {"after_insert": "erpnext_drive_integrations.file_links.erp_mail.written"},
              "System Settings": {"validate": "erpnext_drive_integrations.file_links.erp_senders.hold"}}
# Every mail of the ERP carries links, not files (FRAPPE-39): Frappe's mail queue, and the few senders with a text of their own.
extend_doctype_class = {"Email Queue": "erpnext_drive_integrations.file_links.erp_queue.Queue",
                        "Email Account": "erpnext_drive_integrations.file_links.erp_queue.Account",
                        "Salary Slip": "erpnext_drive_integrations.file_links.erp_senders.Slip",
                        "Auto Email Report": "erpnext_drive_integrations.file_links.erp_senders.ScheduledReport",
                        "Personal Data Download Request": "erpnext_drive_integrations.file_links.erp_senders.OwnData"}
after_migrate = "erpnext_drive_integrations.file_links.erp_senders.held_off"

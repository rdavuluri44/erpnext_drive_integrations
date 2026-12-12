"""P220 (owner, 11 December 2026, on #225): the test accounts live on a domain Frappe 16.63.1 accepts.

Frappe 16.63.1 (the pin in deployment/upstream-lock.json, commit 042b5897) refuses a new User whose address ends in
`.invalid` outside its own tests. Its two checks are copied below word for word from that commit
(frappe/core/doctype/user/user.py `User.validate_email_domain`, frappe/utils/__init__.py `EMAIL_MATCH_PATTERN`) and run
against every test-account address our code makes. These checks fail if an address is refused by them, if it sits
under `example.com` (tools/prepare_runtime.py rewrites that to the deployment's own domain), or if the stand-in starts
accepting any other domain. A Frappe upgrade that changes either check: copy the new text here and run this again.
"""
import ast
import json
import pathlib
import re
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations/custom_hr'

# frappe v16.63.1, frappe/utils/__init__.py, word for word.
EMAIL_MATCH_PATTERN = re.compile(
    r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?",
    re.IGNORECASE,
)
STANDARD_USERS = ('Guest', 'Administrator')


class InvalidEmailAddressError(Exception):
    pass


def validate_email_domain(name, email, in_test=False):
    """frappe v16.63.1, User.validate_email_domain, word for word but for `self` and `frappe` made arguments here."""
    # skipped in tests, which may use `.invalid` addresses
    if in_test or name in STANDARD_USERS:
        return

    if email.endswith(".invalid"):
        raise InvalidEmailAddressError(f"{email} is not a valid email address.")


def qa_domain(folder=HR):
    """face_phone.QA_DOMAIN, read from the source (face_phone needs Frappe to import)."""
    tree = ast.parse((folder / 'face_phone.py').read_text(encoding='utf-8'))
    return next(node.value.value for node in tree.body if isinstance(node, ast.Assign)
                and any(getattr(t, 'id', None) == 'QA_DOMAIN' for t in node.targets))


def made_addresses(folder=HR):
    """Every test-account address our code makes on a site, one example of each."""
    domain = qa_domain(folder)
    found = {'load test': f'fake-load-supervisor01@{domain}', 'seed': f'fake-staff01@{domain}'}
    for module in ('integration_tests.py', 'face_queue_integration_tests.py'):
        text = (folder / module).read_text(encoding='utf-8')
        domains = re.findall(r"\{label\}@([a-z0-9.-]+)'", text)
        assert domains, module
        found.update({f'{module} {i}': f'ft0123456789-a@{d}' for i, d in enumerate(domains)})
    return found


class TestAccountDomain(unittest.TestCase):
    def test_the_copied_check_still_refuses_invalid(self):
        with self.assertRaises(InvalidEmailAddressError):
            validate_email_domain('x@attendance-qa.example.invalid', 'x@attendance-qa.example.invalid')
        validate_email_domain('x@a.invalid', 'x@a.invalid', in_test=True)  # skipped only in Frappe's tests

    def test_frappe_16_63_1_accepts_every_test_account(self):
        for what, address in made_addresses().items():
            with self.subTest(what=what, address=address):
                validate_email_domain(address, address)  # outside tests, as on the test site
                self.assertEqual(EMAIL_MATCH_PATTERN.fullmatch(address).group(0), address)

    def test_no_test_account_is_rewritten_by_the_runtime_render(self):
        """tools/render_runtime.render on a temporary copy, with each example profile moved to a sample domain and its
        host names (the replacements tools/prepare_runtime.py passes): the test domains come out unchanged."""
        sys.path.insert(0, str(ROOT / 'tools'))
        from render_runtime import render
        rewritten = next(p for p in sorted(HR.glob('*.py')) if 'example.com' in p.read_text(encoding='utf-8'))
        for name in ('runtime.example.json', 'test-runtime.example.json'):
            profile = json.loads((ROOT / 'deployment' / name).read_text(encoding='utf-8'))
            domain = 'tenant-sample.test'
            hosts = {k: v.replace('example.com', domain) for k, v in (profile.get('hosts') or {}).items()}
            replacements = {k + '.example.com': v for k, v in hosts.items()}
            replacements.update(profile.get('public_replacements') or {})
            with self.subTest(profile=name), tempfile.TemporaryDirectory() as folder:
                out = pathlib.Path(folder) / 'rendered'
                render(ROOT, out, {'domain': domain, 'public_replacements': replacements})
                built = out / 'erpnext_drive_integrations/custom_hr'
                self.assertNotIn('example.com', (built / rewritten.name).read_text(encoding='utf-8'),
                                 'the render did rewrite example.com')
                self.assertEqual(made_addresses(built), made_addresses())
                self.assertIn("return f'{PREFIX}{i:02d}@{face_phone.QA_DOMAIN}'",
                              (built / 'load_test.py').read_text(encoding='utf-8'))
        for what, address in made_addresses().items():
            with self.subTest(what=what):
                self.assertTrue(address.endswith('example.net'), address)

    def test_the_stand_in_domain_is_the_reserved_one(self):
        self.assertEqual(qa_domain(), 'attendance-qa.example.net')
        source = (HR / 'face_phone.py').read_text(encoding='utf-8')
        self.assertIn("return str(user or '').casefold().endswith('@' + QA_DOMAIN)", source,
                      'only made-up accounts of this domain, never a real person')
        self.assertIn("os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test' and frappe.conf.get('cloud_test_copy') is True",
                      source, 'still gated on the test tier and cloud_test_copy')


if __name__ == '__main__':
    unittest.main()

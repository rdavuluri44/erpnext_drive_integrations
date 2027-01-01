#!/usr/bin/env python3
"""Read-only native-bench asset manifest/hook check; run inside the ERP image.

Usage: python verify_erp_assets.py SITE
Reports public asset names only, never site configuration or user records. Run it after the migrate: a form that names an island (a page piece
built with Vue) the image did not build cannot be customised, and the old image may have left its own list in the cache.
"""
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit


def islands_missing(fields,known):
    """`fields`: (form, field, island) of every Vue field of the site; `known`: the islands Frappe finds in the manifest."""
    return [f'Island not built: {island or "no name"} ({form}.{field})' for form,field,island in fields if island not in known]


def old_list(cached,mapping):
    """Frappe answers from the cache, which the containers of the image before may have filled again while the migrate ran."""
    return [] if cached is None or cached==mapping else ['The cache holds the list of another image: run bench clear-cache, then this check again']


def verify(site):
    os.chdir('/home/frappe/frappe-bench/sites')
    import frappe
    frappe.init(site);frappe.connect()
    try:
        root=Path.cwd();assets=root/'assets';mapping={};missing=[]
        for name in ['assets.json','assets-rtl.json']:
            file=assets/name
            if file.exists():mapping.update(json.loads(file.read_text()))
        for key,value in mapping.items():
            if isinstance(value,str) and value.startswith('/assets/') and not (root/urlsplit(value).path.lstrip('/')).is_file():
                missing.append(value)
        hooks=[]
        for name in ['app_include_js','app_include_css','web_include_js','web_include_css']:
            values=frappe.get_hooks(name) or []
            for value in values:
                if not isinstance(value,str):continue
                if '.bundle.' in value and value not in mapping and not value.startswith('/assets/'):
                    missing.append('Unresolved bundle: '+value);continue
                target=mapping.get(value,value)
                if target.startswith('/assets/'):
                    hooks.append(target)
                    if not (root/urlsplit(target).path.lstrip('/')).is_file():missing.append(target)
        from frappe.utils.island import get_ui_islands
        missing.extend(old_list(frappe.cache.get_value('assets_json',shared=True),mapping))
        fields=[(row.parent,row.fieldname,row.options) for row in frappe.get_all('DocField',filters={'fieldtype':'Vue Component'},fields=['parent','fieldname','options'])]
        fields+=[(row.dt,row.fieldname,row.options) for row in frappe.get_all('Custom Field',filters={'fieldtype':'Vue Component'},fields=['dt','fieldname','options'])]
        missing.extend(islands_missing(fields,set(get_ui_islands())))
        result={'vue_fields':len(fields),'manifest_entries':len(mapping),'hook_assets':len(hooks),'missing':sorted(set(missing))}
        if missing:raise RuntimeError(json.dumps(result))
        return result
    finally:frappe.destroy()


if __name__=='__main__':print(json.dumps(verify(sys.argv[1])))

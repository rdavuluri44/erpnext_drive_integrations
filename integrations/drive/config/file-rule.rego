# Drive takes no program: an upload with such a name is answered with 403 before a byte of it is kept, so the file stays
# where it is (P17). The endings are those of file_links/programs.py; tests/test_file_rule.py compares them.
package proxy

import future.keywords.if
import future.keywords.in

endings := {
	"aab", "apk", "apks", "app", "appimage", "appinstaller", "application", "appref-ms", "appx", "appxbundle", "bash", "bat", "chm", "cmd", "command",
	"cpl", "csh", "deb", "desktop", "diagcab", "dll", "drv", "elf", "exe", "flatpak", "flatpakref", "gadget", "hlp", "hta", "inf", "ipa", "jar", "jnlp",
	"js", "jse", "ksh", "lnk", "mjs", "msc", "msi", "msix", "msixbundle", "msp", "mst", "ocx", "php", "pif", "pkg", "ps1", "ps1xml", "psd1", "psm1", "py",
	"pyc", "pyw", "pyz", "rb", "reg", "rpm", "scf", "scpt", "scr", "sct", "settingcontent-ms", "sh", "snap", "so", "sys", "vbe", "vbs", "wll", "workflow",
	"ws", "wsc", "wsf", "wsh", "xapk", "xll", "zsh",
}

default granted := true

granted := false if {
	input.request.method in {"PUT", "POST"}
	name := lower(trim_right(input.resource.name, ". "))
	parts := split(name, ".")
	count(parts) > 1
	parts[count(parts) - 1] in endings
}

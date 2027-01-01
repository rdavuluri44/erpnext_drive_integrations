/* P187: while the door for AI tools is shut (System Settings, enable_mcp), "My Settings" has no "Connect AI": it would show an address that
   answers "not found". Frappe makes that tab without asking the switch. Opened on the server, the tab is there again after a reload. */
(() => {
  'use strict';
  const Was = window.frappe?.ui?.SettingsDialog;
  if (!Was || Was.aiDoor) return;
  frappe.ui.SettingsDialog = class SettingsDialog extends Was {
    static aiDoor = true;
    constructor(opts) {
      super(frappe.boot?.ai_door === 0 && Array.isArray(opts?.tabs)
        ? { ...opts, tabs: opts.tabs.map(group => ({ ...group, items: (group.items || []).filter(item => item?.id !== 'connect-ai') })) } : opts);
    }
  };
})();

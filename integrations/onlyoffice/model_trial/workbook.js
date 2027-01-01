// A made-up workbook with two empty sheets, or as many as are named
const asked = require('./notices.js').asked;
module.exports = function (tree, names = ['Sheet1', 'Sheet2']) {
const {w, bad} = require('./load.js')(tree); if (bad.length) console.log(bad);
const X = w.AscCommonExcel, C = w.AscCommon, A = w.Asc, H = w.AscCH, nothing = () => {}, soft = new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : soft, apply: () => undefined});
const api = {isDocumentLoadComplete: true, asc_getLocale: () => 1033, handlers: {trigger: nothing}, sendEvent: nothing, VersionHistory: null, isSkipAddIdToBaseObject: false};
A.editor = w.editor = new Proxy(api, {get: (t, k) => { if (k in t) return t[k]; if (k !== 'anything') asked('api.' + String(k)); return soft; }});
C.g_oTableId.init(A.editor); const wb = api.wbModel = new X.Workbook(new X.asc_CHandlersList(), A.editor, true); wb.oApi = A.editor;
require('./classes.js')(w, wb);
C.History.init(wb);
const co = C.CollaborativeEditing = api.collaborativeEditing = new X.CCollaborativeEditing(new X.asc_CHandlersList());
C.sendClientLog = (l, t) => console.log('   log:', String(t).slice(0, 600));
const sheets = names.map((n, i) => { const s = new X.Worksheet(wb, i); s.sName = n; wb.aWorksheets.push(s); wb.aWorksheetsById[s.getId()] = s; return s; }); wb.nActive = 0;
require('./notices.js')({X, C, H, wb, sheets});
C.History.TurnOff();
{ const D = X.g_oDefaultFormat; D.Font = D.Font || new X.Font(); D.Num = D.NumAbs = D.Num || new X.Num({f: 'General'}); D.xfs = D.xfs || new X.CellXfs(); D.Align = D.AlignAbs = D.Align || new X.Align({}); }
const at = t => { const m = t.match(/^([A-Z])(\d+)(?::([A-Z])(\d+))?$/); const c = m[1].charCodeAt(0) - 65, r = m[2] - 1; return new A.Range(c, r, m[3] ? m[3].charCodeAt(0) - 65 : c, m[4] ? m[4] - 1 : r); };
const rule = (s, where, text) => { const r = new X.CConditionalFormattingRule(); r.type = A.ECfType.expression; r.ranges = where.split(' ').map(at); const f = new X.CFormulaCF(); f.Text = text; r.aRuleElements = new X.CConditionalFormattingRule().aRuleElements; r.aRuleElements.push(f); s.addCFRule(r); return r; };
const start = () => { sheets.forEach(s => s.initConditionalFormattingFormulas && s.initConditionalFormattingFormulas()); C.History.TurnOn(); wb.dependencyFormulas.buildDependency(); wb.snapshot = wb._getSnapshot(); };
const say = () => wb.aWorksheets.map(s => Object.values(s.aConditionalFormattingRules || {}).map(r => r.ranges.map(x => x.getName()).join() + ' ' + r.aRuleElements[0].Text).join('; '));
const step = act => { C.History.Create_NewPoint(); C.History.StartTransaction(); act(); C.History.EndTransaction(); };
return {w, X, C, A, H, wb, sheets, at, rule, start, say, step};
};

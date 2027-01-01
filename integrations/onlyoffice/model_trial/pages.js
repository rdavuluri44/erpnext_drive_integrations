// Pages of people in one file, who exchange the changes as the editor sends them (P61)
module.exports = (tree, sheets) => {
const make = () => {
	const S = require('./workbook.js')(tree, sheets), {C, wb, A} = S, co = C.CollaborativeEditing, p = {S, out: [], log: []};
	co.GetEditorApi = () => A.editor;
	co.m_oLogicDocument = A.editor;
	A.editor.wbModel = wb;
	A.editor.collaborativeEditing = co;
	C.sendClientLog = (l, t) => p.log.push(String(t).slice(0, 300));
	A.editor.CoAuthoringApi = {saveChanges: s => p.out.push(...s), sendClientLog: C.sendClientLog, onUnSaveLock() {}};
	A.editor.sendEvent = () => {};
	// what sendChanges does after each save, the undo's too: the editor's notes of rows and columns that came and went are for what is not sent yet
	const saved = () => { co.clearRecalcIndex(); co.m_oInsertRows = {}; co.m_oInsertColumns = {}; };
	co.CoHistory.saveChanges = s => { p.out.push(...s); saved(); };
	A.editor.binaryChanges = false;
	A.editor._loadFonts = (m, f) => f();
	// the window that says a long step is running: nobody waits for it here, the step is done at once
	if (S.X.showSlowStep) S.X.showSlowStep = then => then(() => {});
	p.act = f => {
		S.step(f);
		const [s, all] = wb.SerializeHistory();
		saved();
		C.History.Clear();
		co.CoHistory.AddOwnChanges(all, null);
		return s;
	};
	p.get = s => {
		if (s.length) wb.DeserializeHistory(s, null);
		C.History.Clear();
		wb.aCollaborativeActions = [];
	};
	p.undo = () => {
		p.out = [];
		p.log = [];
		co.Undo();
		return p.out;
	};
	// pressed while somebody else holds the cells: no lock is given. True: the step can be tried again; false: it is given up for good
	p.denied = () => {
		const ask = co.askUndoLocks, n = co.CoHistory.OwnRanges.length;
		co.askUndoLocks = (locks, callback) => callback(false);
		try {
			if (p.undo().length) throw new Error('an undo without its locks has sent something');
		} finally {
			co.askUndoLocks = ask;
		}
		return co.CoHistory.OwnRanges.length === n;
	};
	return p;
};
const val = (S, s, where, text) => {
	const {X, A} = S, v = new X.CDataValidation(), F = A.CDataFormula || X.CDataFormula;
	v.type = A.EDataValidationType.List;
	v.ranges = where.map(S.at);
	v.formula1 = new F(text);
	s.dataValidations = s.dataValidations || new X.CDataValidations();
	s.dataValidations.elems.push(v);
	if (v._init) v._init(s);
	return v;
};
const line = (p, o, sheet = 0) => {
	const {A, C} = p.S, s = p.S.sheets[sheet], I = A.c_oAscInsertOptions, D = A.c_oAscDeleteOptions, row = o.row, a = o.at, b = o.at + o.n - 1;
	const box = row ? new A.Range(0, a, C.gc_nMaxCol0, b) : new A.Range(a, 0, b, C.gc_nMaxRow0);
	if (o.add) {
		if (row) s.insertRowsBefore(a, o.n); else s.insertColsBefore(a, o.n);
		s.shiftDataValidation(true, row ? I.InsertRows : I.InsertColumns, box, true);
	} else {
		s.shiftDataValidation(false, row ? D.DeleteRows : D.DeleteColumns, box, true);
		if (row) s.removeRows(a, b); else s.removeCols(a, b);
	}
};
return {make, val, line};
};

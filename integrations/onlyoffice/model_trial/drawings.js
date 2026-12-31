// The locks that the undo of a chart, a shape and a picture asks for (P61). The chart is put in by the editor's own code, only the painting is left out:
// a chart made by hand has no lists in it, and the undo of a list looks different. node drawings.js TREE
const T = require('./pages.js')(process.argv[2]);
let wrong = 0;
const say = (name, got, right) => { if (got !== right) wrong++; console.log(got === right ? 'right' : 'WRONG', name + ':', got, got === right ? '' : ', right is ' + right); };
const nothing = () => {};
const names = {};						// the number that the editor gives a drawing: the name used here
const controller = p => {
	const {S} = p, F = S.w.AscFormat, s = S.sheets[0], Asc = S.w.Asc, all = F.DrawingObjectsController.prototype, res = Object.create(all);
	res.drawingObjects = Object.assign(Object.create(F.DrawingObjects.prototype), {getWorksheetModel: () => s, getWorksheet: () => ({model: s}), convertMetric: v => v / 4,
		getScrollOffset: () => ({getX: () => 0, getY: () => 0}), getContextWidth: () => 900, getContextHeight: () => 600, sendGraphicObjectProps: nothing, showDrawingObjects: nothing});
	Object.assign(res, {count: 0, selectedObjects: [], selection: {}, objectsForRecalculate: {}, startRecalculate: nothing, resetSelection: nothing, selectObject: nothing, recalculate: nothing});
	res.getChartSpace = function (...options) { this.made = all.getChartSpace.apply(this, options); names[this.made.Id] = 'chart' + ++this.count; return this.made; };
	res.getSelectedObjectsByTypes = function () { return {charts: this.made ? [this.made] : []}; };
	Object.assign(Asc.editor.wb = Asc.editor.wb || {}, {StartAction: nothing, FinalizeAction: nothing, wsViews: []});
	return res;
};
const chart = c => {
	const {S} = c.p, Asc = S.w.Asc, o = new Asc.asc_ChartSettings();
	o.putType(0);
	o.putStyle(2);
	o.putRange("'" + S.sheets[0].getName() + "'!$A$1:$A$9");
	o.putInColumns(true);
	c.addChartDrawingObject(o);
};
const other = (kind, id) => c => {
	const F = c.p.S.w.AscFormat, it = new F[kind]();
	names[it.Id] = id;
	it.setBDeleted(false);
	it.setWorksheet(c.p.S.sheets[0]);
	it.checkDrawingUniNvPr();
	it.getUniNvProps().setCNvPr(new F.CNvPr());
	it.getUniNvProps().cNvPr.setName(id);
};
const undo = (name, before, does, right) => {
	const p = T.make(), {X, C} = p.S, co = C.CollaborativeEditing, c = Object.assign(controller(p), {p});
	p.S.A.editor.isSkipAddIdToBaseObject = false;
	C.g_oIdCounter.Set_UserId('1');
	for (let r = 1; r <= 9; r++) p.S.sheets[0].getRange2('A' + r).setValue(String(r));
	p.S.start();
	co.m_nUseType = -1;					// others are in the file
	before.forEach(f => p.act(() => f(c)));
	p.act(() => does(c));
	const get = X.getUndoLocks;
	let locks;
	X.getUndoLocks = (reverse, note) => locks = get(reverse, note);
	p.undo();
	X.getUndoLocks = get;
	say(name, locks ? locks.map(l => names[l.info] || l.info).sort().join() : 'no lock is known', right);
	if (process.env.SHOW && !locks) console.log(p.log.join(' | '));
};
const gone = c => c.p.S.sheets[0].Drawings.map(x => x.graphicObject).forEach(x => x.setBDeleted(true));
undo('a chart', [], chart, 'chart1');
undo('two charts in one step', [], c => { chart(c); chart(c); }, 'chart1,chart2');
undo('a second chart', [chart], chart, 'chart2');
undo('a chart deleted', [chart], gone, 'chart1');
undo('two charts deleted in one step', [chart, chart], gone, 'chart1,chart2');
undo('a chart moved', [chart], c => c.made.spPr.xfrm.setOffX(200), 'chart1');
undo('a shape', [], other('CShape', 'shape1'), 'shape1');
undo('a picture', [], other('CImageShape', 'picture1'), 'picture1');
undo('a shape and a picture in one step', [], c => { other('CShape', 'shape1')(c); other('CImageShape', 'picture1')(c); }, 'picture1,shape1');
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);

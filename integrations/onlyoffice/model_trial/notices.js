// The notices inside the editor, as they are heard in the editor (P61). A page that swallows one shows faults that the editor doesn't have: a formula with a table's name once
// kept the old area in a check, because nobody told it of the new one. So no check may put its own handlers in, and a notice nobody hears must stand here with the reason.
const HARMLESS = {
	cleanCellCache: 'draws the cells again', drawWS: 'draws', drawSelection: 'draws', drawFrozenPaneLines: 'draws', showDrawingObjects: 'draws', updateScrollVisibility: 'draws',
	changeWorksheetUpdate: 'draws: widths and heights of the shown cells', changeSheetViewSettings: 'draws', updateGroupData: 'draws the bar of the groups', updatePrintPreview: 'draws',
	updateWorksheetByModel: 'the sheets shown in the window', undoRedoHideSheet: 'the sheets shown in the window', showWorksheet: 'the sheet shown', asc_onSheetsChanged: 'the sheet tabs',
	asc_onUpdateTabColor: 'the sheet tabs', asc_onUpdateSheetViewSettings: 'the settings shown', onChangePageSetupProps: 'the page breaks shown', asc_onUpdateFormulasViewSettings: 'the settings shown',
	setSelection: 'the marked cells', getSelectionState: 'the marked cells', setSelectionState: 'the marked cells', cleanSelection: 'the marked cells', clearFindResults: 'the search',
	changeDocument: 'the search and the arrows to the cells of a formula', toggleAutoCorrectOptions: 'a button', cleanCutData: 'the frame round copied cells', cleanCopyData: 'the frame round copied cells',
	updateCellWatches: 'the watch window', changeCellWatches: 'the watch window', asc_onUpdateCellWatches: 'the watch window', asc_onFilterInfo: 'the filter shown in the ribbon',
	asc_onChangeActiveNamedSheetView: 'the list of the sheet views',
	asc_onLockDefNameManager: 'the window of the names, and whether a name may be made there', asc_onEditDefName: 'the window of the names', asc_onDelDefName: 'the window of the names',
	addComment: 'the list of comments beside the sheet', removeComment: 'the list of comments beside the sheet', asc_onHideComment: 'the balloon of a comment', asc_onChangeComments: 'the list of comments beside the sheet',
	asc_onRemoveComments: 'the list of comments beside the sheet',
	asc_onError: 'a message to the person; the step itself is refused beside it', setCanUndo: 'a button', setCanRedo: 'a button', setDocumentModified: 'the save mark', EndTransactionCheckSize: 'stops a step that is too large to be sent; no limit is set here',
};
// what the editor asks of its window, and a page without one answers with nothing
const WINDOW = {
	'api.DocInfo': 'the name of the file, for links to other files', 'api.IsDocumentEditor': 'no: this is the spreadsheet', 'api.isPdfEditor': 'no: this is the spreadsheet',
	'api.asc_GetCalcSettings': 'nothing: the calculation keeps its own defaults', 'api.asc_RemoveTraceArrows': 'draws', 'api.collaborativeEditing': 'asked before it is there, while the workbook is made',
	'api.externalChartCollector': 'charts from other files', 'api.frameManager': 'not inside another document', 'api.isEyedropperStarted': 'a tool of the mouse', 'api.isInkDrawerOn': 'a tool of the mouse',
	'api.isSliderDragged': 'a tool of the mouse', 'api.onWorksheetChange': 'tells plugins', 'api.sync_StartAction': 'the waiting window', 'api.sync_EndAction': 'the waiting window',
	'api.updatePivotTables': 'pivot tables: no case here has one', 'api.wb': 'the window itself',
	'view._cleanCache': 'draws', 'view._cleanCellsTextMetricsCache': 'draws', 'view._cleanPagesModeData': 'draws', 'view._initCellsArea': 'draws', 'view._onUpdateFormatTable': 'draws',
	'view._prepareCellTextMetricsCache': 'draws', 'view._updateDrawingArea': 'draws', 'view._updateGroups': 'draws', 'view._updateRange': 'draws', 'view._updateSlicers': 'slicers: no case here has one',
	'view.cleanSelection': 'the marked cells', 'view.draw': 'draws', 'view.getSelectionMathInfo': 'the sum shown at the bottom', 'view.getSelectionName': 'the marked cells',
	'view.getStartActionForSelectionInfo': 'the name of a step', 'view.scrollType': 'draws', 'view.shiftCellWatches': 'the watched cells: no case here has one',
};
const unheard = {};
process.on('exit', () => {
	const lost = Object.keys(unheard).filter(k => !HARMLESS[k] && !WINDOW[k]);
	if (!lost.length) return;
	console.log('WRONG asked or told, and this page has no answer, see notices.js:', lost.join(', '));
	process.exitCode = 1;
});
module.exports = S => {
	const {X, C, H, wb, sheets} = S, list = X.asc_CHandlersList.prototype, trigger = list.trigger;
	list.trigger = function (name) {
		// the page's own two lists; the workbook that the editor makes for itself, to follow formulas, has an empty one there too
		if ((this === wb.handlers || this === wb.wsHandlers) && !this.hasTrigger(name)) unheard[name] = (unheard[name] || 0) + 1;
		return trigger.apply(this, arguments);
	};
	// the editor's own listeners of a sheet and its tables, made by its own function for opening
	wb.init({}, true);
	// cell/view/WorkbookView.js: where rows and columns came and went, for the places of the locks
	wb.handlers.add('undoRedoAddRemoveRowCols', (id, type, range, isUndo) => {
		const co = C.CollaborativeEditing, isRows = type === H.historyitem_Worksheet_AddRows || type === H.historyitem_Worksheet_RemoveRows;
		const isIn = (type === H.historyitem_Worksheet_AddRows || type === H.historyitem_Worksheet_AddCols) !== (isUndo === true), what = isRows ? 'Rows' : 'Cols';
		const [a, n] = isRows ? [range.r1, range.r2 - range.r1 + 1] : [range.c1, range.c2 - range.c1 + 1];
		co[(isIn ? 'add' : 'remove') + what + 'Range'](id, range.clone(true));
		if (isUndo === true) co['undo' + what](id, n); else co[(isIn ? 'add' : 'remove') + what](id, a, n);
	});
	for (const o of [wb, ...sheets]) {
		const own = o.handlers;
		Object.defineProperty(o, 'handlers', {get: () => own, set: () => { throw new Error('the handlers of the page are the editor\'s own: see notices.js'); }});
	}
};
// a name that the page answers with nothing
module.exports.asked = name => { unheard[name] = 1; };

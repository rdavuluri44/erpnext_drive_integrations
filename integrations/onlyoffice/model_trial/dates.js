// A date filter in a sheet view, by year, month, day, hour, minute and second, on its way to a colleague and to the server: the same period and the same words for the file (P61, register
// OFFICE-8). At the end the same with the time of day cut off, as ONLYOFFICE writes it: hours, minutes and seconds must then go wrong, or this check sees nothing. node dates.js TREE [untouched]
const T = require('./pages.js')(process.argv[2]), untouched = process.argv[3] === 'untouched';
const PARTS = ['Year', 'Month', 'Day', 'Hour', 'Minute', 'Second'], units = A => [6, 4, 1, 2, 3, 5].map((n, i) => {
	const name = 'datetimegroup' + PARTS[i];
	if (A.EDateTimeGroup[name] !== n) throw new Error(name + ' has another number');
	return n;
});
let seed = 20270101;
const random = n => (seed = (seed * 1103515245 + 12345) % 2147483648) % n;
const words = d => PARTS.map(x => d[x] === undefined || d[x] === null ? '-' : d[x]).join(' ');

function round(weak) {
	const [from, to] = [T.make(), T.make()], wrong = {}, tried = {};
	if (weak) for (const p of [from, to]) {
		const E = p.S.X.AutoFilterDateElem.prototype;
		E.Write_ToBinary2 = function (w) { w.WriteLong(this.start); w.WriteLong(this.end); w.WriteLong(this.dateTimeGrouping); };
		E.Read_FromBinary2 = function (r) { this.start = r.GetLong(); this.end = r.GetLong(); this.dateTimeGrouping = r.GetLong(); };
	}
	const {X, A, sheets: [s]} = from.S, of = units(A), want = [];
	for (const p of [from, to]) p.S.start();
	for (let i = 0; i < 1500; i++) {
		// every hour of a day and every minute of an hour come by; the rest is random. The last second of a day, a month and a year too
		const unit = i % 6, last = i < 12, asked = [1950 + random(140), 1 + random(12), 1 + random(28), i % 24, (i * 7) % 60, random(60)];
		if (last) asked.splice(1, 5, 12, 31, 23, 59, 59);
		const d = new X.DateGroupItem(), e = new X.AutoFilterDateElem();
		d.DateTimeGrouping = of[unit];
		PARTS.slice(0, unit + 1).forEach((name, k) => { d[name] = asked[k]; });
		e.convertDateGroupItemToRange(d);
		want.push({unit: PARTS[unit], words: words(d), start: e.start, end: e.end, grouping: e.dateTimeGrouping, elem: e});
	}
	// one view with one column for all of them
	const view = new A.CT_NamedSheetView(), held = new A.CT_NsvFilter(), column = new A.CT_ColumnFilter();
	view.name = 'View1'; view.ws = s; held.tableId = '0'; held.ref = from.S.at('A1:A9'); column.colId = 0;
	column.filter = new X.FilterColumn(); column.filter.ColId = 0; column.filter.Filters = new X.Filters(); column.filter.Filters.Dates = want.map(x => x.elem);
	held.columnsFilter.push(column); view.nsvFilters.push(held);
	const sent = from.act(() => s.addNamedSheetView(view, true));
	if (!sent.length) throw new Error('nothing was sent');
	to.get(sent);
	const got = to.S.sheets[0].aNamedSheetViews.at(-1).nsvFilters[0].columnsFilter[0].filter.Filters.Dates;
	if (got.length !== want.length) throw new Error(got.length + ' dates came of ' + want.length);
	want.forEach((x, i) => {
		const back = new to.S.X.DateGroupItem(), e = got[i];
		if (e) back.convertRangeToDateGroupItem(e);
		tried[x.unit] = (tried[x.unit] || 0) + 1;
		if (!e || e.start !== x.start || e.end !== x.end || e.dateTimeGrouping !== x.grouping || words(back) !== x.words || !(x.start < x.end)) {
			if (!wrong[x.unit]) console.log('   first wrong', x.unit, '| asked', x.words, x.start, x.end, '| came', e ? words(back) + ' ' + e.start + ' ' + e.end : 'nothing');
			wrong[x.unit] = (wrong[x.unit] || 0) + 1;
		}
	});
	return {tried, wrong};
}
const said = (() => { try { return round(false); } catch (e) { return {broke: String(e.stack).split('\n').slice(0, 3).join(' ')}; } })();
console.log('as it is:', JSON.stringify(said));
if (untouched) {
	const shown = !!said.broke || Object.keys(said.wrong).length > 0;
	console.log(shown ? 'the fault shows in the untouched source' : 'NO FAULT in the untouched source: this check proves nothing');
	process.exit(shown ? 0 : 1);
}
const weak = round(true);
console.log('with the time of day cut off:', JSON.stringify(weak));
const sees = ['Hour', 'Minute', 'Second'].every(x => weak.wrong[x] === weak.tried[x]) && ['Year', 'Month', 'Day'].every(x => !weak.wrong[x]);
const right = !said.broke && Object.keys(said.wrong).length === 0;
console.log(right ? 'all right' : 'WRONG', sees ? '' : '| the cut is NOT seen: this check proves nothing');
process.exit(right && sees ? 0 : 1);

// A formula with a table's name follows the table, also above a total row (P61). Nobody tells it when the page swallows the editor's notice: then the sum counts the total too.
// node table-sum.js <folder of sdkjs>
const T = require('./pages.js')(process.argv[2]), WORDS = ['SUM(Table1[Num])', 'SUM(Table1[[#All],[Num]])', 'SUM(Table1[[#Totals],[Num]])', 'SUM(Table1[[#Data],[Num]])'];
const PLACES = ['E1', 'E2', 'F1', 'F2'];
const page = () => {
	const p = T.make(), {A} = p.S, s = p.S.sheets[0], put = (a, v) => s.getRange2(a).setValue(v);
	put('B3', 'Kind');
	put('C3', 'Num');
	for (let r = 4; r <= 8; r++) {
		put('B' + r, 'k' + r);
		put('C' + r, String(r));
	}
	s.autoFilters.addAutoFilter('TableStyleLight9', new A.Range(1, 2, 2, 7));
	s.autoFilters.changeFormatTableInfo('Table1', A.c_oAscChangeTableStyleInfo.rowTotal, true);
	put('C9', '=SUBTOTAL(109,Table1[Num])');
	WORDS.forEach((f, i) => put(PLACES[i], '=' + f));
	p.S.start();
	return p;
};
let wrong = 0;
// out: blocks of [first row, how many], the last one first; kept: the sum of the records that stay
const run = (name, out, kept) => [false, true].forEach(isCells => {
	const A = page(), B = page(), see = p => WORDS.map((f, i) => p.S.sheets[0].getRange2(PLACES[i]).getValueWithoutFormat()).join(), right = [kept, 2 * kept, kept, kept].join();
	A.get(B.act(() => out.forEach(([r, n]) => {
		const s = B.S.sheets[0];
		if (isCells) s.getRange2('B' + r + ':C' + (r + n - 1)).deleteCellsShiftUp(); else T.line(B, {row: true, add: false, at: r - 1, n});
	})));
	const is = [see(B), see(A)], ok = is.every(x => x === right);
	wrong += !ok;
	console.log(ok ? 'right' : 'WRONG', name + (isCells ? ', rows of the table' : ', whole rows') + (ok ? '' : ': ' + is.join(' / ') + ', right is ' + right));
});
run('the last record out', [[8, 1]], 22);
run('the last two records out', [[7, 2]], 15);
run('a record in the middle out', [[5, 1]], 25);
run('three blocks out at once', [[8, 1], [6, 1], [4, 1]], 12);
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exitCode = wrong ? 1 : 0;

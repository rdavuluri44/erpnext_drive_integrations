"""The table of faults per ONLYOFFICE version: what is said from which answers (P61, integrations/onlyoffice/faults.py)."""
import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations/onlyoffice'))
import faults  # noqa: E402

WORDS = 'filtered by words, a view made from it'


OTHERS = {f'case {n}': 'ok' for n in range(faults.CASES[faults.FILTER, 'clean'] - 1)}      # all of `clean` but the one that is asked about


class HiddenRowTests(unittest.TestCase):
    def test_hidden_is_asked_of_a_whole_row(self):
        """Asked of a single cell the editor always says that it is not hidden, and a trial would be right whatever happens."""
        asked = {file.name: re.findall(r'(\w+\(\))?\.GetHidden\(\)', file.read_text(encoding='utf-8')) for file in sorted((ROOT / 'integrations/onlyoffice').glob('*_trial.py'))}
        asked = {name: found for name, found in asked.items() if found}
        self.assertGreater(len(asked), 3, 'the trials that ask')
        self.assertEqual({name: set(found) for name, found in asked.items()}, {name: {'GetEntireRow()'} for name in asked})


class VerdictTests(unittest.TestCase):
    def say(self, answers, entry='OFFICE-17', end='all right'):
        return faults.verdict([{'side': 'image', 'version': 'x', 'said': {'filter_trial.py clean': {'cases': answers, 'end': end}}}], 'image', entry)

    def test_one_wrong_case_means_there(self):
        self.assertEqual(self.say({WORDS: 'WRONG'}, end='wrong: ' + WORDS), ('there', [WORDS]))
        self.assertEqual(self.say({WORDS: 'WRONG'}, end=None)[0], 'there')              # seen wrong stays seen, also in a trial that was cut off

    def test_every_case_right_means_gone(self):
        self.assertEqual(self.say({**OTHERS, WORDS: 'ok', 'case 3': 'WRONG'}, end='wrong: case 3'), ('gone', []))

    def test_a_trial_that_was_cut_off_proves_nothing(self):
        self.assertEqual(self.say({**OTHERS, WORDS: 'ok'}, end=None)[0], 'not known')
        self.assertEqual(self.say({WORDS: 'ok'})[0], 'not known')                       # its other cases are missing

    def test_an_error_in_the_servers_log_is_a_wrong_answer(self):
        self.assertEqual(self.say({**OTHERS, WORDS: 'ok'}, end='wrong: ' + faults.SERVER), ('there', ['clean: ' + faults.SERVER]))

    def test_a_case_that_broke_or_was_not_tried_proves_nothing(self):
        self.assertEqual(self.say({**OTHERS, WORDS: 'broke'}, end='wrong: ' + WORDS)[0], 'not known')
        self.assertEqual(self.say({})[0], 'not known')
        self.assertEqual(self.say({**OTHERS, 'start clean': 'ok'}, 'OFFICE-16')[0], 'not known')          # two of its three cases are missing
        self.assertEqual(faults.verdict([], 'image', 'OFFICE-20')[0], 'not known')

    def all_right(self):
        """Every trial with our build, all cases right."""
        said = {}
        for _, trials, cases in faults.FAULTS.values():
            for script, part in trials:
                said.setdefault((script, part), set()).update(faults.naming(cases, part))
        for trial, cases in said.items():
            cases.update(f'case {n}' for n in range(faults.CASES[trial] - len(cases)))
        said = {' '.join(trial): {'cases': dict.fromkeys(cases, 'ok'), 'end': 'all right'} for trial, cases in said.items()}
        return [{'side': 'ours', 'version': 'x', 'said': said}]

    def test_a_red_case_makes_the_job_red(self):
        def judged(side, trial, change=(), end='all right'):
            cases = {f'case {n}': 'ok' for n in range(faults.CASES[tuple(trial.split(' '))])}
            for case, x in dict(change).items():
                cases.pop(next(iter(cases)))
                cases[case] = x
            return faults.judged({'side': side, 'said': {trial: {'cases': cases, 'end': end}}})
        self.assertEqual(judged('ours', 'lock_trial.py sources', {'a': 'refused'}), ({}, []))
        self.assertEqual(judged('ours', 'lock_trial.py sources', {'a': 'WRONG'}, 'wrong: a'), ({}, ['lock_trial.py sources: a (WRONG)']))
        self.assertEqual(judged('image', 'lock_trial.py sources', {'a': 'WRONG'}, 'wrong: a'), ({'OFFICE-30': ['sources: a (WRONG)']}, []))
        self.assertEqual(judged('image', 'filter_trial.py clean', {WORDS: 'WRONG'}, 'wrong: x'), ({'OFFICE-17': [f'clean: {WORDS} (WRONG)']}, []))
        self.assertEqual(judged('image', 'filter_trial.py clean', {'a': 'WRONG'}, 'wrong: a')[1], ['filter_trial.py clean: a (WRONG)'])     # no entry names it
        for side in ('image', 'ours'):
            self.assertEqual(judged(side, 'lock_trial.py sources', end=None)[1], ['lock_trial.py sources: the trial did not come to its end'])
        self.assertEqual(judged('ours', 'lock_trial.py sources', end='wrong: ' + faults.SERVER)[1], ['lock_trial.py sources: ' + faults.SERVER])
        self.assertEqual(len(faults.judged({'side': 'image', 'said': {'lock_trial.py sources': {'cases': {'a': 'ok'}, 'end': 'all right'}}})[1]), 1)

    def test_an_entry_can_name_other_cases_in_each_part(self):
        entry, cases = 'OFFICE-15', faults.FAULTS['OFFICE-15'][2]
        self.assertEqual(sorted(cases), sorted(part for _, part in faults.FAULTS[entry][1]))

        def found(side, answer, *parts):
            said = {f'filter_trial.py {part}': {'cases': {**dict.fromkeys(cases[part], answer), **{f'case {n}': 'ok' for n in range(faults.CASES[faults.FILTER, part] - len(cases[part]))}},
                                                'end': 'all right' if answer == 'ok' else 'wrong: x'} for part in parts}
            return {'side': side, 'version': 'x', 'said': said}
        known, bad = faults.judged(found('image', 'WRONG', 'clean'))
        self.assertEqual((known[entry], bad), ([f'clean: {case} (WRONG)' for case in cases['clean']], []))
        self.assertEqual(faults.judged(found('image', 'broke', 'clean'))[1], [])                         # the editor had stopped, so no filter window came
        self.assertEqual(len(faults.judged(found('ours', 'broke', 'clean'))[1]), len(cases['clean']))
        self.assertEqual(faults.verdict([found('ours', 'ok', 'view', 'clean')], 'ours', entry), ('gone', []))
        self.assertEqual(faults.verdict([found('ours', 'ok', 'view')], 'ours', entry), ('not known', ['clean: not tried']))

    def test_a_trial_that_has_gone_blind_is_noticed(self):
        """The image we pin has every fault of the table. When its answers are all right, the trial no longer sees the fault, and a right answer with ours says nothing."""
        def image(trial, change=(), name=None, end='all right'):
            cases = {f'case {n}': 'ok' for n in range(faults.CASES[tuple(trial.split(' '))] - len(change))}
            return {'side': 'image', 'image': name or faults.pinned(), 'version': 'x', 'said': {trial: {'cases': {**cases, **dict(change)}, 'end': end}}}
        for trial, entry in (('table_trial.py heading', 'OFFICE-20'), ('table_trial.py rename', 'OFFICE-21')):
            self.assertEqual(faults.judged(image(trial)), ({}, [f'{entry}: {faults.BLIND}']))
            self.assertEqual(faults.judged(image(trial, {'a': 'WRONG'}, end='wrong: a'))[1], [])
            self.assertEqual(faults.judged(image(trial, name='a newer release')), ({}, []))               # there it can be mended
            self.assertNotIn(f'{entry}: {faults.BLIND}', faults.judged(image(trial, end=None))[1])        # cut off: that is said instead
            self.assertIn(f'- {entry}: {faults.BLIND}', self.in_table([*self.all_right(), image(trial)])[1])
            self.assertEqual(self.in_table([*self.all_right(), image(trial)])[0], 1)
            self.assertEqual(self.in_table([*self.all_right(), image(trial, {'a': 'WRONG'}, end='wrong: a')])[0], 0)
        self.assertEqual(faults.judged(image('follow_trial.py left')), ({}, []))                          # one of two parts of its entry: only both together say it
        self.assertEqual(faults.judged({**image('table_trial.py heading'), 'side': 'ours'}), ({}, []))

    def in_table(self, founds):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(faults, 'Path', lambda *a: Path(folder, *a)), mock.patch('builtins.print') as said:
            code = faults.table(founds)
            return code, said.call_args[0][0]

    def test_a_wrong_case_that_no_fault_names_is_told(self):
        self.assertEqual(self.in_table(self.all_right())[0], 0)
        for answer in ('WRONG', 'broke'):
            founds = self.all_right()
            cases = founds[0]['said']['filter_trial.py clean']['cases']
            cases.pop('case 0')
            cases['asked before a release'] = answer
            founds[0]['said']['filter_trial.py clean']['end'] = 'wrong: asked before a release'
            code, text = self.in_table(founds)
            self.assertEqual(code, 1)
            self.assertIn(f'filter_trial.py clean: asked before a release: {answer}', text)
            self.assertNotIn('not proven gone', text)                       # the verdict per fault stays
            founds[0]['side'] = 'image'
            self.assertNotIn('asked before', self.in_table(founds)[1])      # the untouched image may be wrong

    def test_a_known_fault_without_a_repair_is_listed_and_turns_nothing_red(self):
        code, text = self.in_table(self.all_right())
        self.assertEqual(code, 0)
        for entry, fault in faults.NOT_REPAIRED.items():
            self.assertIn(f'| {entry} | {fault} | x | known, not tried here | not repaired | yes |', text)
            self.assertNotIn(entry, faults.FAULTS)

    def test_the_repair_nobody_could_try_and_the_one_with_a_trial_of_its_own(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        said = Path(folder.name, 'start.txt')
        self.assertEqual(faults.start_said(None), None)
        self.assertEqual(faults.start_said(said), 'not known')              # the part never ran
        for text, right in (('RESULT 0 of 149 did not open\n', 'gone'), ('RESULT 1 of 149 did not open: pdf, mixed cache 2\n', 'there'), ('ok    one\n', 'not known'), ('RESULT 0 of 0 did not open\n', 'not known'),
                            ('could not be tried: text, mixed cache 1\nRESULT 0 of 149 did not open\n', 'not known')):
            said.write_text(text, encoding='utf-8')
            self.assertEqual(faults.start_said(said), right, text)
        code, text = self.in_table(self.all_right())
        self.assertEqual(code, 0)
        self.assertIn('| not tried | not tried | not known |', next(line for line in text.splitlines() if line.startswith('| OFFICE-18 |')))
        self.assertIn('| not tried | yes |', next(line for line in text.splitlines() if line.startswith('| OFFICE-37 |')))
        for entry in faults.NOT_TRIED:
            self.assertNotIn(entry, faults.FAULTS)

    def test_the_repair_of_coloured_rules_joins_whole_or_not_at_all(self):
        """It is a step of its own (OFFICE-28): patch, table, count and the round's parts come together."""
        workflow = (ROOT / '.github/workflows/editor-source-trial.yml').read_text(encoding='utf-8')
        joined = {'the patch': (ROOT / 'integrations/onlyoffice/source/45-rules-follow.patch').is_file(), 'the table': 'OFFICE-28' in faults.FAULTS,
                  'the count': (faults.UNDO, 'rule') in faults.CASES, 'the parts': all(f' {part}' in workflow for part in ('undo-rule', 'rule-speed')),
                  'no longer unrepaired': 'OFFICE-28' not in faults.NOT_REPAIRED}
        self.assertEqual(len(set(joined.values())), 1, joined)

    def test_a_trials_last_word(self):
        self.assertEqual(faults.closing(['ok    one\n', 'RESULT clean all right\n'], 'clean', 0), 'all right')
        self.assertEqual(faults.closing(['RESULT clean wrong: one\n'], 'clean', 1), 'wrong: one')
        for lines, code in ((['ok    one\n'], 0), (['RESULT clean all right\n'], 1), (['RESULT clean all right\n'], -9), (['RESULT clean wrong: one\n'], 0), (['RESULT view all right\n'], 0)):
            self.assertIsNone(faults.closing(lines, 'clean', code), (lines, code))

    def test_cases_that_could_not_be_tried_prove_nothing(self):
        """undo_trial.py ends so when a page never got ready; those cases have no line of their own."""
        said = {f'case {n}': 'ok' for n in range(faults.CASES[faults.UNDO, 'cases'] - 1)}
        for last, code in (('not known: case 13', 2), ('wrong: | not known: case 13', 1)):
            end = faults.closing([f'RESULT cases {last}\n'], 'cases', code)
            found = {'side': 'ours', 'version': 'x', 'said': {'undo_trial.py cases': {'cases': said, 'end': end}}}
            self.assertEqual(faults.verdict([found], 'ours', 'OFFICE-24')[0], 'not known', last)

    def test_a_saved_file_that_excel_refuses_is_told_whatever_the_part(self):
        for kind in (faults.EXCEL, faults.UNTIDY):
            founds = self.all_right()
            founds[0]['said']['follow_trial.py stay']['end'] = 'wrong: ' + kind
            code, text = self.in_table(founds)
            self.assertEqual(code, 1)
            self.assertIn('follow_trial.py stay: ' + kind, text)

    def test_what_excel_refuses_in_a_saved_workbook(self):
        import filter_trial as t
        full = '<columnFilter colId="%d"><filter colId="%d"><x:filters><x:filter val="a"/></x:filters></filter></columnFilter>'

        def said(entries, *names):
            with io.BytesIO() as raw:
                with zipfile.ZipFile(raw, 'w') as z:
                    z.writestr('xl/namedSheetViews/namedSheetView1.xml', t.view_xml(entries, *names))
                return t.faults_in(raw.getvalue())

        def refused(*asked):
            text, untidy = said(*asked)
            self.assertEqual(untidy, '')
            return text

        def opened(*asked):
            text, untidy = said(*asked)
            self.assertEqual(text, '', 'Excel opens it')
            return untidy
        self.assertEqual(refused(t.entry(1, full % (0, 0) + full % (1, 1)) + t.entry(2, full % (0, 0)), 'a', 'b'), '')
        self.assertIn('column 2 without a filter', refused(t.entry(1, full % (0, 0) + t.nothing_inside())))
        self.assertIn('column 3 without a filter', refused(t.entry(1, '<columnFilter colId="3"><filter colId="3"/></columnFilter>')))
        self.assertIn('column 0 twice', opened(t.entry(1, full % (0, 0) + full % (0, 0))))
        self.assertIn('column 2 holds the filter of column 3', opened(t.entry(1, full % (2, 3))))
        for column, end in ((7, 'xl/worksheets/sheet1.xml: column 7 twice in the filter'), (8, '')):
            with io.BytesIO() as raw:
                with zipfile.ZipFile(raw, 'w') as z:
                    z.writestr('xl/worksheets/sheet1.xml', f'<worksheet><autoFilter ref="A2:N16"><filterColumn colId="7" hiddenButton="1"/><filterColumn colId="{column}" hiddenButton="1"/></autoFilter></worksheet>')
                self.assertEqual(t.faults_in(raw.getvalue()), ('', end))
        self.assertIn('two views named a', refused('', 'a', 'a'))
        self.assertIn('two views named a', refused('', 'a', 'A'))
        self.assertEqual(refused('', 'n' * 127), '')
        self.assertIn('a name of 128 characters', refused('', 'n' * 128))
        self.assertIn('a name of 128 characters', refused('', 'n' * 126 + '\U0001F600'))
        self.assertEqual(t.EXCEL, 'Excel refuses a saved file')
        self.assertEqual((t.EXCEL, t.UNTIDY), (faults.EXCEL, faults.UNTIDY))

    def test_a_table_heading_without_its_word_in_the_cell_is_refused(self):
        import filter_trial as t

        def said(cell, table='', name='Column1', strings=''):
            with io.BytesIO() as raw:
                with zipfile.ZipFile(raw, 'w') as z:
                    z.writestr('xl/worksheets/_rels/sheet1.xml.rels', '<Relationships xmlns="r"><Relationship Id="a" Type="x/table" Target="../tables/table1.xml"/></Relationships>')
                    z.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="s"><sheetData><row r="4">{cell}</row></sheetData></worksheet>')
                    z.writestr('xl/tables/table1.xml', f'<table xmlns="s" displayName="Data" ref="AB4:AB9" {table}><tableColumns><tableColumn name="{name}"/></tableColumns></table>')
                    z.writestr('xl/sharedStrings.xml', f'<sst xmlns="s"><si><r><t>Col</t></r><r><t>umn1</t></r></si>{strings}</sst>')
                return t.refused_by_excel(raw.getvalue())
        self.assertEqual(said('<c r="AB4" t="s"><v>0</v></c>'), '')
        self.assertEqual(said('<c r="AB4" t="s"><v>1</v></c>', name='two_x000a_lines', strings='<si><t>two\nlines</t></si>'), '')
        self.assertIn('the heading in AB4 is \'\'', said('<c r="AB4" s="1"/>'))
        self.assertIn('the heading in AB4 is \'\'', said(''))
        self.assertIn('the column is \'Town\'', said('<c r="AB4" t="s"><v>0</v></c>', name='Town'))
        self.assertEqual(said('', table='headerRowCount="0"'), '')
        self.assertIn('not a plain text', said('<c r="AB4"><v>2024</v></c>', name='2024'))
        self.assertIn('not a plain text', said('<c r="AB4" t="str"><f>A1</f><v>Column1</v></c>'))
        self.assertEqual(said('<c r="AB4" t="inlineStr"><is><t>2024</t></is></c>', name='2024'), '')

    def test_a_table_heading_without_its_word_in_the_cell_is_refused(self):
        import filter_trial as t

        def said(cell, table='', name='Column1', strings=''):
            with io.BytesIO() as raw:
                with zipfile.ZipFile(raw, 'w') as z:
                    z.writestr('xl/worksheets/_rels/sheet1.xml.rels', '<Relationships xmlns="r"><Relationship Id="a" Type="x/table" Target="../tables/table1.xml"/></Relationships>')
                    z.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="s"><sheetData><row r="4">{cell}</row></sheetData></worksheet>')
                    z.writestr('xl/tables/table1.xml', f'<table xmlns="s" displayName="Data" ref="AB4:AB9" {table}><tableColumns><tableColumn name="{name}"/></tableColumns></table>')
                    z.writestr('xl/sharedStrings.xml', f'<sst xmlns="s"><si><r><t>Col</t></r><r><t>umn1</t></r></si>{strings}</sst>')
                return t.refused_by_excel(raw.getvalue())
        self.assertEqual(said('<c r="AB4" t="s"><v>0</v></c>'), '')
        self.assertEqual(said('<c r="AB4" t="s"><v>1</v></c>', name='two_x000a_lines', strings='<si><t>two\nlines</t></si>'), '')
        self.assertIn('the heading in AB4 is \'\'', said('<c r="AB4" s="1"/>'))
        self.assertIn('the heading in AB4 is \'\'', said(''))
        self.assertIn('the column is \'Town\'', said('<c r="AB4" t="s"><v>0</v></c>', name='Town'))
        self.assertEqual(said('', table='headerRowCount="0"'), '')
        self.assertEqual(said('<c r="AB4" t="s"><v>0</v></c>', name='COLUMN1'), '')
        self.assertIn('the column is', said('<c r="AB4" t="s"><v>0</v></c>', name='Column1 '))
        self.assertIn('not a plain text', said('<c r="AB4"><v>2024</v></c>', name='2024'))
        self.assertIn('not a plain text', said('<c r="AB4" t="str"><f>A1</f><v>Column1</v></c>'))
        self.assertEqual(said('<c r="AB4" t="inlineStr"><is><t>2024</t></is></c>', name='2024'), '')

    def test_what_ran_only_with_ours_is_said_under_the_table(self):
        ours = self.all_right()
        image = {'side': 'image', 'version': 'x', 'said': {k: v for k, v in ours[0]['said'].items() if k != 'undo_trial.py attached'}}
        self.assertIn('Tried only with ours, so the untouched image was not asked: undo_trial.py attached\n', self.in_table([*ours, image])[1] + '\n')
        self.assertNotIn('Tried only with ours', self.in_table(ours)[1])

    def test_a_step_that_could_not_go_on_is_a_broken_trial(self):
        """As follow_trial.py and undo_trial.py write it; the editor's own error stays a wrong answer."""
        for name in (faults.FOLLOW, faults.UNDO):
            self.assertIn("json.dumps({'the trial broke': ", (ROOT / 'integrations/onlyoffice' / name).read_text(encoding='utf-8'))
        lines = self.broke('RuntimeError: the rows were not moved')
        self.assertEqual(faults.read(lines), {'one': 'broke'})
        cases = {**{f'case {n}': 'ok' for n in range(11)}, **faults.read(lines)}
        moved = {'cases': {f'case {n}': 'ok' for n in range(faults.CASES[faults.COPY, 'moved'])}, 'end': 'all right'}
        self.assertEqual(faults.verdict([{'side': 'ours', 'version': 'x', 'said': {'follow_trial.py stay': {'cases': cases, 'end': 'wrong: one'}, 'copy_trial.py moved': moved}}], 'ours', 'OFFICE-23'), ('not known', ['one']))
        place = '(http://localhost:8080/1/sdkjs/cell/sdk-all-min.js:1:2)'
        self.assertEqual(faults.read(self.broke(f'Error: Page.evaluate: TypeError: x is null\n    at y {place}')), {'one': 'WRONG'})

    def test_two_parts_with_one_name_are_told_apart(self):
        self.assertEqual(faults.chosen([], ['undo-more']), [(faults.UNDO, 'more')])
        self.assertEqual(faults.chosen([], ['follow-more']), [(faults.FOLLOW, 'more')])
        self.assertEqual(faults.chosen([], ['stay', 'rows']), [(faults.FOLLOW, 'stay'), (faults.FOLLOW, 'rows')])

    def test_each_trial_gets_the_editor_it_is_made_for(self):
        """Our page opens a view of one's own at the first filter: the trials of ONLYOFFICE's own screens run without it."""
        begun = []
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(faults, 'chosen', lambda only, parts: [(faults.FILTER, 'clean'), (faults.FOLLOW, 'stay'), (faults.UNDO, 'cases')]), \
                mock.patch.object(faults, 'answers', lambda script, part, image: {'cases': {}, 'end': None}), mock.patch('builtins.print'), \
                mock.patch.object(faults, 'start', lambda side, image, kit, bare: begun.append(bare) or 'x'), mock.patch.object(faults, 'Path', lambda *a: Path(folder, *a)):
            found = faults.attempt('ours', 'image', 'kit')
        self.assertEqual(begun, [False, True])
        self.assertEqual(sorted(found['said']), ['filter_trial.py clean', 'follow_trial.py stay', 'undo_trial.py cases'])

    def broke(self, error):
        return ['WRONG one\n', '      ' + json.dumps({'the trial broke': error}) + '\n']

    def test_the_lines_of_a_trial(self):
        self.assertEqual(faults.read(['ok    one\n', '      {"a": 1}\n', 'WRONG two: x\n', '      {}\n', 'WRONG three\n', '      {"the trial broke": "..."}\n', '  WRONG not a case\n']),
                         {'one': 'ok', 'two: x': 'WRONG', 'three': 'broke'})

    @unittest.skipUnless(shutil.which('bash') and sys.platform != 'win32', 'needs bash')
    def test_packed_files_of_before_stop_a_site_and_not_a_branch(self):
        """A branch with newer patches than the packed files has its trials all the same, and its build is red at the end (1 January 2027: a run without a single trial)."""
        workflow = (ROOT / '.github/workflows/editor-source-trial.yml').read_text(encoding='utf-8')
        body = workflow.split('        id: kept\n        run: |\n')[1].split('      - uses: actions/upload-artifact')[0]
        self.assertIn('steps.kept.outputs.wrong', workflow.split('lists-since.js')[1].split('  swap:')[0])
        for ref, proves, code, said in (('refs/heads/p61/x', 1, 0, 'wrong=yes'), ('refs/heads/p198/v4-ed-x', 1, 0, 'wrong=yes'), ('refs/heads/p61/x', 0, 0, ''),
                                        ('refs/heads/main', 1, 1, ''), ('refs/heads/p198/v4', 1, 1, ''), ('refs/heads/main', 0, 0, '')):
            with tempfile.TemporaryDirectory() as folder:
                out = Path(folder, 'out')
                out.touch()
                run = subprocess.run(['bash', '-e', '-c', f'python3() {{ return {proves}; }}\n' + body], cwd=ROOT,
                                     env={**os.environ, 'GITHUB_REF': ref, 'GITHUB_OUTPUT': str(out), 'RUNNER_TEMP': folder}, capture_output=True)
                self.assertEqual((run.returncode, out.read_text().strip()), (code, said), (ref, proves))

    def test_the_worse_of_two_answers_stays(self):
        self.assertEqual(faults.read(['WRONG one\n', '      {}\n', 'ok    one\n']), {'one': 'WRONG'})
        self.assertEqual(faults.read([*self.broke('Timeout'), 'ok    one\n']), {'one': 'broke'})

    def test_a_refusal_is_named_and_is_no_fault(self):
        said = faults.read(['ok    one\n', "      refused ['no lock']\n", 'ok    two\n', "      B: refused ['no lock']; A: done\n"])
        self.assertEqual(said, {'one': 'refused', 'two': 'ok'})
        self.assertEqual(faults.unnamed([{'side': 'ours', 'said': {'x y': {'cases': said, 'end': 'all right'}}}]), [])

    def test_the_editors_own_error_is_the_fault_and_not_a_broken_trial(self):
        place = '(http://localhost:8080/1/sdkjs/cell/sdk-all.js:1:2)'
        self.assertEqual(faults.read(self.broke(f'Error: Page.evaluate: TypeError: x is null\n    at y {place}\n    at eval (<anonymous>:1:1)')), {'one': 'WRONG'})
        # a call of the trial that the editor does not have
        self.assertEqual(faults.read(self.broke(f'Error: Page.evaluate: TypeError: z is not a function\n    at eval (<anonymous>:1:1)\n    at y {place}')), {'one': 'broke'})

    def test_the_number_of_cases_is_the_trials_own(self):
        for (script, part), number in faults.CASES.items():
            path = ROOT / 'integrations/onlyoffice' / script
            if script in (faults.UNDO, faults.LOCK, faults.COPY, faults.HIDDEN, faults.CUT, faults.ARRAY, faults.JOIN) or (script, part) == (faults.FOLLOW, 'rows'):        # their cases are made in loops; the trial itself tells the number
                continue
            tree = ast.parse(path.read_text(encoding='utf-8'))
            named = {n.targets[0].id: n.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}

            def count(d):
                return sum(1 if key else len(named[value.generators[0].iter.id].keys) for key, value in zip(d.keys, d.values))
            found = [count(v) for n in ast.walk(tree) if isinstance(n, ast.Dict) for k, v in zip(n.keys, n.values)
                     if isinstance(k, ast.Constant) and k.value == part and isinstance(v, ast.Dict)]
            self.assertEqual(found, [number], f'{script} {part}')

    def test_the_number_of_cases_made_in_loops(self):
        """No page opens here: each case of undo_trial.py is then said to be not known, once. `more` is asked as faults.py asks it, with the published script at hand."""
        # the checks run without the library that writes workbooks; nothing of it is needed for counting, so a stand-in takes its place, here only
        texts = [(ROOT / 'integrations/onlyoffice' / name).read_text(encoding='utf-8') for name in ('lock_trial.py', 'undo_trial.py', 'follow_trial.py', 'copy_trial.py', 'cut_trial.py', 'array_trial.py', 'join_trial.py')]
        library = {'openpyxl', 'openpyxl.worksheet'} | {name for text in texts for name in re.findall(r'^(?:from|import) (openpyxl[\w.]*)', text, re.M)}
        modules = mock.patch.dict(sys.modules, {name: mock.MagicMock() for name in library})
        modules.start()
        self.addCleanup(modules.stop)
        for name in ('lock_trial', 'undo_trial', 'follow_trial', 'copy_trial', 'cut_trial', 'array_trial', 'join_trial'):
            sys.modules.pop(name, None)
        import array_trial
        import copy_trial
        import cut_trial
        import join_trial
        import lock_trial
        import undo_trial as u

        def closed(*_):
            raise u.Stopped('no page here')
        for (script, part), number in faults.CASES.items():
            if script == faults.LOCK:
                made = {'locks': lock_trial.the_cases, 'asked': lock_trial.the_asked, 'sources': lock_trial.the_sources}[part]()
                self.assertEqual(len({name for name, *_ in made}), number, part)
            elif script == faults.COPY:
                self.assertEqual(len(copy_trial.t.PARTS[part]), number, part)
            elif script == faults.CUT:
                self.assertEqual(sum(cut_trial.the_cases().values()), number, part)
            elif script == faults.ARRAY:
                self.assertEqual(sum(array_trial.the_cases().values()), number, part)
            elif script == faults.JOIN:
                self.assertEqual(len(join_trial.CASES), number, part)
            elif script == faults.UNDO:
                with mock.patch.object(u, 'page', closed), mock.patch.object(u, 'book'), mock.patch.object(u, 'UNKNOWN', []) as unknown, \
                        mock.patch.object(u, 'OLD', str(ROOT)), mock.patch('builtins.print'):
                    own = {'rule': u.rule, 'onto': u.onto, 'sign': u.sign, 'noteplace': u.noteplace}.get(part)        # not among the cases of cases()
                    self.assertEqual(own() if own else u.cases(part), [], part)
                    self.assertEqual(len(set(unknown)), number, part)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_what_a_trial_runs_in_the_page_can_be_read(self):
        """A slip in a quote is seen here, not after half an hour in the editor (it was, 1 January 2027)."""
        codes = {}
        for path in (ROOT / 'integrations/onlyoffice').glob('*_trial.py'):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            filled = {id(n.left) for n in ast.walk(tree) if isinstance(n, ast.BinOp)} | {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
            codes.update({f'{path.name} {n.lineno}': n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                          and id(n) not in filled and '%s' not in n.value and re.match(r'(async ?)?\([\w\s,\[\]{}]*\)\s*=>', n.value)})
        self.assertIn('cut_trial.py', {name.split()[0] for name in codes})
        reader = 'let t="";process.stdin.on("data",d=>t+=d).on("end",()=>{const bad=[];for(const [n,c] of Object.entries(JSON.parse(t)))try{new Function("return ("+c+")")}catch(e){bad.push(n+": "+e.message)}console.log(JSON.stringify(bad))})'
        said = subprocess.run(['node', '-e', reader], input=json.dumps(codes), capture_output=True, text=True, encoding='utf-8', check=True).stdout
        self.assertEqual(json.loads(said), [])

    def test_every_named_case_exists_in_its_trial(self):
        for entry, script, part, cases in ((e, s, p, faults.naming(c, p)) for e, (_, trials, c) in faults.FAULTS.items() for s, p in trials):
            path = ROOT / 'integrations/onlyoffice' / script
            if path.is_file():                                  # the trials of OFFICE-22 to 24 come with their own patches
                words = {n.value for n in ast.walk(ast.parse(path.read_text(encoding='utf-8'))) if isinstance(n, ast.Constant)}
                parts = [w for case in cases for w in case.split(': ')] if script == faults.HIDDEN else cases      # its cases are a step and a thing looked at
                for word in (part, *parts):
                    self.assertIn(word, words, f'{entry}: {script}')


if __name__ == '__main__':
    unittest.main()

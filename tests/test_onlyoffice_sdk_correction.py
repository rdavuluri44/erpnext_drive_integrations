"""P61, register OFFICE-8: the one-statement correction of ONLYOFFICE's date-filter fault; register OFFICE-11: India
dates dd-mmm-yy."""
import gzip
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'integrations/onlyoffice'))
import patch_sdkjs  # noqa: E402

FAULT = 'a();for(;;){var cc=new ya;this.dda.push(cc.Eh(L))}b()'


TIMES = ('ya.prototype.xh=function(L){L.Ya(this.start);L.Ya(this.end);L.Ya(this.fAa)};'
         'ya.prototype.Eh=function(L){this.start=L.fb();this.end=L.fb();this.fAa=L.fb()}')


class Correction(unittest.TestCase):
    def test_the_element_is_read_then_stored(self):
        new, states = patch_sdkjs.corrected(FAULT)
        self.assertEqual(states['date-filter'], 'patched')
        self.assertEqual(new, 'a();for(;;){var cc=new ya;cc.Eh(L);this.dda.push(cc)}b()')
        self.assertEqual(patch_sdkjs.corrected(new)[1]['date-filter'], 'already')

    def test_times_are_written_and_read_as_full_numbers(self):
        new, states = patch_sdkjs.corrected(FAULT + TIMES)
        self.assertEqual((states['date-filter'], states['time-of-day']), ('patched', 'patched'))
        self.assertIn('L.Yw(this.start);L.Yw(this.end);L.Ya(this.fAa)', new)
        self.assertIn('this.start=L.Fw();this.end=L.Fw();this.fAa=L.fb()', new)
        again, states = patch_sdkjs.corrected(new)
        self.assertEqual((again, states['date-filter'], states['time-of-day']), (new, 'already', 'already'))

    def test_one_correction_does_not_depend_on_the_other(self):
        new, states = patch_sdkjs.corrected(FAULT)
        self.assertEqual(states['time-of-day'], 'unknown')
        self.assertIn('cc.Eh(L);this.dda.push(cc)', new)

    def test_an_already_corrected_file_says_so_among_ordinary_code_of_the_same_shape(self):
        # 22 December 2026: the editor's start log said "date-filter correction NOT applied" after every restart,
        # because the corrected shape is ordinary code elsewhere (15 times in 10.0.0 build 169).
        ordinary = ''.join(f'var e{i}=new Q{i};e{i}.Eh(L);this.q{i}.push(e{i});' for i in range(15))
        new, states = patch_sdkjs.corrected(ordinary + FAULT + TIMES)
        self.assertEqual((states['date-filter'], states['time-of-day']), ('patched', 'patched'))
        self.assertEqual(len(patch_sdkjs.FIXED.findall(new)), 16)
        again, states = patch_sdkjs.corrected(new)
        self.assertEqual((again, states['date-filter'], states['time-of-day']), (new, 'already', 'already'))
        self.assertEqual(patch_sdkjs.corrected(ordinary + TIMES)[1]['date-filter'], 'unknown',
                         'ordinary code alone is not taken for the correction')

    def test_an_unknown_build_is_left_alone(self):
        for text in ('nothing here', FAULT + FAULT):
            self.assertEqual(patch_sdkjs.corrected(text), (text, {'date-filter': 'unknown', 'time-of-day': 'unknown',
                                                                  'india-typed-date': 'unknown',
                                                                  'india-date-list': 'unknown'}))


# Shaped like 10.0.0 build 169: the region table, en-IN's list of date formats and the end of the typed-date reader.
CULTURES = ('15369:{lh:15369,Ea:"en-HK",Kh:"024"},16393:{lh:16393,Ea:"en-IN",Ni:2,pi:"-",Kh:"135"},'
            '16394:{lh:16394,Ea:"es-BO",Kh:"135"},')
LISTS = ('16385:"yyyy\\\\-mm\\\\-dd;@".split(","),16393:"[$-14009]dd\\\\-mm\\\\-yyyy;@{[$-14009]dd\\\\-mm\\\\-yy;@".split("{"),'
         '16394:\'dd/mm/yyyy;@{dd/mm/yy;@\'.split("{"),')
TYPED = ('else if(4==da||5==da)J.y=E;J.qub=P(Ja)}null!=J.y&&(30>J.y?J.y=2E3+J.y:100>J.y&&(J.y=1900+J.y))}0<X')
INDIA = CULTURES + LISTS + TYPED


class IndiaDates(unittest.TestCase):
    def test_typed_numbers_get_dd_mmm_yy_in_india_only(self):
        new, states = patch_sdkjs.corrected(INDIA)
        self.assertEqual(states['india-typed-date'], 'patched')
        self.assertIn('J.qub="en-IN"===Ja.Ea?"dd-mmm-yy":P(Ja)}null!=J.y&&(30>J.y?', new)
        self.assertIn('Kh:"135"},16394', new)            # the short date, which sets day-first reading, is unchanged

    def test_dd_mmm_yy_is_first_in_india_list_only(self):
        new, states = patch_sdkjs.corrected(INDIA)
        self.assertEqual(states['india-date-list'], 'patched')
        self.assertIn('16393:"[$-14009]dd\\\\-mmm\\\\-yy;@{[$-14009]dd\\\\-mm\\\\-yyyy;@{', new)
        self.assertIn('16394:\'dd/mm/yyyy;@{', new)
        self.assertIn('16385:"yyyy\\\\-mm\\\\-dd;@"', new)

    def test_india_is_applied_once(self):
        new = patch_sdkjs.corrected(INDIA)[0]
        again, states = patch_sdkjs.corrected(new)
        self.assertEqual(again, new)
        self.assertEqual((states['india-typed-date'], states['india-date-list']), ('already', 'already'))

    def test_a_changed_build_is_left_alone(self):
        for text in (LISTS + TYPED, CULTURES + LISTS + TYPED + TYPED, CULTURES + TYPED.replace('2E3', '2000')):
            new, states = patch_sdkjs.corrected(text)
            self.assertEqual(states['india-typed-date'], 'unknown')
            self.assertNotIn('dd-mmm-yy', new)
        new, states = patch_sdkjs.corrected(CULTURES + TYPED)
        self.assertEqual(states['india-date-list'], 'unknown')
        self.assertEqual(states['india-typed-date'], 'patched')   # each correction stands alone

    def test_the_browsers_copy_is_written_again_when_it_differs(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'sdk-all.js'
            script.write_bytes(b'new')
            packed = Path(folder) / 'sdk-all.js.gz'
            packed.write_bytes(gzip.compress(b'old'))
            packed.chmod(0o444)
            self.assertTrue(patch_sdkjs.refresh_gzip(script, b'new'))
            self.assertEqual(gzip.decompress(packed.read_bytes()), b'new')
            self.assertFalse(patch_sdkjs.refresh_gzip(script, b'new'))
            packed.chmod(0o644)

    def test_an_unknown_build_says_so_with_its_register_entry(self):
        self.assertEqual(patch_sdkjs.REGISTER['india-typed-date'], 'OFFICE-11')
        self.assertEqual(patch_sdkjs.REGISTER['india-date-list'], 'OFFICE-11')


if __name__ == '__main__':
    unittest.main()

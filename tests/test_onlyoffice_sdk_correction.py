"""P61, register OFFICE-8: the one-statement correction of ONLYOFFICE's date-filter fault."""
import sys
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
        self.assertEqual(states, {'date-filter': 'patched', 'time-of-day': 'patched'})
        self.assertIn('L.Yw(this.start);L.Yw(this.end);L.Ya(this.fAa)', new)
        self.assertIn('this.start=L.Fw();this.end=L.Fw();this.fAa=L.fb()', new)
        self.assertEqual(patch_sdkjs.corrected(new), (new, {'date-filter': 'already', 'time-of-day': 'already'}))

    def test_one_correction_does_not_depend_on_the_other(self):
        new, states = patch_sdkjs.corrected(FAULT)
        self.assertEqual(states['time-of-day'], 'unknown')
        self.assertIn('cc.Eh(L);this.dda.push(cc)', new)

    def test_an_unknown_build_is_left_alone(self):
        for text in ('nothing here', FAULT + FAULT):
            self.assertEqual(patch_sdkjs.corrected(text), (text, {'date-filter': 'unknown', 'time-of-day': 'unknown'}))


if __name__ == '__main__':
    unittest.main()

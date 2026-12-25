"""The Desk bar's tray on a thin client (owner, 22 December 2026: "1st line: Thu, 14:05 / 2nd line: 12-Dec-26 / clicking
will open small calendar"; "give speaker icon to left of time / with dropdown volume ctrl with zero as mute"; "give
calculator to the left of speaker / bring it in Alt+tab rotation along with other apps").

Before the person's icon, from the left: the calculator, the speaker, the date and time; thin clients only. The model
(between TRAY-MODEL-BEGIN and -END in www/place_holder.html) is run in node; the glue is checked by its text.
Written with AI assistance.
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
SCRIPT = re.search(r'<script>\{% raw %\}(.*?)\{% endraw %\}</script>', PAGE, re.S).group(1)
MODEL = SCRIPT[SCRIPT.index('/* TRAY-MODEL-BEGIN */'):SCRIPT.index('/* TRAY-MODEL-END */')]
GLUE = SCRIPT[SCRIPT.index('/* TRAY-MODEL-END */'):]
BAR = PAGE[PAGE.index('<header id="ph-top"'):PAGE.index('</header>')]


def node(code):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(MODEL + code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[:1500])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class ClockAndCalendar(unittest.TestCase):
    def test_the_owners_two_lines(self):
        out = node("const T=trayModel();console.log(JSON.stringify([T.clock(new Date(2026,11,10,14,5)),"
                   "T.clock(new Date(2026,0,4,9,7)),T.clock(new Date(2030,6,1,0,0))]));")
        self.assertEqual(out[0], {'time': 'Thu, 14:05', 'date': '10-Dec-26'})
        self.assertEqual(out[1], {'time': 'Sun, 09:07', 'date': '04-Jan-26'})
        self.assertEqual(out[2], {'time': 'Mon, 00:00', 'date': '01-Jul-30'})

    def test_the_month_starts_on_monday_and_marks_today(self):
        out = node("const T=trayModel();console.log(JSON.stringify(T.month(new Date(2026,11,22,10,0))));")
        self.assertEqual(out['title'], 'December 2026', 'the full month and year (owner, 22 December 2026)')
        self.assertEqual(out['head'], ['M', 'T', 'W', 'T', 'F', 'S', 'S'], 'owner, 22 December 2026')
        self.assertEqual(out['weeks'][0], [0, 1, 2, 3, 4, 5, 6], '1 December 2026 is a Tuesday')
        self.assertEqual(out['weeks'][-1], [28, 29, 30, 31, 0, 0, 0])
        self.assertEqual(out['today'], 22)
        self.assertEqual(sum(1 for w in out['weeks'] for d in w if d), 31)

    def test_months_before_and_after_today_marked_only_in_its_own_month(self):
        # owner, 24 December 2026: arrows to the months before and after; today only in its own month
        out = node("const T=trayModel(),d=new Date(2026,11,22,10,0);console.log(JSON.stringify("
                   "[-1,1,2,-12,0].map(s=>T.month(d,s))));")
        self.assertEqual([m['title'] for m in out], ['November 2026', 'January 2027', 'February 2027', 'December 2025',
                                                     'December 2026'])
        self.assertEqual([m['today'] for m in out], [0, 0, 0, 0, 22])
        self.assertEqual(out[0]['weeks'][0], [0, 0, 0, 0, 0, 0, 1], '1 November 2026 is a Sunday')
        self.assertEqual(out[1]['weeks'][0], [0, 0, 0, 0, 1, 2, 3], '1 January 2027 is a Friday')
        self.assertEqual(max(x for w in out[2]['weeks'] for x in w), 28)

    def test_a_shift_from_the_31st_lands_on_the_right_month(self):
        out = node("const T=trayModel();console.log(JSON.stringify([T.month(new Date(2027,0,31),1).title,"
                   "T.month(new Date(2026,2,31),-1).title,T.month(new Date(2026,2,31)).today]));")
        self.assertEqual(out, ['February 2027', 'February 2026', 31])

    def test_february_of_a_leap_year(self):
        out = node("const T=trayModel();console.log(JSON.stringify(T.month(new Date(2028,1,29))));")
        self.assertEqual(max(d for w in out['weeks'] for d in w), 29)

    def test_glue_paints_every_minute_and_opens_this_month(self):
        self.assertIn('minute=setTimeout(paintClock,60000-Date.now()%60000+50);', GLUE)
        self.assertIn("td.setAttribute('aria-current','date')", GLUE)
        self.assertIn("if(n===m.today)td.setAttribute('aria-current','date');", GLUE)
        # opening shows this month again and gives the calendar the keyboard (24 December 2026)
        self.assertIn("$('ph-clock').addEventListener('click',()=>{if(cal.hidden)return;calAt=0;paintCal();place(cal,$('ph-clock'));cal.focus({preventScroll:true});});", GLUE)
        self.assertIn("const m=T.month(new Date(),calAt)", GLUE)
        self.assertIn("['ph-vol','ph-vol-menu'],['ph-clock','ph-cal']]", SCRIPT, 'one popover at a time; a click outside closes')


class CalendarArrows(unittest.TestCase):
    """Owner, 24 December 2026: "give arrows on either side to the months and let users change months to view", "let
    arrow keys work when calendar is highlighted"; agreed table: title "‹ December 2026 ›", the calendar gets the
    keyboard, ‹ › ← → the month before / after, Esc closes."""

    def test_the_arrows_on_either_side_of_the_month(self):
        self.assertIn('<p id="ph-cal-title"><button id="ph-cal-prev" type="button">‹</button>'
                      '<span id="ph-cal-month"></span><button id="ph-cal-next" type="button">›</button></p>', PAGE)
        # only the agreed texts: no hidden names on the arrows (owner, 24 December 2026: "follow the plan")
        self.assertNotIn('Previous month', PAGE)
        self.assertNotIn('Next month', PAGE)
        self.assertIn('<div id="ph-cal" class="ph-pop" role="dialog" aria-labelledby="ph-cal-month" tabindex="-1" hidden>',
                      PAGE)
        self.assertIn("$('ph-cal-prev').addEventListener('click',()=>calMove(-1));$('ph-cal-next').addEventListener('click',()=>calMove(1));", GLUE)
        self.assertNotRegex(PAGE, r'id="ph-cal-(prev|next)"[^>]*title=', 'no tooltips on the arrows')

    def test_left_and_right_keys_and_escape(self):
        self.assertIn("cal.addEventListener('keydown',e=>{if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();e.stopPropagation();calMove(e.key==='ArrowLeft'?-1:1);}", GLUE)
        self.assertIn("else if(e.key==='Escape')$('ph-clock').focus({preventScroll:true});});", GLUE)
        # Esc itself closes every popover (unchanged)
        self.assertIn("document.addEventListener('keydown',e=>{if(e.key==='Escape')closePops();});", SCRIPT)

    def test_the_title_is_written_as_text(self):
        self.assertIn("$('ph-cal-month').textContent=m.title;", GLUE)
        self.assertNotIn("$('ph-cal-title').textContent", GLUE, 'the arrows stay in the title')


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Calculator(unittest.TestCase):
    def keys(self, *seqs):
        code = ("const T=trayModel(),out=[];for(const seq of SEQS){const c=T.calc();for(const k of seq)c.press(k);"
                "out.push(c.view());}console.log(JSON.stringify(out));").replace('SEQS', json.dumps(seqs))
        return node(code)

    def test_basic_arithmetic_each_key_at_once(self):
        out = self.keys(list('2+3*4='), list('7-10='), list('1/4='), list('6*7='), list('0.1+0.2='))
        self.assertEqual([o['value'] for o in out], ['20', '-3', '0.25', '42', '0.3'])

    def test_percent(self):
        out = self.keys(list('200+10%='), list('200-10%='), list('50*10%='), list('50%'))
        self.assertEqual([o['value'] for o in out], ['220', '180', '5', '0.5'])

    def test_equals_repeats_and_operator_alone(self):
        out = self.keys(list('2+3=='), list('5+='), list('9*-3='))
        self.assertEqual([o['value'] for o in out], ['8', '10', '6'], 'a second operator replaces the first (9 − 3)')

    def test_division_by_zero_says_so_and_a_digit_starts_again(self):
        # owner, 22 December 2026: "Cannot divide by 0" (it replaced the proposed "E")
        out = self.keys(list('5/0='), list('5/0=3+4='), list('5/0=') + ['C'], list('0/0='), list('8/0+'))
        self.assertEqual([o['value'] for o in out],
                         ['Cannot divide by 0', '7', '0', 'Cannot divide by 0', 'Cannot divide by 0'])
        self.assertEqual({o['expr'] for o in out[:1] + out[3:]}, {''})

    def test_a_result_too_large_to_show(self):
        # owner, 22 December 2026: "Too large" (it replaced the proposed "E"), for a result beyond what a number holds
        big = ['9'] * 16
        grow = big + ['*'] + big + ['='] * 25
        out = self.keys(grow, grow + list('2='), grow + ['C'], ['-'] + big[:1] + ['-'] + big + ['*'] + big + ['='] * 25,
                        big + ['*'] + big + ['='])
        self.assertEqual([o['value'] for o in out[:4]], ['Too large', '2', '0', 'Too large'])
        self.assertEqual(out[4]['value'], '1e+32', 'still shown while a number holds it (unchanged)')

    def test_the_messages_copy_nothing_and_paint_smaller(self):
        out = node("const T=trayModel(),c=T.calc();for(const k of '5/0=')c.press(k);console.log(JSON.stringify(c.result()));")
        self.assertEqual(out, '')
        self.assertIn("value.toggleAttribute('data-msg',C.result()==='');", GLUE)
        self.assertIn('#ph-calc-value[data-msg]{font-size:20px;', PAGE, 'the message fits the 264-pixel window')
        self.assertNotIn("'E'", MODEL)

    def test_clear_entry_and_backspace(self):
        out = self.keys(list('12+34') + ['CE'] + list('5='), list('123') + ['Back', 'Back'], list('9') + ['Back'],
                        list('12+'))
        self.assertEqual([o['value'] for o in out[:3]], ['17', '1', '0'])
        self.assertEqual(out[3], {'value': '12', 'expr': '12 +'})

    def test_one_dot_and_long_numbers(self):
        out = self.keys(list('1.2.3'), list('.5*2='), ['9'] * 20)
        self.assertEqual(out[0]['value'], '1.23')
        self.assertEqual(out[1]['value'], '1')
        self.assertEqual(len(out[2]['value']), 16)

    def test_keyboard(self):
        code = ("const T=trayModel(),k=e=>T.key(Object.assign({altKey:false,ctrlKey:false,metaKey:false},e));"
                "console.log(JSON.stringify(['7','+','*','x','/','%','Enter','=','Backspace','Escape','Delete',',','a']"
                ".map(key=>k({key})).concat([k({key:'c',ctrlKey:true}),k({key:'v',ctrlKey:true}),k({key:'Tab',altKey:true})])));")
        self.assertEqual(node(code), ['7', '+', '*', '*', '/', '%', '=', '=', 'Back', 'C', 'CE', '.', '', 'copy', '', ''])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Speaker(unittest.TestCase):
    def test_zero_is_mute(self):
        out = node("const T=trayModel();console.log(JSON.stringify([0,1,49,50,100,null].map(T.speaker)));")
        self.assertEqual(out, ['mute', 'low', 'low', 'high', 'high', 'mute'])


class TheBar(unittest.TestCase):
    def test_left_to_right_before_the_person(self):
        order = [BAR.index(x) for x in ('id="ph-calc-open"', 'id="ph-vol"', 'id="ph-clock"', 'id="ph-user"')]
        self.assertEqual(order, sorted(order))
        self.assertIn('<div id="ph-tray" hidden>', BAR, 'hidden until the thin client says it is one')

    def test_the_only_tooltips_are_calculator_and_volume(self):
        tray = BAR[BAR.index('<div id="ph-tray"'):BAR.index('id="ph-user"')]
        self.assertEqual(re.findall(r'title="([^"]*)"', tray), ['Calculator', 'Volume'])

    def test_thin_clients_only(self):
        self.assertIn('if(thinClient&&tray){', GLUE)
        self.assertIn("if(shown||!window.thinclientInfo)return;", GLUE)
        self.assertIn("addEventListener('thinclient-info',appear);", GLUE)

    def test_the_speaker_asks_the_extension_and_shows_only_with_a_card(self):
        self.assertIn("window.postMessage(lv===null?{type:'thinclient-volume-ask',id}:{type:'thinclient-volume-ask',id,level:lv},location.origin)", GLUE)
        self.assertIn("if(e.source!==window||!d||d.type!=='thinclient-volume'||d.id!==id)return;", GLUE)
        self.assertIn('vol.hidden=true', GLUE)
        self.assertIn('<input id="ph-vol-range" type="range" min="0" max="100" step="1" aria-label="Volume">', PAGE)

    def test_the_copy_button_says_copy(self):
        # owner, 22 December 2026: the calculator's copy button says "Copy" (it replaced TEXT_PENDING_OWNER)
        self.assertIn('<button id="ph-calc-copy" type="button" aria-label="Copy" title="Copy">', PAGE)
        self.assertNotIn('TEXT_PENDING_OWNER', PAGE)
        # review, 22 December 2026: nothing on the page changes its name afterwards
        self.assertNotRegex(PAGE, r"ph-calc-copy'\)\.(setAttribute|ariaLabel|title|removeAttribute)")
        self.assertIn("$('ph-calc-copy').append(draw('copy'));", PAGE)
        self.assertIn("$('ph-calc-copy').addEventListener('click',copy);", PAGE)

    def test_the_calculator_is_always_in_ctrl_tab(self):
        # owner, 24 December 2026: also before it was first opened, and it stays after × (its numbers cleared)
        self.assertIn("Object.assign(calcForSwitch,{listed:()=>shown,front:()=>inFront,show:showCalc,", GLUE)
        self.assertNotIn('inRotation', GLUE)
        self.assertIn("function closeCalc(){hideCalc();C=T.calc();paintCalc();}", GLUE)
        self.assertIn("...(calcForSwitch.listed&&calcForSwitch.listed()?['calc']:[]),'user'];", SCRIPT)
        self.assertIn("appShown.push(()=>{if(inFront)hideCalc();});", GLUE)
        self.assertIn("if(id==='calc'){afterWeb=false;if(calcForSwitch.show)calcForSwitch.show();return;}", SCRIPT)
        self.assertIn("front=()=>menuOpen()?'user':calcForSwitch.front&&calcForSwitch.front()?'calc':webFront()?'web':current;", SCRIPT)
        self.assertLess(SCRIPT.index('const calcForSwitch={};'), SCRIPT.index('/* P277-SWITCH-BEGIN */'))

    def test_no_markup_written_by_script(self):
        self.assertNotIn('innerHTML', GLUE)


if __name__ == '__main__':
    unittest.main()

# Face attendance trial on an ordinary phone (P95, 29 November 2026)

What was tried, what it showed, and why the server's face engine changed (decision log, 29 November 2026: "Face engine:
AuraFace replaces SFace"). Two consenting testers (A and B), an ordinary Android 13 phone without depth or infrared
sensors, and 3,336 synthetic strangers. No picture was kept: the trial app stored numbers only, and nobody looked at
the photographs.

## The trial app

A test-only Android app (not in this repository; numbers only, no internet permission):

- **Registration** with a spoken guide: look straight, blink, turn left and right, up and down; five face readings.
- **Attendance check** that asks nothing, like a phone's face unlock: four calm frames looking at the phone. Only
  when the live-face check was unsure did it ask for one small move (a blink or a slight turn).
- **Models:** MediaPipe Face Landmarker (finds the face and its points), AuraFace v1 (who it is), MiniFASNet V2 and
  V1SE (live face or a photo or screen), SFace alongside for comparison until it was removed. Faces were lined up to
  the ArcFace layout from five points, as the server now does.
- **Dim light:** the screen turns white and bright (front camera) or the torch comes on (back camera) after five dark
  frames; the face finder gets a brightened copy below an average brightness of 90.

## Results

### Right person and other person (real faces, uncovered)

| | AuraFace | SFace |
|:--|:--|:--|
| Tester A against own registration | 0.42 to 0.86; a few 0.30 to 0.39 (one in dim light with the torch, two not tagged) | 0.54 to 0.84 |
| Tester B against own registration | 0.48 to 0.83 | 0.60 to 0.87 |
| A against B, either way | at most 0.19 | at most 0.22 |

Never confused between the two testers in 51 live checks.

### Among 3,336 synthetic strangers (ControlFace10K, CC BY 4.0)

Every check was also compared with one template per synthetic person (the mean of its three poses).

| | AuraFace | SFace |
|:--|:--|:--|
| Closest stranger, any check | 0.39 | 0.50 |
| Its own match threshold | 0.40 (raised from 0.30) | 0.363 |
| Would a stranger have been taken for the tester? | no, at 0.40 | yes, above its threshold |

At a first AuraFace threshold of 0.30, a stranger won 5 of the checks made with a mask and tape on the face; that is
why the threshold is 0.40. Re-scoring all 51 live checks: at 0.40 no wrong person, tester A recognised 12 times and
tester B 13 times (26 not recognised, mostly with a mask); at 0.45 tester A would have dropped to 9.

**Caution about the crowd:** the synthetic people are far more alike than real people. To both recognisers, many of
them are near-copies (3,263 of 3,336 have one at 0.70 or more), because the image generator made almost the same face
for the same description. The crowd shows the margin between real faces and a large crowd; it does not measure
accuracy among real staff. That needs a pilot with consenting staff.

### Covered faces

| Condition | AuraFace score of the tester |
|:--|:--|
| Uncovered | mostly 0.42 to 0.86 |
| Tape across forehead and chin, no mask | 0.30 to 0.42; the live-face check was less sure (small move asked) |
| Mask and tape (only the eyes visible) | 0.07 to 0.24: not recognised |
| Mask only | about 0.6 |

The app now says "Not recognised. If you wear a mask, take it off and try again."

### Photographs on a screen

All 10 photographs of tester A shown on a laptop screen were turned down as not live (MiniFASNet 0.00 to 0.39). The
one at 0.39 was asked to blink and could not.

### One face under two names

Tester A registered a second time under another name and was recognised under either name (0.86 against 0.80; with a
mask 0.61 against 0.57). Nothing had stopped the second registration. A check at the start of registration now
refuses a face already registered under another name (0.98 in the test); the server refuses it at enrolment.

### Speed

About 2.5 to 4 seconds per attendance check on the phone (AuraFace about 0.7 s per face reading); about 20 to 33
seconds per registration.

## Limits of this trial

- Two testers, one phone, one office. Real staff, sunlight, helmets, beards, older phones and a crowd of real people
  are still to be tried; thresholds are to be tuned on consenting staff in the field.
- The training data of AuraFace (a commercial dataset it does not name) and of MiniFASNet is not published; the
  legal opinion (P95) covers this.
- MiniFASNet on a single still photograph cannot ask for a move, so the server sends an unsure photograph to a
  person rather than deciding.

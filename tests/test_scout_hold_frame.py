"""2026-11-24 (Nick): holds and single-leg balances are isometric; a still window is never refused.
Single-leg balance (hold_focus "ankle"): framed on the standing ankle and foot on the pad (the lowest part of the stance, found across
the whole clip), joined with any limb clearly moving in the window. Other holds: the whole stance. Clips not marked hold: as before.
Run: python3 tests/test_scout_hold_frame.py"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import scout_story as ss
BODY = (0.35, 0.65, 0.15, 0.95)        # where the person is (x0, x1, y0, y1): head at 15 %, feet on the pad at 95 % of the height
KNEE = (0.45, 0.60, 0.50, 0.70)        # a knee lift (the moving limb)
def frames(w, h, n, box):
    out = []
    for k in range(n):
        f = bytearray(w * h)
        if box:
            x0, x1, y0, y1 = box
            for r in range(int(y0 * h), int(y1 * h)):
                for c in range(int(x0 * w), int(x1 * w)): f[r * w + c] = 40 + 90 * ((k + r + c) % 2)
        out.append(bytes(f))
    return out
SCENE = {"window": None}   # what moves inside the used window: None (perfectly still) or a box
def fake_gray(path, start=0.0, seconds=None, fps=3, w=36, h=64):
    n = max(2, int((seconds or 18) * fps))
    if start < 2.0 and (seconds or 18) > 4:        # the whole clip: he steps onto the pad (the whole body moves) in the first 2 s
        return frames(w, h, n, BODY)
    if start < 2.0:
        return frames(w, h, n, BODY)
    return frames(w, h, n, SCENE["window"])
ss.gray_frames = fake_gray
ss.duration = lambda p: 18.0
ss.video_size = lambda p: (1080, 1920)
seen = []
real_fit = ss.body_fit
def spy_fit(rows, cols, sw, sh, W, WIN):
    seen.append((tuple(round(x, 2) for x in rows), cols)); return real_fit(rows, cols, sw, sh, W, WIN)
ss.body_fit = spy_fit
g = ss.frame_geometry("9:16")
fails = 0
def ok(name, v):
    global fails; print(("PASS " if v else "FAIL ") + name); fails += 0 if v else 1
def fit(extra, a, z):
    seen.clear(); s = {"signed_url": "u1", "start": a, "end": z, **extra}
    ss.banded_fits({"u1": pathlib.Path("clip.mov")}, [(s, a, z)], g); return seen[-1][0]
ANKLE = {"hold": True, "hold_focus": "ankle"}
# 1) single-leg balance, perfectly still window: not refused, framed on the standing ankle and foot on the pad
SCENE["window"] = None
try:
    r = fit(ANKLE, 8.6, 11.8)
    ok("single-leg balance, still: framed, not refused", True)
    ok("single-leg balance, still: the frame reaches the foot on the pad (bottom of the stance)", abs(r[1] - BODY[3]) < 0.03)
    ok("single-leg balance, still: the frame is the lower leg, ankle and foot (not the whole body)", r[0] > 0.6)
except ValueError as e: ok("single-leg balance, still: framed, not refused (" + str(e)[:50] + ")", False)
# 2) single-leg balance with a clear knee lift in the window: follows the knee AND keeps the standing ankle and foot
SCENE["window"] = KNEE
r = fit(ANKLE, 8.6, 11.8)
ok("single-leg balance, knee moving: the frame follows the knee", r[0] <= KNEE[2] + 0.03)
ok("single-leg balance, knee moving: the standing ankle and foot stay in frame", abs(r[1] - BODY[3]) < 0.03)
# 3) another hold (not a single-leg balance), still: the whole stance, not refused
SCENE["window"] = None
r = fit({"hold": True}, 8.6, 11.8)
ok("other hold, still: the whole stance (head to feet), not refused", abs(r[0] - BODY[2]) < 0.03 and abs(r[1] - BODY[3]) < 0.03)
# 4) not a hold: unchanged, a still window is refused as before
try: fit({}, 5.0, 8.0); ok("not a hold: still refused as before", False)
except ValueError as e: ok("not a hold: still refused as before", "can't tell where you move" in str(e))
# 5) not a hold, moving: framed on the movement as before
SCENE["window"] = KNEE
r = fit({}, 8.6, 11.8)
ok("not a hold, moving: framed on the movement, as before", abs(r[0] - KNEE[2]) < 0.03 and abs(r[1] - KNEE[3]) < 0.03)
# 6) a hold with no movement anywhere: the whole picture
ss.gray_frames = lambda path, start=0.0, seconds=None, fps=3, w=36, h=64: frames(w, h, max(2, int((seconds or 18) * fps)), None)
r = fit(ANKLE, 5.0, 8.0)
ok("hold with no movement at all: the whole picture, not refused", r == (round(ss.BODY_HEAD_MARGIN, 2), round(1.0 - ss.BODY_FEET_MARGIN, 2)))
print("ALL PASS" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)

# CFIT Scout STAY GROUNDED stories (2026-10-26). Private previews only; publishing stays off.
#
# scout_source_check : looks at one source video (low resolution, nothing kept) and returns its length, how much
#                      is moving every half second (for picking setup / challenge / win), and whether it looks like a
#                      FINISHED EDIT rather than raw footage (your opening/closing inside it, or several hard cuts).
# scout_story_short  : opening -> SETUP (hook line) -> CHALLENGE -> WIN (payoff line) -> closing, one continuous video:
#                      720x1280, 30 fps, BT.709, one silent stereo track; series tag + title band, CFIT bar.
#                      2026-11-04: ONLY the banded layout (v3) is made; full-screen, v2 and older layouts are refused.
#                      the hook, payoff and (once the voiceover exists) word-by-word captions go in a caption area below it.
import math, pathlib, re, subprocess, tempfile, urllib.parse, urllib.request

FFMPEG = "ffmpeg"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
HOST = "hszormivkbqvpfgfhktm.supabase.co"
SOURCE_BUCKETS = {"cfit-exercise-videos", "cfit-social-exports"}
AUDIO_BUCKETS = {"cfit-int-private-audio", "cfit-social-exports"}   # music tracks; Scout's saved voice reads
MAX_SOURCE_BYTES = 262_144_000   # 2026-11-28 (talk mode): the same 250 MB as the upload limit (was 200 MB)
SIZE, FPS = "720:1280", 30
ROLES = ("setup", "challenge", "win")
LIMITS = {"setup": (1.0, 4.0), "challenge": (2.0, 7.0), "win": (1.5, 5.0)}
MAX_STORY_SECONDS = 13.0
HOOK_SECONDS, PAYOFF_SECONDS = 2.2, 1.8
BRAND_MATCH = 0.55   # thumbnail correlation with your opening/closing (calibrated on your own clips)
CUTS_FLAG = 3        # hard cuts inside a clip that suggest it was already edited
THUMB_W, THUMB_H = 32, 56

def fetch(url, dest, audio=False):
    p = urllib.parse.urlsplit(url or "")
    if p.scheme != "https" or p.hostname != HOST or not p.path.startswith("/storage/v1/object/sign/"):
        raise ValueError("Unsigned or unsupported video link")
    bucket = p.path.split("/storage/v1/object/sign/", 1)[1].split("/", 1)[0]
    suffix = pathlib.PurePosixPath(urllib.parse.unquote(p.path)).suffix.lower()
    if audio:
        if bucket not in AUDIO_BUCKETS or suffix not in (".mp3", ".wav", ".mp4"):
            raise ValueError("Invalid audio source")
    elif bucket not in SOURCE_BUCKETS or suffix not in (".mp4", ".mov", ".m4v"):
        raise ValueError("Invalid video source")
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
        n = 0
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            n += len(chunk)
            if n > MAX_SOURCE_BYTES:
                raise ValueError("Video over 250 MB")
            f.write(chunk)

def duration(path):
    err = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if not m:
        raise ValueError("Could not read the video length")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])

def gray_frames(path, start=0.0, seconds=None, fps=2, w=THUMB_W, h=THUMB_H):
    args = [FFMPEG, "-nostdin", "-v", "error"]
    if start:
        args += ["-ss", f"{start:.3f}"]
    if seconds:
        args += ["-t", f"{seconds:.3f}"]
    args += ["-i", str(path), "-vf", f"fps={fps},scale={w}:{h},format=gray", "-an", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    out = subprocess.run(args, capture_output=True, timeout=90, check=True).stdout
    size = w * h
    return [out[i * size:(i + 1) * size] for i in range(len(out) // size)]

def correlation(a, b):
    n = min(len(a), len(b))
    if not n:
        return 0.0
    ma, mb = sum(a[:n]) / n, sum(b[:n]) / n
    sab = saa = sbb = 0.0
    for x, y in zip(a[:n], b[:n]):
        dx, dy = x - ma, y - mb
        sab += dx * dy; saa += dx * dx; sbb += dy * dy
    return sab / math.sqrt(saa * sbb) if saa and sbb else 0.0

def best_match(frames, brand):
    return round(max((correlation(f, g) for f in frames for g in brand), default=0.0), 3)

def motion_profile(path, seconds):
    """Movement and brightness every half second (brightness 0-255; under ~25 is a black or nearly black picture)."""
    frames = gray_frames(path, 0, min(seconds, 120), fps=2, w=48, h=84)
    motion = [0.0]
    for i in range(1, len(frames)):
        a, b = frames[i - 1], frames[i]
        motion.append(round(sum(abs(x - y) for x, y in zip(a[::5], b[::5])) / len(a[::5]), 2))
    luma = [round(sum(f) / len(f), 1) for f in frames]
    return motion, luma

def hard_cuts(path, seconds):
    err = subprocess.run([FFMPEG, "-hide_banner", "-t", f"{min(seconds, 120):.1f}", "-i", str(path), "-vf", "scale=160:-2,select='gt(scene,0.35)',showinfo", "-an", "-f", "null", "-"],
                         capture_output=True, text=True, timeout=90).stderr
    return [round(float(t), 2) for t in re.findall(r"pts_time:([0-9.]+)", err)]

def source_check(job, get=fetch):
    if job.get("mode") != "scout_source_check" or job.get("publishing_enabled") is not False:
        raise ValueError("Private Scout check required")
    b = job.get("branding") or {}
    if b.get("opening_role") != "opening" or b.get("closing_role") != "closing":
        raise ValueError("Opening and closing roles required")
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        src, first, last = t / "source", t / "opening.mp4", t / "closing.mp4"
        get(job.get("signed_url"), src); get(b.get("opening_signed_url"), first); get(b.get("closing_signed_url"), last)
        dur = duration(src)
        opening_match = best_match(gray_frames(src, 0, min(2.0, dur), fps=6), gray_frames(first, 0, 1.0, fps=6))
        closing_match = best_match(gray_frames(src, max(0.0, dur - 2.5), 2.5, fps=6), gray_frames(last, 0, 2.0, fps=6))
        cuts = [c for c in hard_cuts(src, dur) if 0.8 < c < dur - 0.8]  # cuts at the very start/end don't count
        reasons = []
        if opening_match >= BRAND_MATCH:
            reasons.append(f"starts with your opening clip (match {opening_match:.2f})")
        if closing_match >= BRAND_MATCH:
            reasons.append(f"ends with your closing clip (match {closing_match:.2f})")
        if len(cuts) >= CUTS_FLAG:
            reasons.append(f"{len(cuts)} hard cuts, so it was already edited")
        motion, luma = motion_profile(src, dur)
        width, height = video_size(src)
        return {"status": "SOURCE_CHECKED", "publishing_enabled": False, "duration": round(dur, 2), "fps": 2, "width": width, "height": height,
                "motion": motion, "luma": luma, "opening_match": opening_match, "closing_match": closing_match,
                "cuts": cuts, "finished_edit": bool(reasons), "reasons": reasons}

# ---- layout v2: footage window + caption area ----
V2_TOP, V2_BAR, V2_ZONE = 150, 96, 230
V2_WIN = 1280 - V2_TOP - V2_BAR - V2_ZONE      # 804 px of footage
V2_ZONE_Y = V2_TOP + V2_WIN                    # 954
FONT_NAME = "DejaVu Sans"
GOLD_ASS = "&H0050BEF2&"                       # #F2BE50 in ASS colour order
MAX_WORDS = 140
TALK_MAX_WORDS, TALK_MAX_SECONDS = 650, 180.0
TALK_MUSIC_VOL = 0.28   # Nick (Nov 28): 4 dB quieter so his voice is clearly in front: music 8.1 dB under his voice on Day 11 (was 0.45 = 4.0 dB under)   # 2026-11-28 (Nick): a talk is up to 3 minutes of his own words

def video_size(path):
    err = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    return size_from_probe(err)

def size_from_probe(err):
    """The picture size as players (and ffmpeg's own frame reading) show it: an iPhone portrait clip is stored sideways
    with a 90° rotation note, so width and height are swapped for 90°/270° (2026-11-04: was read as landscape)."""
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    if not m:
        return (720, 1280)
    w, h = int(m[1]), int(m[2])
    rest = err[m.end():]
    nxt = re.search(r"\n\s*Stream #", rest)              # only the rotation note of this same video stream
    rest = rest[:nxt.start()] if nxt else rest
    r = re.search(r"rotation of (-?\d+(?:\.\d+)?) degrees", rest) or re.search(r"\brotate\s*:\s*(-?\d+(?:\.\d+)?)", rest)
    if r and round(abs(float(r[1]))) % 180 == 90:
        w, h = h, w
    return (w, h)

def ass_time(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

def ass_escape(text):
    return str(text).replace("\\", "").replace("{", "(").replace("}", ")")

def check_words(words, story_len, most=MAX_WORDS):
    """Spoken words with exact times on the story timeline (from the voice service): [{start, end, text}]."""
    if not words:
        return []
    if not isinstance(words, list) or len(words) > most:
        raise ValueError(f"Caption words must be a list of at most {most} words")
    out = []
    for w in words:
        a, z, txt = float(w.get("start", -1)), float(w.get("end", -1)), clean(w.get("text"), 24)
        if not txt:
            continue
        if not (0 <= a <= z <= story_len + 0.05):
            raise ValueError("A caption word is timed outside the story")
        out.append((a, z, txt))
    return out

def captions_ass(path, story_len, hook="", payoff="", setup_end=0.0, win_start=0.0, words=()):
    """Caption area text: hook (white) over the setup, payoff (gold) over the win, or, with a voiceover,
    the spoken words up to 3 at a time with the word being spoken in gold. Always below the footage."""
    cy = V2_ZONE_Y + V2_ZONE // 2
    lines = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 720", "PlayResY: 1280", "WrapStyle: 2", "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             f"Style: Cap,{FONT_NAME},62,&H00FFFFFF,&H00FFFFFF,&H00391210,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,5,40,40,0,1",
             f"Style: Line,{FONT_NAME},52,&H00FFFFFF,&H00FFFFFF,&H00391210,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,40,40,0,1",
             "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    pos = f"{{\\pos(360,{cy})}}"
    if words:
        groups = [list(words[i:i + 3]) for i in range(0, len(words), 3)]
        for gi, g in enumerate(groups):
            hold = groups[gi + 1][0][0] if gi + 1 < len(groups) else story_len
            for k, (a, z, _) in enumerate(g):
                end = g[k + 1][0] if k + 1 < len(g) else (hold if hold - z < 1.0 else z + 0.3)   # stay through short pauses
                text = " ".join((f"{{\\c{GOLD_ASS}}}{ass_escape(w)}{{\\c&H00FFFFFF&}}" if j == k else ass_escape(w)) for j, (_, _, w) in enumerate(g))
                lines.append(f"Dialogue: 0,{ass_time(a)},{ass_time(min(end, story_len))},Cap,,0,0,0,,{pos}{text}")
    else:
        if hook:
            lines.append(f"Dialogue: 1,{ass_time(0)},{ass_time(setup_end)},Line,,0,0,0,,{pos}{ass_escape(hook).replace(chr(10), chr(92) + 'N')}")
        if payoff:
            lines.append(f"Dialogue: 1,{ass_time(win_start)},{ass_time(story_len)},Line,,0,0,0,,{pos}{{\\c{GOLD_ASS}}}{ass_escape(payoff).replace(chr(10), chr(92) + 'N')}")
    pathlib.Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")

def clean(s, n):
    return re.sub(r"[^A-Za-z0-9 .,!?'&#|-]", "", str(s or "")).strip()[:n]

def wrap(text, width=20):
    """Break an on-screen line into at most two balanced lines so it never touches the edges."""
    if len(text) <= width:
        return text
    words = text.split(); best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        if best is None or max(len(a), len(b)) < best[0]:
            best = (max(len(a), len(b)), a + "\n" + b)
    return best[1] if best else text

def check_story(job):
    if job.get("mode") != "scout_story_short" or job.get("publishing_enabled") is not False:
        raise ValueError("Private Scout story required")
    b = job.get("branding") or {}
    if b.get("opening_role") != "opening" or b.get("closing_role") != "closing":
        raise ValueError("Opening and closing roles required")
    segs = job.get("segments")
    if not isinstance(segs, list) or [s.get("role") for s in segs] != list(ROLES):
        raise ValueError("Story needs exactly setup, challenge, win, in that order")
    total = 0.0
    for s in segs:
        a, z = float(s.get("start", -1)), float(s.get("end", -1))
        lo, hi = LIMITS[s["role"]]
        if not (0 <= a < z) or not (lo - 0.001 <= z - a <= hi + 0.001):
            raise ValueError(f"{s['role']} must be {lo:g}-{hi:g} seconds")
        total += z - a
    if total > MAX_STORY_SECONDS + 0.001:
        raise ValueError(f"Story is {total:.1f} s; the most is {MAX_STORY_SECONDS:g} s")
    hook, payoff = clean(job.get("hook"), 40), clean(job.get("payoff"), 48)
    if not hook or not payoff:
        raise ValueError("Hook and payoff lines are required")
    return segs, hook, payoff, total

def text_filter(textfile, size, color, start, end):
    return (f"drawtext=fontfile='{FONT}':textfile='{textfile}':fontsize={size}:fontcolor={color}:"
            f"x=(w-text_w)/2:y=h*0.30:line_spacing=10:box=1:boxcolor=black@0.55:boxborderw=18:enable='between(t,{start:.2f},{end:.2f})'")

BANDED_ONLY = "Only the banded layout is allowed. Nothing was made."
BLUR_SIDES = "gblur=sigma=28,eq=brightness=-0.12"   # 2026-11-04: the original design (EP10, EP18): a soft blurred copy beside the clip

def render_story(job, get=fetch):
    # 2026-11-04, Nick's standing rule: the banded layout (v3) is the ONLY layout for every video. No full-screen, older or
    # default layout, not even as a fallback: anything else is refused before anything is downloaded or made.
    if job.get("layout") != "v3":
        raise ValueError(BANDED_ONLY)
    return render_story_v3(job, get)

# ================= layout v3 (Stage 3, 2026-10-27): platform versions, Nick voice, music =================
# Short version (TikTok, Reels, Shorts): 9:16, the challenge as fast cuts, the voice starts over the opening logo.
# Long version (LinkedIn, Facebook): 4:5, three calm parts, the voice starts when the story starts.
# Captions follow the voice word by word (current word gold) in the caption area, never over the footage.
# Music sits low under the voice and dips while the voice speaks; loudness levelled for social media.
# Nov 12 2026 (Nick: louder): every track is levelled first (quiet intros no longer vanish), then sits about 6-8 dB under the
# voice with a light dip while he speaks (was about 21 dB under = silent on phones).
FRAMES = {
    "9:16": {"W": 720, "H": 1280, "TOP": 150, "BAR": 96, "ZONE": 230, "series": 22, "title": 30, "bar": 21, "cap": 62, "line": 52, "cap_chars": 16, "tag": 46, "tagbar_top": 1140,
             "t3": {"top": 1116, "l1": 30, "l2": 28, "l3": 28, "y": (1146, 1190, 1236)}},
    "4:5":  {"W": 720, "H": 900,  "TOP": 110, "BAR": 70, "ZONE": 170, "series": 18, "title": 24, "bar": 17, "cap": 50, "line": 42, "cap_chars": 20, "tag": 46, "tagbar_top": 778,
             "t3": {"top": 782, "l1": 22, "l2": 28, "l3": 22, "y": (806, 841, 876)}},
}
# End tagline (from the series settings), from TAG_SECONDS before the closing clip to the last frame: a full-width bar in
# the caption-panel navy with a thin gold top line slides in from the left (BAR_SLIDE s), then the tagline fades in
# (TAG_RISE s): the first word of each phrase in gold, the rest white. Below the spoken captions; the footage window is untouched.
TAG_SECONDS, TAG_MAX, TAG_LINE_MAX = 3.0, 60, 30
BAR_SLIDE, TAG_RISE, TAGBAR_SIDE, TAGBAR_BOTTOM = 0.6, 0.5, 0, 0      # full width, to the bottom (like the caption panel)
NAVY_ASS = "&H00391210&"                       # #101239 in ASS colour order
BOX_ASS = "&H73331110&"                        # #101133 at about 55% (see-through caption box, full-screen Shorts)
PANEL_ASS = "&H00260D0B&"                      # #0B0D26, the caption panel navy
# Each clip is shown as large as the whole movement allows (body_fit): upright clips grow until the body reaches the top
# and bottom of the window, wide clips may lose background but never the movement. widen_fits is kept for reference.
SIDE_EDGE, LONG_SIDE_EDGE = 18, 140            # Short: about 684 px wide; Long (4:5): about 440 px wide
BODY_HEAD_MARGIN, BODY_FEET_MARGIN = 0.06, 0.15   # 2026-10-31: more head room (Nick: never crop around part of the movement)
BODY_LEVEL = 0.10                              # movement counts at 10% of the strongest (was 20%: missed slower parts)
BODY_MIN_MOTION = 1.5                          # too little movement to tell where the body is: keep today's width
GOLD_LINE = 2                                  # the thin gold line (main post and tagline bar)

def tagline_lines(text):
    """None when there is no tagline; else 1-2 balanced lines, split after a sentence when possible. Refuses what won't fit."""
    if text is None or str(text).strip() == "":
        return None
    t = re.sub(r"\s+", " ", str(text)).strip()
    if len(t) > TAG_MAX or not re.fullmatch(r"[A-Za-z0-9 .,!?'&|-]+", t):
        raise ValueError(f"End tagline must be 1-{TAG_MAX} plain characters")
    if len(t) <= TAG_LINE_MAX:
        return [t]
    if "|" in t:
        parts = [x.strip() for x in t.split("|")]
        best = min(range(1, len(parts)), key=lambda i: max(len(" | ".join(parts[:i])), len(" | ".join(parts[i:]))))
        lines = [" | ".join(parts[:best]), " | ".join(parts[best:])]
        if max(len(x) for x in lines) > TAG_LINE_MAX:
            raise ValueError("End tagline is too long for two lines")
        return lines
    words = t.split(); best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        score = (max(len(a), len(b)) - (4 if a.endswith((".", "!", "?")) else 0), max(len(a), len(b)))
        if best is None or score < best[0]:
            best = (score, [a, b])
    if max(len(x) for x in best[1]) > TAG_LINE_MAX:
        raise ValueError("End tagline is too long for two lines")
    return best[1]
VERSION_LIMITS = {
    "short": ({"setup": (1.0, 8.0), "challenge": (2.0, 15.0), "win": (1.5, 10.0)}, 30.0),   # 2026-11-04: longer stories (were 13 s and 32 s)
    "long":  ({"setup": (2.0, 10.0), "challenge": (3.0, 25.0), "win": (4.0, 15.0)}, 180.0),   # 2026-12-04 (Nick): posts asked for in the chat may run up to 3:00; Scout's builder keeps every other Long at 45 s
}
MIN_PARTS, MAX_PARTS = 2, 12

def parts_ok(segs):
    """2-12 parts in order: the setup first, the win last, challenges between (a part may be its own clip)."""
    if not isinstance(segs, list) or not MIN_PARTS <= len(segs) <= MAX_PARTS:
        return False
    return [s.get("role") for s in segs] == ["setup"] + ["challenge"] * (len(segs) - 2) + ["win"]
CUT_SECONDS = 1.6

def frame_geometry(frame):
    if frame not in FRAMES:
        raise ValueError("Frame must be 9:16 or 4:5")
    g = dict(FRAMES[frame])
    g["WIN"] = g["H"] - g["TOP"] - g["BAR"] - g["ZONE"]
    g["ZONE_Y"] = g["TOP"] + g["WIN"]
    return g

def challenge_cuts(start, end, cuts):
    """Fast cuts: `cuts` short pieces spread evenly across the challenge (Scout uses the same formula)."""
    length = end - start
    if cuts <= 1:
        return [(start, end)]
    piece = min(CUT_SECONDS, length / cuts)
    step = (length - piece) / (cuts - 1)
    return [(round(start + i * step, 3), round(start + i * step + piece, 3)) for i in range(cuts)]

def story_pieces(segs, cuts):
    pieces = []
    for s in segs:
        a, z = float(s["start"]), float(s["end"])
        if s["role"] == "challenge":
            pieces += [(s, x, y) for x, y in challenge_cuts(a, z, cuts)]
        else:
            pieces.append((s, a, z))
    return pieces

# ---- Hook clip (Nov 16 2026, Nick's rules; tested on his hip mobility videos before going live) ----
# Right after the opening branding: a 1.5 s teaser of the most dynamic exercise in the post, mid-movement. Everything after it is
# exactly as without a hook. Later pieces may include the hook's seconds inside a longer stretch; the exact 1.5 s never plays again
# on its own. A job without "hook" is rendered exactly as before (this code is not reached).
HOOK_CLIP_SECONDS, HOOK_EDGE = 1.5, 1.0     # the hook length; never the first or last second of a video (getting in / out of position)

def hook_scores(motion, dur, within=None):
    """[(start, score, samples)] for every 1.5 s window on the half-second grid, inside the video minus its first and last second.
    motion[k] = movement between the frames at (k-1)*0.5 s and k*0.5 s (motion_profile)."""
    out = []
    for i in range(len(motion)):
        a = i * 0.5
        lo, hi = (within[0], within[1]) if within else (HOOK_EDGE, dur - HOOK_EDGE)   # inside the seconds Scout's look says the exercise is performed
        if a < lo - 1e-6 or a + HOOK_CLIP_SECONDS > hi + 1e-6:
            continue
        ks = [i + 1, i + 2, i + 3]
        if ks[-1] >= len(motion):
            continue
        out.append((a, round(sum(motion[k] for k in ks), 2), [motion[k] for k in ks]))
    return out

def pick_hook(srcs, pieces, profiles, within=None):
    """profiles: {url: (motion, dur)}. Returns {signed_url, start, end, why} or None when no video is long enough."""
    best_src, best_avg = None, -1.0
    for url, (motion, dur) in profiles.items():                     # the most dynamic exercise: most movement in the seconds the post shows
        ks = [k for k in range(1, len(motion)) for s, a, z in pieces if s["signed_url"] == url and a - 1e-6 <= (k - 1) * 0.5 and k * 0.5 <= z + 1e-6]
        avg = sum(motion[k] for k in ks) / len(ks) if ks else 0.0
        if avg > best_avg:
            best_src, best_avg = url, avg
    if best_src is None:
        return None
    motion, dur = profiles[best_src]
    alone = [(a, z) for s, a, z in pieces if s["signed_url"] == best_src]
    w = (within or {}).get(best_src)
    ranked = sorted(hook_scores(motion, dur, w), key=lambda x: (-x[1], x[0]))
    for a, score, samples in ranked:
        z = a + HOOK_CLIP_SECONDS
        if any(pa >= a - 0.25 and pz <= z + 0.25 for pa, pz in alone):   # a later piece would be just these seconds on their own
            continue
        peak = max(motion[1:]) or 1.0
        return {"signed_url": best_src, "start": a, "end": z, "score": score, "samples": samples, "peak": round(peak, 2),
                "avg_in_post": round(best_avg, 2)}
    return None

# ---- Talk mode (2026-11-28, Nick): a founder talk, testimonial or cue-and-correction filmed on a phone ----
# One continuous piece from the first spoken word to the last (nothing cut from the middle), shown whole inside the same banded
# window (no person-tracking: a talk barely moves), HIS OWN SOUND instead of an AI voice, captions word by word from his own
# words (current word gold), the playbook hook as on-screen text in the header, music low under him. Up to 3 minutes.
def check_talk(job):
    segs = job.get("segments")
    if not (isinstance(segs, list) and len(segs) == 1 and segs[0].get("role") == "talk"):
        raise ValueError("A talk is one part (role talk)")
    a, z = float(segs[0].get("start", -1)), float(segs[0].get("end", -1))
    if not (0 <= a < z) or z - a < 1.0 or z - a > TALK_MAX_SECONDS + 0.001:
        raise ValueError(f"A talk must be 1-{TALK_MAX_SECONDS:g} seconds")
    return segs

def talk_title(hook):
    """The playbook hook, word for word, in the header (1 or 2 lines). Refuses rather than shortening his words."""
    t = re.sub(r"\s+", " ", str(hook or "")).strip()
    if not t:
        return None
    if len(t) > 90:
        raise ValueError("The hook is too long for the header (90 characters at most); nothing was made")
    if len(t) <= 34:
        return [t]
    w = t.split(); best = None
    for i in range(1, len(w)):
        l1, l2 = " ".join(w[:i]), " ".join(w[i:])
        if best is None or max(len(l1), len(l2)) < max(len(x) for x in best):
            best = [l1, l2]
    return best

# ---- Mixed videos (2026-11-29, Nick): parts where he speaks (his voice stays on, captions from his exact words) and parts where
# he only moves, or a Library clip (Scout's AI voice may narrate). Rule: if he's speaking, his voice stays on. One video, up to 3 minutes,
# in the order Nick approved (or Scout proposed). Each AI line must end inside its own part: it never talks over him.
MIXED_MAX_PARTS, MIXED_MAX_WORDS = 12, 900

def check_mixed(job):
    parts = job.get("parts")
    if not isinstance(parts, list) or not 1 <= len(parts) <= MIXED_MAX_PARTS:
        raise ValueError(f"A mixed video has 1-{MIXED_MAX_PARTS} parts")
    total, segs = 0.0, []
    for i, p in enumerate(parts):
        kind = p.get("kind")
        if kind not in ("voice", "ai"):
            raise ValueError(f"Part {i + 1}: kind must be voice or ai")
        a, z = float(p.get("start", -1)), float(p.get("end", -1))
        if not (0 <= a < z) or z - a < 0.8:
            raise ValueError(f"Part {i + 1} must be at least 0.8 seconds")
        if kind == "voice" and p.get("voice_signed_url"):
            raise ValueError(f"Part {i + 1}: his own voice stays on; no AI voice over it")
        at = float(p.get("voice_at", 0.2))
        words = p.get("words") or []
        if kind == "ai" and words and not p.get("voice_signed_url"):
            raise ValueError(f"Part {i + 1}: AI caption words need the AI voice")
        if kind == "ai" and any(float(w.get("end", 0)) + at > z - a + 0.05 for w in words):
            raise ValueError(f"Part {i + 1}: the AI voice runs past the end of its part (it would talk over the next part); nothing was made")
        total += z - a
        segs.append({"role": "part", "kind": kind, "signed_url": p.get("signed_url"), "start": a, "end": z, "fit_whole": p.get("fit") == "whole",
                     **({"hold": True} if p.get("hold") is True else {}), "words": words, "voice_signed_url": p.get("voice_signed_url"), "voice_at": at})
    if total > TALK_MAX_SECONDS + 0.001:
        raise ValueError(f"The mixed video is {total:.1f} s; the most is {TALK_MAX_SECONDS:g} s")
    return segs

def mixed_words(segs):
    """Every part's caption words on the story clock (his words where he speaks, the AI's where it narrates)."""
    out, t = [], 0.0
    for s in segs:
        at = 0.0 if s["kind"] == "voice" else float(s.get("voice_at", 0.2))
        for w in s.get("words") or []:
            out.append({"start": round(t + at + float(w["start"]), 3), "end": round(t + at + float(w["end"]), 3), "text": w.get("text")})
        t += float(s["end"]) - float(s["start"])
    return out

def check_story_v3(job):
    if job.get("mode") != "scout_story_short" or job.get("publishing_enabled") is not False:
        raise ValueError("Private Scout story required")
    if job.get("mixed") is True:
        return "long", check_mixed(job), 1, frame_geometry("9:16")
    if job.get("talk") is True:
        return job.get("version") if job.get("version") in VERSION_LIMITS else "long", check_talk(job), 1, frame_geometry("9:16")
    version = job.get("version")
    if version not in VERSION_LIMITS:
        raise ValueError("Version must be short or long")
    b = job.get("branding") or {}
    if b.get("opening_role") != "opening" or b.get("closing_role") != "closing":
        raise ValueError("Opening and closing roles required")
    segs = job.get("segments")
    if not parts_ok(segs):
        raise ValueError(f"Story needs {MIN_PARTS}-{MAX_PARTS} parts: setup first, win last, challenges between")
    limits, most = VERSION_LIMITS[version]
    cuts = int(job.get("challenge_cuts", 1))
    if not 1 <= cuts <= 4:
        raise ValueError("Challenge cuts must be 1-4")
    for s in segs:
        a, z = float(s.get("start", -1)), float(s.get("end", -1))
        lo, hi = limits[s["role"]]
        if not (0 <= a < z) or not (lo - 0.001 <= z - a <= hi + 0.001):
            raise ValueError(f"{s['role']} must be {lo:g}-{hi:g} seconds")
    total = sum(z - a for _, a, z in story_pieces(segs, cuts))   # the length viewers see, after the fast cuts
    if job.get("hook_clip") is True:
        total += HOOK_CLIP_SECONDS
    if total > most + 0.001:
        raise ValueError(f"Story is {total:.1f} s; the most is {most:g} s")
    return version, segs, cuts, frame_geometry(job.get("frame") or "9:16")

def caption_groups(words, max_chars, breaks=()):
    """Up to 3 words on screen at a time, but only as many as fit the width (long words: 2 or 1).
    breaks (mixed videos only): part changes on the video clock; a caption never carries words across one."""
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) == 3 or len(" ".join(x[2] for x in cur + [w])) > max_chars or any(cur[-1][1] <= b <= w[0] + 0.001 for b in breaks)):
            groups.append(cur); cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups

def movement_rows(path, spans, w=36, h=64, fps=3):
    """(top, bottom) of where things move across the used parts of a clip, as fractions of its height; None if unclear."""
    energy, pairs = [0.0] * h, 0
    for a, z in spans:
        frames = gray_frames(path, a, z - a, fps=fps, w=w, h=h)
        for p, q in zip(frames, frames[1:]):
            pairs += 1
            for r in range(h):
                energy[r] += sum(abs(x - y) for x, y in zip(p[r * w:(r + 1) * w], q[r * w:(r + 1) * w]))
    if not pairs:
        return None
    energy = [e / pairs / w for e in energy]
    peak = max(energy)
    rows = [r for r, e in enumerate(energy) if e >= max(peak * BODY_LEVEL, 1.0)]
    if peak < BODY_MIN_MOTION or not rows:
        return None
    return rows[0] / h, (rows[-1] + 1) / h

SIDE_MARGIN = 0.06                              # room kept left and right of the movement (hands, feet, equipment)

def movement_cols(path, spans, w=64, h=36, fps=3):
    """(left, right) of where things move across the used parts of a clip, as fractions of its width; None if unclear."""
    energy, pairs = [0.0] * w, 0
    for a, z in spans:
        frames = gray_frames(path, a, z - a, fps=fps, w=w, h=h)
        for p, q in zip(frames, frames[1:]):
            pairs += 1
            for r in range(h):
                for c in range(w):
                    energy[c] += abs(p[r * w + c] - q[r * w + c])
    if not pairs:
        return None
    energy = [e / pairs / h for e in energy]
    peak = max(energy)
    cols = [c for c, e in enumerate(energy) if e >= max(peak * BODY_LEVEL, 1.0)]
    if peak < BODY_MIN_MOTION or not cols:
        return None
    return cols[0] / w, (cols[-1] + 1) / w

def body_fit(rows, cols, sw, sh, W, WIN):
    """As large as possible while the whole movement (with margins) stays in the window: (scaled w, scaled h, crop x, crop y, shown w, shown h)."""
    y0, y1 = max(0.0, rows[0] - BODY_HEAD_MARGIN), min(1.0, rows[1] + BODY_FEET_MARGIN)
    x0, x1 = (max(0.0, cols[0] - SIDE_MARGIN), min(1.0, cols[1] + SIDE_MARGIN)) if cols else (0.0, 1.0)
    s = min(W / ((x1 - x0) * sw), WIN / ((y1 - y0) * sh), max(W / sw, WIN / sh))   # never more zoom than filling the window
    vw, vh = round(sw * s / 2) * 2, round(sh * s / 2) * 2
    dw, dh = min(W, vw), min(WIN, vh)
    cx = min(max((x0 + x1) / 2 * vw - dw / 2, 0), vw - dw)
    cy = min(max((y0 + y1) / 2 * vh - dh / 2, 0), vh - dh)
    return vw, vh, int(cx), int(cy), dw, dh

def widen_fits(rows, sw, sh, W, WIN, edge):
    """True when widening upright footage to W - 2*edge keeps the moving body, with margins, inside the window."""
    if rows is None:
        return False
    scaled_h = (W - 2 * edge) * sh / sw
    if scaled_h <= WIN:
        return True
    keep = WIN / scaled_h
    return rows[0] - BODY_HEAD_MARGIN >= (1 - keep) / 2 and rows[1] + BODY_FEET_MARGIN <= (1 + keep) / 2

def no_final_period(text):
    """On-screen text only: drop the final period(s); question and exclamation marks stay."""
    return re.sub(r"\.+$", "", text) if text else text

def tagbar_box(g, three=False):
    """(left, top, right, bottom) of the end-tagline bar: inside the edges, below the spoken captions."""
    return TAGBAR_SIDE, (g["t3"]["top"] if three else g["tagbar_top"]), g["W"] - TAGBAR_SIDE, g["H"] - TAGBAR_BOTTOM

# Three-line end tagline (from the series settings): line 1 above the tagline, the tagline on one line, line 3 below.
# Line 1 and the tagline fade in after the bar slides in; line 3 pops on (TAG3_POP s) and holds still to the last frame.
TAG3_LINE_MAX, TAG3_MID_MAX, TAG3_POP = 30, 46, 0.25

def tagline_extra(text):
    """Line 1 or line 3: None when empty; plain text up to TAG3_LINE_MAX characters."""
    if text is None or str(text).strip() == "":
        return None
    t = re.sub(r"\s+", " ", str(text)).strip()
    if len(t) > TAG3_LINE_MAX or not re.fullmatch(r"[A-Za-z0-9 .,!?'&|-]+", t):
        raise ValueError(f"Tagline top and bottom lines must be 1-{TAG3_LINE_MAX} plain characters")
    return t

def tagline_single(text):
    """The tagline on one line (three-line layout)."""
    if tagline_lines(text) is None:   # same character rules as the two-line tagline
        return None
    t = re.sub(r"\s+", " ", str(text)).strip()
    if len(t) > TAG3_MID_MAX:
        raise ValueError(f"With a top or bottom line the tagline must fit one line ({TAG3_MID_MAX} characters)")
    return t

def captions_ass_v3(path, g, words, offset, hook="", payoff="", setup_end=0.0, win_start=0.0, story_len=0.0, video_len=0.0, tagline=None, tag_start=None,
                    tag_top=None, tag_bottom=None, cap=None, breaks=()):
    """words: [(start, end, text)] on the voice's own clock; shown on the video clock (offset added).
    Without a voice: hook over the setup, payoff over the win (story clock).
    tagline (1-2 lines): from tag_start (video clock) to the end, the navy bar slides in, then the tagline rises onto it.
    The spoken captions are written exactly as without a tagline."""
    cy = g["ZONE_Y"] + g["ZONE"] // 2
    hook, payoff = no_final_period(hook), no_final_period(payoff)
    # cap (full-screen Shorts, 2026-10-31): {"rect": (x0, y0, x1, y1), "font": px, "chars": n}: the words sit in a small
    # see-through navy box placed clear of the person; nothing else about the captions changes.
    cap_font, line_font, cap_box = g["cap"], g["line"], "1,3,0"
    if cap:
        x0, y0, x1, y1 = cap["rect"]
        cap_font = line_font = int(cap["font"])
        cap_box = "3,8,0"                                    # BorderStyle 3: a box behind the words (see-through navy)
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {g['W']}", f"PlayResY: {g['H']}", "WrapStyle: 2", "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             f"Style: Cap,{FONT_NAME},{cap_font},&H00FFFFFF,&H00FFFFFF,{BOX_ASS if cap else '&H00391210&'},{BOX_ASS if cap else '&H00000000'},-1,0,0,0,100,100,0,0,{cap_box},5,30,30,0,1",
             f"Style: Line,{FONT_NAME},{line_font},&H00FFFFFF,&H00FFFFFF,{BOX_ASS if cap else '&H00391210&'},{BOX_ASS if cap else '&H00000000'},-1,0,0,0,100,100,0,0,{'3,8,0' if cap else '1,0,0'},5,30,30,0,1"]
    if tagline:
        lines += [f"Style: TagBar,{FONT_NAME},20,{PANEL_ASS},{PANEL_ASS},{PANEL_ASS},&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
                  f"Style: Tag,{FONT_NAME},{g['tag']},&H00FFFFFF,&H00FFFFFF,{PANEL_ASS},&H80000000,-1,0,0,0,100,100,0,0,1,1,2,5,0,0,0,1"]
    lines += ["[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    pos = f"{{\\pos({g['W'] // 2},{cy})}}"
    if cap:
        pos = f"{{\\an5\\pos({(x0 + x1) // 2},{(y0 + y1) // 2})}}"
    if words:
        timed = [(a + offset, z + offset, w) for a, z, w in words]
        groups = caption_groups(timed, int(cap["chars"]) if cap else g.get("cap_chars", 16), breaks)
        for gi, grp in enumerate(groups):
            hold = groups[gi + 1][0][0] if gi + 1 < len(groups) else video_len
            for k, (a, z, _) in enumerate(grp):
                end = grp[k + 1][0] if k + 1 < len(grp) else (hold if hold - z < 1.0 else z + 0.3)
                shown = [w if j < len(grp) - 1 else no_final_period(w) for j, (_, _, w) in enumerate(grp)]
                text = " ".join((f"{{\\c{GOLD_ASS}}}{ass_escape(w)}{{\\c&H00FFFFFF&}}" if j == k else ass_escape(w)) for j, w in enumerate(shown))
                lines.append(f"Dialogue: 0,{ass_time(a)},{ass_time(min(end, video_len))},Cap,,0,0,0,,{pos}{text}")
    else:
        if hook:
            lines.append(f"Dialogue: 1,{ass_time(offset)},{ass_time(offset + setup_end)},Line,,0,0,0,,{pos}{ass_escape(hook).replace(chr(10), chr(92) + 'N')}")
        if payoff:
            lines.append(f"Dialogue: 1,{ass_time(offset + win_start)},{ass_time(offset + story_len)},Line,,0,0,0,,{pos}{{\\c{GOLD_ASS}}}{ass_escape(payoff).replace(chr(10), chr(92) + 'N')}")
    three = bool(tagline) and bool(tag_top or tag_bottom)
    if tagline:
        x0, y0, x1, y1 = tagbar_box(g, three)
        w, h = x1 - x0, y1 - y0
        slide, fade_end = int(BAR_SLIDE * 1000), int((BAR_SLIDE + TAG_RISE) * 1000)
        mv = lambda y: f"\\an7\\move({x0 - w},{y},{x0},{y},0,{slide})"
        sh = 14 if g["H"] > 1000 else 6                                   # soft shadow above the bar, so it lifts off the footage
        lines.append(f"Dialogue: 2,{ass_time(tag_start)},{ass_time(video_len)},TagBar,,0,0,0,,{{{mv(y0 - sh // 2)}\\1c&H000000&\\1a&H70&\\blur{sh // 2}\\p1}}m 0 0 l {w} 0 {w} {sh} 0 {sh}{{\\p0}}")
        lines.append(f"Dialogue: 3,{ass_time(tag_start)},{ass_time(video_len)},TagBar,,0,0,0,,{{{mv(y0)}\\p1}}m 0 0 l {w} 0 {w} {h} 0 {h}{{\\p0}}")
        lines.append(f"Dialogue: 4,{ass_time(tag_start)},{ass_time(video_len)},TagBar,,0,0,0,,{{{mv(y0)}\\1c{GOLD_ASS}\\p1}}m 0 0 l {w} 0 {w} {GOLD_LINE} 0 {GOLD_LINE}{{\\p0}}")
        def paint(line):   # the first word of each phrase in gold, everything else (pipes too) white
            out, first = [], True
            for w in line.split(" "):
                out.append(f"{{\\c{GOLD_ASS}}}{ass_escape(w)}{{\\c&H00FFFFFF&}}" if first and w != "|" else ass_escape(w))
                first = (w == "|")
            return " ".join(out)
        fade = f"\\alpha&HFF&\\t({slide},{fade_end},\\alpha&H00&)"
        if not three:
            tag_text = "\\N".join(paint(x) for x in tagline)
            lines.append(f"Dialogue: 5,{ass_time(tag_start)},{ass_time(video_len)},Tag,,0,0,0,,"
                         f"{{\\an5\\pos({g['W'] // 2},{(y0 + GOLD_LINE + y1) // 2}){fade}}}{tag_text}")
        else:
            t3, cx = g["t3"], g["W"] // 2
            if tag_top:      # line 1: white, letter-spaced
                lines.append(f"Dialogue: 5,{ass_time(tag_start)},{ass_time(video_len)},Tag,,0,0,0,,"
                             f"{{\\an5\\pos({cx},{t3['y'][0]})\\fs{t3['l1']}\\fsp3{fade}}}{ass_escape(tag_top)}")
            lines.append(f"Dialogue: 5,{ass_time(tag_start)},{ass_time(video_len)},Tag,,0,0,0,,"
                         f"{{\\an5\\pos({cx},{t3['y'][1]})\\fs{t3['l2']}{fade}}}{paint(' '.join(tagline))}")
            if tag_bottom:   # line 3: gold, letter-spaced; pops on after the others and holds still to the end
                pop = int((BAR_SLIDE + TAG_RISE + TAG3_POP) * 1000)
                lines.append(f"Dialogue: 6,{ass_time(tag_start)},{ass_time(video_len)},Tag,,0,0,0,,"
                             f"{{\\an5\\pos({cx},{t3['y'][2]})\\fs{t3['l3']}\\fsp4\\c{GOLD_ASS}\\fscx70\\fscy70\\alpha&HFF&"
                             f"\\t({fade_end},{pop},\\fscx100\\fscy100\\alpha&H00&)}}{ass_escape(tag_bottom)}")
    pathlib.Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")

END_HOLD_MAX, CUT_FADE = 1.0, 0.2   # Scout auto-fit: hold the last frame (s); soft fade when the voice is ended at a word

def check_ending(job):
    """end_hold: seconds to hold the last story frame (0-1); voice_cut_at: end the voice there (voice clock), or None."""
    hold = float(job.get("end_hold") or 0)
    if not 0 <= hold <= END_HOLD_MAX:
        raise ValueError("End hold must be 0-1 s")
    cut = job.get("voice_cut_at")
    if cut is not None:
        cut = float(cut)
        if cut < 0.5:
            raise ValueError("Voice cut must be after 0.5 s")
    return round(hold, 2), cut

ANKLE_SHARE = 0.35   # a single-leg balance: the lowest part of the stance kept in frame (shin, standing ankle, foot and the pad)

def hold_fit(path, spans, sw, sh, g, focus=None):
    """A hold (isometric, Nick Nov 24). The stance is found across the whole clip (stepping onto and off the pad).
    focus "ankle" (a single-leg balance; Nick: "the standing ankle is isometric... frame on the standing ankle and foot on the pad.
    Keep following movement when another limb is clearly moving"): the standing ankle and foot on the pad, joined with any limb
    clearly moving in the window. Other holds: the whole stance, joined with the window's movement. Never refused for being still."""
    whole_clip = [(0.0, max(0.5, duration(path)))]
    stance_rows, moving_rows = movement_rows(path, whole_clip), movement_rows(path, spans)
    if not stance_rows and not moving_rows:   # no movement anywhere in the clip: the whole picture (stance and pad included)
        return body_fit((BODY_HEAD_MARGIN, 1.0 - BODY_FEET_MARGIN), (SIDE_MARGIN, 1.0 - SIDE_MARGIN), sw, sh, g["W"], g["WIN"])
    if stance_rows and focus == "ankle":
        top, bottom = stance_rows
        stance_rows = (bottom - ANKLE_SHARE * (bottom - top), bottom)   # the standing ankle and foot on the pad
    found = [r for r in (stance_rows, moving_rows) if r]
    rows = (min(r[0] for r in found), max(r[1] for r in found))
    cs = [c for c in (movement_cols(path, whole_clip), movement_cols(path, spans) if moving_rows else None) if c]
    cols = (min(c[0] for c in cs), max(c[1] for c in cs)) if cs else None
    return body_fit(rows, cols, sw, sh, g["W"], g["WIN"])

def banded_fits(srcs, pieces, g):
    """Nick's banded rule (2026-11-04): each clip as large as the whole movement allows inside the clip window, the original design.
    Refuses (nothing made) when Scout can't tell where the person moves: there is no fallback picture. The free framing check
    uses this same function on the same seconds, so the check and the render can't disagree."""
    fits = {}
    # 2026-11-17 (Nick): an app screen recording (Scout marks the part fit_whole: its upload note says "APP") has no person to
    # follow, so the whole recording is shown inside the same banded window (blurred copy at the sides, navy bars, captions):
    # never cropped, never a different layout.
    whole = {s["signed_url"] for s, a, z in pieces if s.get("fit_whole") is True}
    # 2026-11-24 (Nick): "Any exercise labeled hold or any single-leg balance is isometric. There is no big visible movement, the
    # whole point is stabilizing the ankle. Don't treat a hold as a failed clip. Frame holds on the person's stance and the pad."
    # Scout marks those parts hold (a single-leg balance also hold_focus "ankle"). Correction (Nick, Nov 24): "in a single-leg balance,
    # the standing ankle is isometric... frame on the standing ankle and foot on the pad. Keep following movement when another limb is
    # clearly moving." The stance comes from the WHOLE clip (stepping onto and off the pad); see hold_fit. Never refused for being still.
    holds = {s["signed_url"]: ("ankle" if s.get("hold_focus") == "ankle" else None) for s, a, z in pieces if s.get("hold") is True}
    for url, path in srcs.items():
        spans = [(a, z) for s, a, z in pieces if s["signed_url"] == url]
        if url in whole:
            sw, sh = video_size(path)
            fits[url] = body_fit((BODY_HEAD_MARGIN, 1.0 - BODY_FEET_MARGIN), (SIDE_MARGIN, 1.0 - SIDE_MARGIN), sw, sh, g["W"], g["WIN"])
            continue
        if url in holds:
            sw, sh = video_size(path)
            fits[url] = hold_fit(path, spans, sw, sh, g, holds[url])
            continue
        rows = movement_rows(path, spans)
        if not rows:
            secs = ", ".join(f"{a:.0f}-{z:.0f} s" for a, z in spans)
            raise ValueError(f"Scout can't tell where you move in this clip ({secs}), so it can't be framed in the banded layout. Nothing was made.")
        sw, sh = video_size(path)
        fits[url] = body_fit(rows, movement_cols(path, spans), sw, sh, g["W"], g["WIN"])
    return fits

def render_story_v3(job, get=fetch):
    version, segs, cuts, g = check_story_v3(job)
    hold, cut = check_ending(job)
    tag_top, tag_bottom = tagline_extra(job.get("end_tagline_top")), tagline_extra(job.get("end_tagline_bottom"))
    tagline = tagline_lines(job.get("end_tagline"))
    if tagline and (tag_top or tag_bottom):   # three-line layout: the tagline on one line between them
        tagline = [tagline_single(job.get("end_tagline"))]
    audio = job.get("audio") or {}
    b = job["branding"]
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        first, last, silent, out = t / "opening.mp4", t / "closing.mp4", t / "silent.mp4", t / "story.mp4"
        get(b["opening_signed_url"], first); get(b["closing_signed_url"], last)
        srcs = {}
        for s in segs:
            if s["signed_url"] not in srcs:
                srcs[s["signed_url"]] = t / f"src{len(srcs)}"; get(s["signed_url"], srcs[s["signed_url"]])
        talk, mixed = job.get("talk") is True, job.get("mixed") is True
        if talk:
            segs[0]["fit_whole"] = True       # shown whole inside the banded window, like an app recording
        if mixed:                              # one framing per video: shown whole only when every part of that video is a talk to camera
            moving = {s["signed_url"] for s in segs if not s.get("fit_whole")}
            for s in segs:
                if s["signed_url"] in moving:
                    s["fit_whole"] = False
        pieces = story_pieces(segs, cuts)
        fits = banded_fits(srcs, pieces, g)   # refuses before anything is made if a clip can't be framed
        hook = None
        if job.get("hook_clip") is True and not talk and not mixed:      # the hook clip, framed with the same fit as the rest of its video
            given = job.get("hook_pick")      # optional: seconds picked earlier (no measuring here)
            if isinstance(given, dict) and given.get("signed_url") in srcs:
                hook = {"signed_url": given["signed_url"], "start": float(given["start"]), "end": float(given["start"]) + HOOK_CLIP_SECONDS}
            else:
                profiles = {u: (motion_profile(p, duration(p))[0], duration(p)) for u, p in srcs.items()}
                hook = pick_hook(srcs, pieces, profiles, job.get("hook_within"))
            if hook:
                pieces = [({"role": "hook", "signed_url": hook["signed_url"]}, hook["start"], hook["end"])] + pieces
                job["_hook_picked"] = hook
        story_len = sum(z - a for _, a, z in pieces) + hold     # the held last frame is part of the story
        setup_end = float(segs[0]["end"]) - float(segs[0]["start"])
        win_start = story_len - hold - (float(segs[-1]["end"]) - float(segs[-1]["start"]))   # the hold comes after the win footage
        opening_len, closing_len = duration(first), duration(last)
        video_len = opening_len + story_len + closing_len
        words = []
        if talk:                               # his own words, on the talk's clock (0 = the first kept second)
            offset = opening_len
            words = check_words(job.get("words") or [], story_len, TALK_MAX_WORDS)
        elif mixed:                            # his words and the AI's words, part by part, on the story clock
            offset = opening_len
            words = check_words(mixed_words(segs), story_len, MIXED_MAX_WORDS)
        elif audio.get("voice_signed_url"):
            offset = float(audio.get("voice_offset", 0))
            if not 0 <= offset <= opening_len + 0.25:
                raise ValueError("The voice must start during the opening or when the story starts")
            words = check_words(job.get("words") or [], video_len - offset, MAX_WORDS if video_len <= 50 else TALK_MAX_WORDS)   # 2026-12-04: a Long up to 3:00 (chat posts) carries more spoken words
            if cut is not None:                                  # the voice ends at a word: no captions after it
                words = [w for w in words if w[1] <= cut + 0.01]
        else:
            offset = opening_len
        title2 = talk_title(job.get("hook")) if (talk or mixed) else None
        for name, value in {"title": (title2[0] if title2 else clean(job.get("title"), 40) or "CFIT METHOD"), "series": clean(job.get("series"), 30) or "STAY GROUNDED",
                            "bar": "CFIT METHOD  |  CREATIVE FITNESS NYC"}.items():
            (t / f"{name}.txt").write_text(value)
        if title2 and len(title2) > 1:
            (t / "title2.txt").write_text(title2[1])
        captions_ass_v3(t / "captions.ass", g, words, offset, "" if (words or talk or mixed) else wrap(clean(job.get("hook"), 40)), "" if words else wrap(clean(job.get("payoff"), 48)),
                        setup_end, win_start, story_len, video_len, tagline, opening_len + story_len - TAG_SECONDS,
                        tag_top if tagline else None, tag_bottom if tagline else None, cap=None,
                        breaks=[opening_len + sum(float(x["end"]) - float(x["start"]) for x in segs[:k]) for k in range(1, len(segs))] if mixed else ())
        W, H, WIN, TOP, BAR, ZONE_Y = g["W"], g["H"], g["WIN"], g["TOP"], g["BAR"], g["ZONE_Y"]
        args = [FFMPEG, "-nostdin", "-hide_banner", "-v", "error", "-y", "-filter_complex_threads", "2", "-threads", "1", "-i", str(first)]   # one decoder thread per clip: many clips stay within memory
        for s, a, z in pieces:
            args += ["-threads", "1", "-ss", f"{a:.3f}", "-t", f"{z - a:.3f}", "-i", str(srcs[s["signed_url"]])]
        n = len(pieces)
        args += ["-threads", "1", "-i", str(last)]
        colour = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
        tag = f"{colour},setsar=1,fps={FPS},format=yuv420p"
        fit = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x0B0D26,{tag}"
        def win(idx, sw, sh, label, url=None):   # the clip as large as the whole movement allows, a soft blurred copy at the sides (the original design)
            vw, vh, cx, cy, dw, dh = fits[url]
            return (f"[{idx}:v]split[{label}a][{label}b];[{label}a]scale={W}:{WIN}:force_original_aspect_ratio=increase,crop={W}:{WIN},{BLUR_SIDES}[{label}bg];"
                    f"[{label}b]scale={vw}:{vh},crop={dw}:{dh}:{cx}:{cy}[{label}fg];[{label}bg][{label}fg]overlay=(W-w)/2:(H-h)/2,{tag}[{label}]")
        windows = ";".join(win(i + 1, *video_size(srcs[s["signed_url"]]), f"w{i}", s["signed_url"]) for i, (s, _, _) in enumerate(pieces))
        held = f"tpad=stop_mode=clone:stop_duration={hold:.2f}," if hold > 0 else ""
        story = (f"{windows};{''.join(f'[w{i}]' for i in range(n))}concat=n={n}:v=1:a=0,{held}pad={W}:{H}:0:{TOP}:color=0x0B0D26,{tag},"
                 f"drawbox=x=0:y=0:w=iw:h={TOP}:color=0x101239@1:t=fill,"
                 f"drawtext=fontfile='{FONT}':textfile='{t / 'series.txt'}':fontsize={g['series']}:fontcolor=0xF2BE50:x=(w-text_w)/2:y={int(TOP * 0.22)},"
                 + (f"drawtext=fontfile='{FONT}':textfile='{t / 'title.txt'}':fontsize={g['title']}:fontcolor=white:x=(w-text_w)/2:y={int(TOP * 0.52)},"
                    if not (title2 and len(title2) > 1) else
                    f"drawtext=fontfile='{FONT}':textfile='{t / 'title.txt'}':fontsize={g['title'] - 4}:fontcolor=white:x=(w-text_w)/2:y={int(TOP * 0.44)},"
                    f"drawtext=fontfile='{FONT}':textfile='{t / 'title2.txt'}':fontsize={g['title'] - 4}:fontcolor=white:x=(w-text_w)/2:y={int(TOP * 0.70)},")
                 + "".join(f"drawbox=x=0:y={TOP + 2 * i}:w=iw:h=2:color=black@{0.42 - 0.07 * i:.2f}:t=fill," for i in range(6)) +   # soft shadow under the header
                 f"drawbox=x=0:y={ZONE_Y - 1}:w=iw:h=1:color=0xF2BE50@0.35:t=fill,drawbox=x=0:y={ZONE_Y}:w=iw:h={GOLD_LINE}:color=0xF2BE50@1:t=fill,"
                 f"drawbox=x=0:y=ih-{BAR}:w=iw:h={BAR}:color=black@0.85:t=fill,"
                 f"drawtext=fontfile='{FONT}':textfile='{t / 'bar.txt'}':fontsize={g['bar']}:fontcolor=white:x=(w-text_w)/2:y=h-{int(BAR * 0.65)}[mid]")
        graph = f"[0:v]{fit}[a];{story};[{n + 1}:v]{fit}[c];[a][mid][c]concat=n=3:v=1:a=0,subtitles='{t / 'captions.ass'}'[v]"
        args += ["-filter_complex", graph, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                 "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv", "-movflags", "+faststart", str(silent)]
        made = subprocess.run(args, timeout=900 if (talk or mixed) else 240, capture_output=True)
        if made.returncode != 0:          # say why instead of a blank failure (a negative code means the system stopped it, usually out of memory)
            raise ValueError(f"The video maker stopped (code {made.returncode}, {n} pieces): {made.stderr[-160:].decode(errors='replace')}")
        vlen = duration(silent)
        # sound: Nick voice at its offset, music low under it (dipping while he speaks), levelled for social media
        voice, music = t / "voice", t / "music"
        mix = [FFMPEG, "-nostdin", "-hide_banner", "-v", "error", "-y", "-i", str(silent)]
        if mixed:                              # one voice track, part by part: his own sound where he speaks, the AI voice where he only moves
            pieces_wav = []
            for i, s0 in enumerate(segs):
                L, w = float(s0["end"]) - float(s0["start"]), t / f"part{i}.wav"
                lvl = "aformat=channel_layouts=stereo:sample_rates=48000,loudnorm=I=-16:TP=-2:LRA=11"
                if s0["kind"] == "voice":
                    cmd = [FFMPEG, "-nostdin", "-hide_banner", "-v", "error", "-y", "-ss", f"{float(s0['start']):.3f}", "-t", f"{L:.3f}", "-i", str(srcs[s0["signed_url"]]), "-vn",
                           "-af", f"highpass=f=70,{lvl},apad,atrim=0:{L:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(w)]
                elif s0.get("voice_signed_url"):
                    get(s0["voice_signed_url"], t / f"ai{i}", True); ms_at = int(float(s0.get("voice_at", 0.2)) * 1000)
                    cmd = [FFMPEG, "-nostdin", "-hide_banner", "-v", "error", "-y", "-i", str(t / f"ai{i}"),
                           "-af", f"{lvl},adelay={ms_at}|{ms_at},apad,atrim=0:{L:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(w)]
                else:                          # no AI line fits here: music only
                    cmd = [FFMPEG, "-nostdin", "-hide_banner", "-v", "error", "-y", "-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate=48000",
                           "-t", f"{L:.3f}", "-c:a", "pcm_s16le", str(w)]
                subprocess.run(cmd, check=True, timeout=300, capture_output=True); pieces_wav.append(w)
            (t / "parts.txt").write_text("".join(f"file '{x}'\n" for x in pieces_wav))
            subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(t / "parts.txt"), "-c:a", "pcm_s16le", str(t / "voice.wav")],
                           check=True, timeout=120, capture_output=True)
            mix += ["-i", str(t / "voice.wav")]
            if audio.get("music_signed_url"):
                get(audio["music_signed_url"], music, True); mix += ["-stream_loop", "-1", "-i", str(music)]
        elif talk:                               # his own sound: the kept seconds of the talk clip, from the story start
            s0 = segs[0]
            subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-v", "error", "-y", "-ss", f"{float(s0['start']):.3f}", "-t", f"{float(s0['end']) - float(s0['start']):.3f}",
                            "-i", str(srcs[s0["signed_url"]]), "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(t / "voice.wav")], check=True, timeout=300, capture_output=True)
            mix += ["-i", str(t / "voice.wav")]
            if audio.get("music_signed_url"):
                get(audio["music_signed_url"], music, True); mix += ["-stream_loop", "-1", "-i", str(music)]
        elif audio.get("voice_signed_url"):
            get(audio["voice_signed_url"], voice, True); mix += ["-i", str(voice)]
        if not talk and not mixed and audio.get("music_signed_url"):
            get(audio["music_signed_url"], music, True); mix += ["-stream_loop", "-1", "-i", str(music)]
        has_v, has_m = bool(audio.get("voice_signed_url")) or talk or mixed, bool(audio.get("music_signed_url"))
        ms = int(offset * 1000)
        vcut = f"atrim=0:{cut:.3f},afade=t=out:st={max(0.0, cut - CUT_FADE):.3f}:d={CUT_FADE},asetpts=PTS-STARTPTS," if cut is not None else ""
        fade = f"afade=t=in:d=0.8,afade=t=out:st={max(0.0, vlen - 1.5):.2f}:d=1.5"
        # talk: his phone sound is levelled first (like each music track), and the music sits about 7 dB under it (Nick: 6-8 dB)
        vt, mvol = ("highpass=f=70,loudnorm=I=-16:TP=-2:LRA=11,", TALK_MUSIC_VOL) if talk else ("", TALK_MUSIC_VOL) if mixed else ("", 0.32)   # mixed: each part already levelled
        if has_v and has_m:
            f = (f"[1:a]aformat=channel_layouts=stereo,{vt}{vcut}adelay={ms}|{ms},apad[vo];[vo]asplit=2[v1][vsc];"
                 f"[2:a]aformat=channel_layouts=stereo,atrim=0:{vlen:.2f},loudnorm=I=-16:TP=-2:LRA=7,volume={mvol},{fade}[m];[m][vsc]sidechaincompress=threshold=0.1:ratio=1.8:attack=20:release=300[md];"
                 f"[v1][md]amix=inputs=2:normalize=0:duration=first,atrim=0:{vlen:.2f},loudnorm=I=-14:TP=-1.5:LRA=11[a]")
        elif has_v:
            f = f"[1:a]aformat=channel_layouts=stereo,{vt}{vcut}adelay={ms}|{ms},apad,atrim=0:{vlen:.2f},loudnorm=I=-14:TP=-1.5:LRA=11[a]"
        elif has_m:
            f = f"[1:a]aformat=channel_layouts=stereo,atrim=0:{vlen:.2f},volume=0.5,{fade},loudnorm=I=-16:TP=-1.5:LRA=11[a]"
        else:
            f = f"anullsrc=channel_layout=stereo:sample_rate=48000,atrim=0:{vlen:.2f}[a]"
        mix += ["-filter_complex", f, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(out)]
        subprocess.run(mix, check=True, timeout=600 if (talk or mixed) else 120, capture_output=True)
        return out.read_bytes()

# ---- Talk mode: the sound of one phone video, small enough for speech-to-text (2026-11-28, Nick) ----
# Free (no AI here): mono, 16 kHz, 32 kb/s MP3, about 240 KB a minute. Scout's watch step sends it to speech-to-text for the
# words and their times. Nothing is kept on this server; nothing is posted.
TALK_AUDIO_MAX_SECONDS = 360.0   # the whole upload (a 3-minute talk plus getting ready before and after)

def talk_audio(job, get=fetch):
    import base64
    if job.get("mode") != "scout_talk_audio" or job.get("publishing_enabled") is not False:
        raise ValueError("Private Scout talk audio required")
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        src, out = t / "source", t / "talk.mp3"
        get(job.get("signed_url"), src)
        dur = duration(src)
        if dur > TALK_AUDIO_MAX_SECONDS + 0.5:
            raise ValueError(f"This video is {dur / 60:.1f} minutes long; a talk upload can be 6 minutes at most")
        made = subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                               "-c:a", "libmp3lame", "-b:a", "32k", str(out)], timeout=180, capture_output=True)
        if made.returncode != 0 or not out.exists() or out.stat().st_size < 1000:
            raise ValueError("This video has no sound Scout can read")
        b = out.read_bytes()
        return {"ok": True, "duration": round(dur, 2), "audio_base64": base64.b64encode(b).decode(), "audio_bytes": len(b), "format": "mp3"}

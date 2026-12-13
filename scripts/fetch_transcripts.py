#!/usr/bin/env python3
"""호스팅 자막 API로 영상 자막을 받아 data/raw/<ID>.txt 를 만든다.

이 작업 환경(데이터센터 IP)에서는 YouTube 플레이어가 LOGIN_REQUIRED로 막혀
timedtext·youtube-transcript-api·yt-dlp 가 모두 실패한다. 그래서 자막 추출은
키 없이 열려 있는 공개 엔드포인트 3곳을 돌아가며 쓰고(한 곳이 429/502로 막히면
다음 곳), 영상 메타(제목·공개일·길이)는 응답에 있으면 그걸 쓰고 없으면
시청 페이지 HTML에서 얻는다(HTML은 차단되지 않는다).

사용:
    python3 scripts/fetch_transcripts.py --list videos.tsv --delay 3
    python3 scripts/fetch_transcripts.py --videos C6ABCsV6bf0 ...

videos.tsv: `영상ID \t 길이 \t 공개시점 \t 조회수 \t 제목` (list_channel.py 출력)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
RAW = os.path.join(DATA, "raw")
CACHE = os.path.join(DATA, "cache")

NOISE_RE = re.compile(r"^[\[\(]?[^가-힣A-Za-z0-9]{0,3}(웃음|음악|박수|콧방귀|한숨|목을 가다듬음|"
                      r"숨을 헐떡임|웃음소리)[^가-힣]{0,3}[\]\)]?$")
TARGET = 28          # 이 글자수 이상이면 문장부호에서 줄을 끊는다
MAXLEN = 92          # 한 줄 최대 글자수
MERGEGAP = 2.6       # 이 초 이상 쉬면 줄을 끊는다
MINLEN = 8


def http_get(url, timeout=60, want_json=False):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9",
        **({"Accept": "application/json"} if want_json else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "replace")
    return json.loads(body) if want_json else body


# ------------------------------------------------------------------ providers
def via_vid2context(vid):
    d = http_get("https://vid2context.com/api/v1/transcript"
                 f"?url=https://www.youtube.com/watch?v={vid}&format=json", 75, True)
    tr = d.get("transcript") or {}
    segs = [{"start": s.get("startSec", 0),
             "duration": max(0.0, (s.get("endSec") or s.get("startSec", 0)) - s.get("startSec", 0)),
             "text": s.get("text", "")} for s in tr.get("segments") or []]
    md = d.get("metadata") or {}
    meta = {"title": md.get("title", ""), "date": md.get("publishedAt", ""),
            "dur": md.get("durationSec", 0)}
    return segs, meta


def via_overpowered(vid):
    d = http_get(f"https://yt.overpowered.bot/{vid}?format=json&lang=ko", 75, True)
    if not isinstance(d, list):
        return [], {}
    return [{"start": s.get("start", 0), "duration": s.get("dur") or 0,
             "text": s.get("text", "")} for s in d], {}


def via_converter(vid):
    d = http_get("https://youtubetextconverter.com/api/public/v1/transcript"
                 f"?url={vid}&format=json&lang=ko", 75, True)
    segs = [{"start": s.get("start", 0), "duration": s.get("duration") or 0,
             "text": s.get("text", "")} for s in d.get("segments") or []]
    return segs, {"title": d.get("title", "")}


PROVIDERS = [("vid2context", via_vid2context),
             ("overpowered", via_overpowered),
             ("converter", via_converter)]
COOLDOWN = {}   # name -> 시각


def fetch_video(vid, rounds=4):
    """여러 공개 엔드포인트를 돌아가며 재시도한다(모두 무료라 자주 429/502가 난다)."""
    for r in range(rounds):
        for name, fn in PROVIDERS:
            if COOLDOWN.get(name, 0) > time.time():
                continue
            try:
                segs, meta = fn(vid)
                if segs and len(segs) > 30:
                    return segs, meta, name
            except urllib.error.HTTPError as exc:
                code = exc.code
                if code in (429, 502, 503, 504):
                    COOLDOWN[name] = time.time() + (120 if code == 429 else 45)
                print(f"  · {name} {code}", file=sys.stderr)
            except (urllib.error.URLError, json.JSONDecodeError, TimeoutError, ValueError) as exc:
                COOLDOWN[name] = time.time() + 30
                print(f"  · {name} {type(exc).__name__}", file=sys.stderr)
            time.sleep(3)
        if r < rounds - 1:
            time.sleep(20 + 10 * r)
    return None, {}, None


# --------------------------------------------------------------------- meta
def video_meta_html(vid):
    try:
        html = http_get(f"https://www.youtube.com/watch?v={vid}&hl=ko&gl=KR")
    except urllib.error.URLError:
        return {}
    out = {"id": vid}
    m = re.search(r'"dateText":\{"simpleText":"([^"]*)"', html)
    if m:
        dm = re.search(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})", m.group(1))
        if dm:
            out["date"] = f"{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"
    m = re.search(r'"lengthSeconds":"(\d+)"', html)
    if m:
        out["dur"] = int(m.group(1))
    return out


def oembed_title(vid):
    try:
        d = http_get(f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}"
                     "&format=json", 20, True)
        return d.get("title", "")
    except Exception:  # noqa: BLE001
        return ""


# -------------------------------------------------------------------- merge
def merge_segments(segments):
    """자동 자막의 짧은 조각을 읽기 좋은 한 줄 단위로 합친다."""
    lines = []
    cur, cur_start, cur_end = "", None, None
    for seg in segments:
        start = float(seg.get("start", 0))
        dur = float(seg.get("duration") or 0)
        if start > 100000:  # ms로 오는 응답 방어
            start, dur = start / 1000.0, dur / 1000.0
        text = re.sub(r"\s+", " ", (seg.get("text") or "")).strip()
        if not text:
            continue
        if cur and (start - cur_end > MERGEGAP):
            lines.append((cur_start, cur))
            cur, cur_start = "", None
        if not cur:
            cur_start, cur = int(round(start)), text
        elif len(cur) + len(text) + 1 <= MAXLEN:
            cur = (cur + " " + text).strip()
        else:
            lines.append((cur_start, cur))
            cur_start, cur = int(round(start)), text
        cur_end = start + dur
        if len(cur) >= TARGET and re.search(r"[.!?…]$", cur):
            lines.append((cur_start, cur))
            cur, cur_start = "", None
    if cur:
        lines.append((cur_start, cur))

    out = []
    for sec, text in lines:
        text = re.sub(r"\s*>>\s*", " ", text)
        text = re.sub(r"\[(웃음|음악|박수|웃음소리|한숨|숨소리)\]", " ", text)
        text = re.sub(r"\s+([,.?!])", r"\1", text)
        text = re.sub(r"\s{2,}", " ", text).strip()
        if len(text) < MINLEN or len(text) > 220:
            continue
        if NOISE_RE.match(text):
            continue
        if out and out[-1][1] == text:
            continue
        out.append((sec, text))
    return out


# --------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list")
    ap.add_argument("--videos", nargs="*")
    ap.add_argument("--delay", type=float, default=2.5)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--grind", type=float, default=0,
                    help="이 시간(초) 동안 남은 영상에 계속 재시도한다")
    args = ap.parse_args()

    os.makedirs(RAW, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    meta_path = os.path.join(RAW, "meta.json")
    meta = {"channel": {}, "videos": []}
    if os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding="utf-8"))
    known = {v["id"]: v for v in meta.get("videos", [])}

    rows = []
    if args.list:
        with open(args.list, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if parts and parts[0]:
                    rows.append({"id": parts[0],
                                 "dur_s": parts[1] if len(parts) > 1 else "",
                                 "pub": parts[2] if len(parts) > 2 else "",
                                 "views": parts[3] if len(parts) > 3 else "",
                                 "title": parts[4] if len(parts) > 4 else ""})
    for vid in args.videos or []:
        rows.append({"id": vid})
    if args.limit:
        rows = rows[: args.limit]

    done, skipped, failed = 0, 0, []
    deadline = time.time() + args.grind if args.grind else 0
    while True:
        progressed = False
        for row in rows:
            vid = row["id"]
            txt_path = os.path.join(RAW, vid + ".txt")
            if os.path.exists(txt_path) and not args.force:
                skipped += 1
                continue
            if deadline and time.time() > deadline:
                break
            print(f"[{vid}] {row.get('title','')}")
            segs, pmeta, provider = fetch_video(vid, rounds=1 if deadline else 4)
            if not segs:
                print("  · 자막 없음/실패 — 건너뜀", file=sys.stderr)
                failed.append(vid)
                continue
            m = {"id": vid,
                 "title": pmeta.get("title") or row.get("title") or "",
                 "date": pmeta.get("date") or "",
                 "dur": pmeta.get("dur") or _dur_to_sec(row.get("dur_s"))}
            if not m["date"] or not m["dur"]:
                html_meta = video_meta_html(vid)
                m["date"] = m["date"] or html_meta.get("date", "")
                m["dur"] = m["dur"] or html_meta.get("dur", 0)
                time.sleep(1.0)
            if not m["title"]:
                m["title"] = oembed_title(vid)
                time.sleep(0.5)
            lines = merge_segments(segs)
            if len(lines) < 30:
                print(f"  · 문장 {len(lines)}개뿐 — 건너뜀", file=sys.stderr)
                failed.append(vid)
                continue
            with open(os.path.join(CACHE, vid + ".json"), "w", encoding="utf-8") as f:
                json.dump(segs, f, ensure_ascii=False)
            with open(txt_path, "w", encoding="utf-8") as f:
                for sec, text in lines:
                    f.write(f"{sec}\t{text}\n")
            info = known.get(vid, {"id": vid})
            info.update({k: v for k, v in m.items() if v not in ("", 0, None)})
            info["id"] = vid
            known[vid] = info
            meta["videos"] = list(known.values())
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=1)
            done += 1
            progressed = True
            med = statistics.median(len(t) for _, t in lines)
            print(f"  · [{provider}] {len(segs)}조각 → {len(lines)}줄 (중앙 {med:.0f}자) · "
                  f"{info.get('date','')} · {info.get('dur',0)}s · {info.get('title','')[:28]}")
            time.sleep(args.delay)
            if not deadline:
                break
        if not deadline:
            break
        if not progressed:
            # 한 바퀴 다 실패 — 잠깐 쉬고 다시
            if time.time() > deadline:
                break
            time.sleep(25)
            failed = []
    print(f"완료: {done}편 추가 / {skipped}편 이미 있음 / 실패 {len(set(failed))}")

def _dur_to_sec(s):
    if not s:
        return 0
    try:
        parts = [int(p) for p in s.split(":")]
    except ValueError:
        return 0
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] if parts else 0


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Jjukku Quote 색인 스크립트.

유튜브 채널 핸들(또는 영상 ID 목록)을 받아 자막과 초 단위 타임스탬프를 뽑아
`data/` 아래 JSON으로 저장한다. 사이트(index.html)는 이 JSON만 읽는다.

쓰는 법
-------
    # 채널 최근 영상 10편 자동 색인
    python3 scripts/index_channel.py --handle @ChimChakMan_Official --limit 10

    # 영상 ID를 직접 지정
    python3 scripts/index_channel.py --videos KU6-OpnP0fY vQ4siKL73OU

    # 이미 받아 둔 자막 텍스트(data/raw/*.txt)로 색인만 다시 만들기
    python3 scripts/index_channel.py --from-raw data/raw

    # 사이트 데이터만 다시 만들기(자막을 새로 받지 않음)
    python3 scripts/index_channel.py --from-raw data/raw --rebuild-only

자막을 받는 경로
----------------
1) youtube-transcript-api (설치되어 있으면 우선 사용)
2) 시청 페이지 HTML의 captionTracks + timedtext(json3) 직접 요청
3) `--proxy http://host:port` 로 프록시 경유

YouTube는 데이터센터/클라우드 IP의 플레이어 접근을 "로그인하여 봇이 아님을
확인하세요"로 막는다. 그런 환경에서는 브라우저로 `스크립트 표시` → 인쇄(PDF)로
저장한 뒤 `scripts/import_transcript_pdf.py`로 `data/raw/<영상ID>.txt`를 만들고
`--from-raw`로 색인하면 된다(README 참고).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
CHANNELS_DIR = os.path.join(DATA, "channels")

# 자막에서 걸러 낼 잡음
NOISE_RE = re.compile(r"^[\[\(]?[^가-힣A-Za-z0-9]{0,3}(웃음|음악|박수|콧방귀|한숨|목을 가다듬음|"
                      r"숨을 헐떡임|웃음소리)[^가-힣]{0,3}[\]\)]?$")
MIN_CHARS = 8
MAX_CHARS = 220


# ----------------------------------------------------------------- 유틸
def http_get(url, proxy=None, timeout=25):
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.6",
    })
    with opener.open(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def fmt_time(sec):
    h, m, s = int(sec) // 3600, (int(sec) % 3600) // 60, int(sec) % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def slugify(text):
    text = re.sub(r"[^0-9a-zA-Z가-힣]+", "-", text).strip("-").lower()
    return text or "channel"


# ------------------------------------------------------- 채널 영상 목록
def channel_id_from_handle(handle, proxy=None):
    handle = handle.lstrip("@")
    html = http_get(f"https://www.youtube.com/@{handle}", proxy=proxy)
    m = re.search(r'"externalId":"(UC[\w-]{22})"', html)
    return m.group(1) if m else None


def recent_video_ids(handle, limit, proxy=None):
    """채널 RSS(최근 15편)에서 영상 ID를 최신순으로 얻는다."""
    cid = channel_id_from_handle(handle, proxy=proxy)
    if not cid:
        raise RuntimeError(f"채널 ID를 찾지 못했습니다: @{handle}")
    xml = http_get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", proxy=proxy)
    ids = re.findall(r"<yt:videoId>([\w-]{11})</yt:videoId>", xml)
    return ids[:limit]


# --------------------------------------------------------------- 메타데이터
def video_meta(vid, proxy=None):
    """시청 페이지 HTML에서 제목과 공개일을 얻는다(플레이어는 막혀도 HTML은 온다)."""
    try:
        html = http_get(f"https://www.youtube.com/watch?v={vid}&hl=ko&gl=KR", proxy=proxy)
    except urllib.error.URLError:
        return {"id": vid, "title": "", "date": ""}
    title = ""
    m = re.search(r'"videoDetails":\{"videoId":"%s".*?"title":"(.*?)"' % re.escape(vid), html)
    if m:
        title = json.loads('"%s"' % m.group(1))
    if not title:
        m = re.search(r'<meta property="og:title" content="([^"]*)"', html)
        title = m.group(1) if m else ""
    date = ""
    m = re.search(r'"dateText":\{"simpleText":"([^"]*)"', html)
    if m:
        raw = m.group(1)
        dm = re.search(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})", raw)
        date = f"{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}" if dm else raw
    return {"id": vid, "title": title, "date": date}


# ------------------------------------------------------------ 자막 받기
def captions_via_api(vid):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi  # type: ignore
    except ImportError:
        return None
    try:
        api = YouTubeTranscriptApi()
        tracks = api.list(vid)
        track = None
        for t in tracks:
            if t.language_code.startswith("ko"):
                track = t
                break
        if track is None:
            return None
        fetched = track.fetch()
        rows = [(int(round(s.start)), s.text) for s in fetched]
        return rows
    except Exception as exc:  # noqa: BLE001
        print(f"  · youtube-transcript-api 실패: {type(exc).__name__}", file=sys.stderr)
        return None


def captions_via_html(vid, proxy=None):
    """시청 페이지의 captionTracks 서명 URL로 timedtext(json3)을 받는다."""
    html = http_get(f"https://www.youtube.com/watch?v={vid}&hl=ko&gl=KR", proxy=proxy)
    m = re.search(r'"captionTracks":(\[.*?\])', html)
    if not m:
        return None
    try:
        tracks = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    track = None
    for t in tracks:
        if t.get("languageCode", "").startswith("ko"):
            track = t
            break
    if track is None:
        return None
    body = http_get(track["baseUrl"] + "&fmt=json3", proxy=proxy)
    if not body.strip():
        return None
    payload = json.loads(body)
    rows = []
    for ev in payload.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        text = "".join(s.get("utf8", "") for s in segs).replace("\n", " ").strip()
        if not text:
            continue
        rows.append((int(round((ev.get("tStartMs", 0)) / 1000)), text))
    return rows


def fetch_captions(vid, proxy=None):
    for fn in (captions_via_api, lambda v: captions_via_html(v, proxy=proxy)):
        rows = fn(vid)
        if rows:
            return rows
    return None


# ------------------------------------------------------------- 정제/색인
def clean_rows(rows):
    out = []
    for start, text in rows:
        text = re.sub(r"\s+", " ", text).strip()
        text = re.sub(r"\s+([,.?!])", r"\1", text)
        if len(text) < MIN_CHARS or len(text) > MAX_CHARS:
            continue
        if NOISE_RE.match(text):
            continue
        if out and out[-1][1] == text:
            continue
        out.append((int(start), text))
    return out


def read_raw(raw_dir, vid):
    path = os.path.join(raw_dir, vid + ".txt")
    if not os.path.exists(path):
        return None
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip():
                continue
            sec, _, text = line.partition("\t")
            try:
                rows.append((int(sec), text))
            except ValueError:
                continue
    return rows


def build_channel(channel, videos, quotes_by_video):
    videos_out = []
    kept = []
    for meta in videos:
        vid = meta["id"]
        rows = quotes_by_video.get(vid) or []
        if not rows:
            continue
        videos_out.append({
            "id": vid,
            "title": meta.get("title", ""),
            "dur": meta.get("dur", 0),
            "date": meta.get("date", ""),
            "quotes": len(rows),
        })
        kept.append((vid, rows))
    videos_out.sort(key=lambda v: v.get("date") or "", reverse=True)
    order = [v["id"] for v in videos_out]
    idx = {vid: i for i, vid in enumerate(order)}
    quotes_out = []
    for vid, rows in kept:
        i = idx[vid]
        for sec, text in rows:
            # [영상 인덱스, 초, 대사] — 36k문장 규모에서 파일·파싱 비용을 줄이는 압축 형식
            quotes_out.append([i, sec, text])
    quotes_out.sort(key=lambda q: (q[0], q[1]))
    return {
        "channel": channel,
        "format": 2,
        "videos": videos_out,
        "quotes": quotes_out,
        "stats": {
            "videos": len(videos_out),
            "quotes": len(quotes_out),
            "seconds": sum(v.get("dur", 0) for v in videos_out),
        },
    }


def write_outputs(payloads):
    os.makedirs(CHANNELS_DIR, exist_ok=True)
    index = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "channels": []}
    for p in payloads:
        ch = p["channel"]
        fname = ch["id"] + ".json"
        with open(os.path.join(CHANNELS_DIR, fname), "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, separators=(",", ":"))
        index["channels"].append({
            "id": ch["id"],
            "name": ch["name"],
            "handle": ch.get("handle", ""),
            "url": ch.get("url", ""),
            "file": f"data/channels/{fname}",
            "videos": p["stats"]["videos"],
            "quotes": p["stats"]["quotes"],
        })
    with open(os.path.join(DATA, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    return index


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="유튜브 채널 자막을 초 단위 타임스탬프와 함께 색인합니다.")
    ap.add_argument("--handle", help="채널 핸들 (@ChimChakMan_Official)")
    ap.add_argument("--videos", nargs="*", help="영상 ID 목록")
    ap.add_argument("--limit", type=int, default=10, help="채널에서 가져올 최근 영상 수 (기본 10)")
    ap.add_argument("--from-raw", metavar="DIR", help="data/raw/<영상ID>.txt 를 읽어 색인만 만든다")
    ap.add_argument("--rebuild-only", action="store_true", help="자막을 새로 받지 않고 저장된 것만 사용")
    ap.add_argument("--meta", default=os.path.join(DATA, "raw", "meta.json"),
                    help="채널/영상 메타데이터 JSON (기본 data/raw/meta.json)")
    ap.add_argument("--proxy", help="HTTP 프록시 (예: http://127.0.0.1:8080)")
    ap.add_argument("--delay", type=float, default=1.2, help="요청 사이 대기(초)")
    args = ap.parse_args()

    meta_path = args.meta
    meta = {"channel": {}, "videos": []}
    if os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)

    channel = dict(meta.get("channel") or {})
    if args.handle:
        channel.setdefault("handle", args.handle.lstrip("@"))
        channel.setdefault("name", args.handle.lstrip("@"))
        channel.setdefault("id", slugify(channel["handle"]))
        channel.setdefault("url", "https://www.youtube.com/@" + channel["handle"])
    if not channel:
        sys.exit("채널 정보가 없습니다. --handle 을 주거나 data/raw/meta.json 을 준비하세요.")

    known = {v["id"]: v for v in meta.get("videos", [])}

    if args.videos:
        ids = args.videos
    elif args.from_raw:
        ids = sorted(f[:-4] for f in os.listdir(args.from_raw) if f.endswith(".txt"))
    else:
        if not args.handle:
            sys.exit("--handle 또는 --videos 중 하나가 필요합니다.")
        ids = recent_video_ids(channel["handle"], args.limit, proxy=args.proxy)

    videos = []
    quotes_by_video = {}
    for vid in ids:
        info = dict(known.get(vid) or {"id": vid})
        info.setdefault("id", vid)
        rows = None
        if args.from_raw or args.rebuild_only:
            rows = read_raw(args.from_raw or os.path.join(DATA, "raw"), vid)
        if rows is None and not args.rebuild_only:
            print(f"[{vid}] 자막 받는 중…")
            rows = fetch_captions(vid, proxy=args.proxy)
            time.sleep(args.delay)
        if rows is None:
            print(f"[{vid}] 자막 없음/차단 — 건너뜀")
            continue
        if not info.get("title") or not info.get("date"):
            fetched = video_meta(vid, proxy=args.proxy)
            info["title"] = info.get("title") or fetched["title"]
            info["date"] = info.get("date") or fetched["date"]
            time.sleep(args.delay)
        rows = clean_rows(rows)
        if not rows:
            print(f"[{vid}] 쓸 만한 문장 없음 — 건너뜀")
            continue
        quotes_by_video[vid] = rows
        videos.append(info)
        print(f"[{vid}] {len(rows)}문장 · {info.get('title','')}")

    if not videos:
        sys.exit("색인할 자막이 없습니다.")

    payload = build_channel(channel, videos, quotes_by_video)
    index = write_outputs([payload])
    st = payload["stats"]
    print(f"완료: 영상 {st['videos']}편 / 대사 {st['quotes']}문장 "
          f"→ data/channels/{channel['id']}.json, data/index.json")
    print("채널:", ", ".join(c["name"] + f"({c['quotes']})" for c in index["channels"]))


if __name__ == "__main__":
    main()

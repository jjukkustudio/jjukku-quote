#!/usr/bin/env python3
"""브라우저에서 '스크립트 표시' → 인쇄(PDF)로 저장한 유튜브 스크립트 PDF를
`초<TAB>문장` 형식의 텍스트로 바꾸는 보조 도구.

YouTube가 데이터센터/클라우드 IP의 플레이어 접근을 막는 경우
(index_channel.py가 직접 자막을 못 받는 경우) 이 경로를 쓴다.

사용법:
    python3 scripts/import_transcript_pdf.py <pdf> [<pdf> ...] -o data/raw

파일 이름에서 영상 ID를 뽑는다: yt-<VIDEOID>-....pdf  또는  <VIDEOID>.pdf
"""
import argparse
import os
import re
import sys

from pypdf import PdfReader

SKIP_LINES = {
    "동영상정보", "타임라인", "챕터", "스크립트", "스크립트검색",
    "타임라인챕터스크립트", "스크립트검색스크립트검색",
    "KR", "검색", "만들기", "탐색건너뛰기", "1개", "2개",
}
TS_RE = re.compile(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*(.*)$")
CHAP_RE = re.compile(r"^챕터\s*\d+\s*:")
# 스크립트가 끝나고 영상 정보/설명/추천 영역이 이어지는 지점
END_MARKERS = ("조회수", "▶", "자세히 알아보기", "댓글 추가")


def clean(text):
    t = re.sub(r"\s+", " ", text)
    t = re.sub(r"\s+([,.?!·…])", r"\1", t)
    t = re.sub(r"\[\s+", "[", t)
    t = re.sub(r"\s+\]", "]", t)
    return t.strip()


def ts_to_sec(ts):
    parts = [int(p) for p in ts.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0]


def parse_pdf(path):
    reader = PdfReader(path)
    raw = "\n".join((page.extract_text() or "") for page in reader.pages)

    segments = []
    current = None
    prev = None
    furniture = False  # 인쇄 페이지를 넘길 때 끼어드는 페이지 머리글 구간
    for line in raw.split("\n"):
        s = line.strip()
        if not s or re.sub(r"\s+", "", s) in SKIP_LINES:
            continue
        if CHAP_RE.match(s):
            current = None
            continue
        if current is not None and (s.startswith(END_MARKERS) or "playwin1" in s):
            break
        if current is not None and len(s) > 600:
            break
        norm = re.sub(r"\s+", "", s)
        if norm in {"KR", "탐색건너뛰기", "만들기"} or norm.startswith("구독자"):
            furniture = True
            continue
        m = TS_RE.match(s)
        if not m:
            if furniture:
                continue
            if current is not None:
                current[1] += " " + s
            continue
        furniture = False
        sec = ts_to_sec(m.group(1))
        if prev is not None and sec < prev - 1:
            # 스크립트가 끝나고 댓글 영역으로 넘어간 지점
            break
        if current:
            segments.append(current)
        current = [sec, m.group(2)]
        prev = sec
    if current:
        segments.append(current)

    out = []
    seen_prev = None
    for sec, text in segments:
        text = clean(text)
        if not text:
            continue
        if seen_prev == text:  # 자동 자막의 연속 중복
            continue
        seen_prev = text
        out.append((sec, text))
    return out


def video_id_from(path):
    name = os.path.basename(path)
    m = re.search(r"yt-([A-Za-z0-9_-]{11})-", name) or re.search(r"([A-Za-z0-9_-]{11})", name)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("-o", "--out-dir", default="data/raw")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    for path in args.pdfs:
        vid = video_id_from(path)
        if not vid:
            print(f"skip (영상 ID 없음): {path}", file=sys.stderr)
            continue
        segs = parse_pdf(path)
        dest = os.path.join(args.out_dir, vid + ".txt")
        with open(dest, "w", encoding="utf-8") as f:
            for sec, text in segs:
                f.write(f"{sec}\t{text}\n")
        last = segs[-1][0] if segs else 0
        print(f"{vid}: {len(segs)}문장, 마지막 {last // 60}:{last % 60:02d} -> {dest}")


if __name__ == "__main__":
    main()

"""আইডিয়া -> স্ক্রিপ্ট -> ভয়েস -> ফুটেজ -> সাবটাইটেল -> মিউজিক -> MP4 + থাম্বনেইল"""
import asyncio, glob, json, os, random, subprocess, time
import edge_tts
import requests

IDEA = os.getenv("IDEA", "").strip()
MINUTES = int(os.getenv("MINUTES", "2"))
SHORT = os.getenv("FORMAT", "landscape") == "shorts"
VOICE = os.getenv("VOICE", "bn-BD-PradeepNeural")
MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
W, H = (1080, 1920) if SHORT else (1920, 1080)
OUT = "output"


def run(*args):
    subprocess.run(args, check=True, cwd=OUT)


def ff(*args):
    run("ffmpeg", "-y", "-loglevel", "error", *args)


def write_story():
    topic = IDEA or "নিজে থেকে একটি নতুন, আবেগময়, শিক্ষণীয় গল্প বেছে নাও"
    prompt = f"""তুমি বাংলা ইউটিউব গল্পের লেখক। বিষয়: {topic}
সম্পূর্ণ মৌলিক গল্প লেখো, {MINUTES * 6}টি দৃশ্যে। প্রতি দৃশ্যে ২০-২৫ শব্দের বর্ণনা।
শুরুতে কৌতূহল তৈরি করো, শেষে পরিষ্কার সমাপ্তি দাও।
শুধু JSON দাও:
{{"title": "...", "description": "...", "tags": ["..."],
 "scenes": [{{"text": "বাংলা বর্ণনা", "search": "2-4 English words for stock video"}}]}}"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    for attempt in range(4):
        r = requests.post(
            url,
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json={"contents": [{"parts": [{"text": prompt}]}],
                  "generationConfig": {"responseMimeType": "application/json"}},
            timeout=180,
        )
        if r.status_code in (429, 500, 503) and attempt < 3:
            time.sleep(30 * (attempt + 1))
            continue
        if not r.ok:
            raise SystemExit(f"Gemini error {r.status_code}: {r.text[:500]}")
        parts = r.json()["candidates"][0]["content"]["parts"]
        return json.loads("".join(p.get("text", "") for p in parts))


def get_clip(query, path, used):
    """Pexels থেকে ভিডিও নামায়; না পেলে সাধারণ ব্যাকগ্রাউন্ড বানায়।"""
    for q in (query, "nature landscape"):
        r = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": os.environ["PEXELS_API_KEY"]},
            params={"query": q, "per_page": 15,
                    "orientation": "portrait" if SHORT else "landscape"},
            timeout=60,
        )
        r.raise_for_status()
        videos = [v for v in r.json().get("videos", []) if v["id"] not in used]
        if not videos:
            continue
        video = random.choice(videos[:5])
        used.add(video["id"])
        files = [f for f in video["video_files"] if f.get("width")]
        best = min(files, key=lambda f: abs(f["width"] - W))
        data = requests.get(best["link"], timeout=300)
        data.raise_for_status()
        with open(os.path.join(OUT, path), "wb") as fh:
            fh.write(data.content)
        return
    ff("-f", "lavfi", "-i", f"color=c=0x1b2a41:s={W}x{H}:d=10", path)


def duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], cwd=OUT)
    return float(out)


def stamp(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def write_ass(path, cues, size, align, margin):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: D,Noto Sans Bengali,{size},&H00FFFFFF,&H00000000,&H80000000,1,1,4,1,{align},80,80,{margin},1

[Events]
Format: Layer, Start, End, Style, Text
"""
    with open(os.path.join(OUT, path), "w", encoding="utf-8") as fh:
        fh.write(head)
        for start, end, text in cues:
            clean = text.replace("{", "").replace("}", "").replace("\n", " ")
            fh.write(f"Dialogue: 0,{stamp(start)},{stamp(end)},D,{clean}\n")


def cues_for(text, total):
    words = text.split()
    chunks = [" ".join(words[i:i + 6]) for i in range(0, len(words), 6)]
    length = sum(len(c) for c in chunks)
    t, cues = 0.0, []
    for c in chunks:
        d = total * len(c) / length
        cues.append((t, t + d, c))
        t += d
    return cues


def main():
    os.makedirs(OUT, exist_ok=True)
    story = write_story()
    with open(f"{OUT}/youtube_info.txt", "w", encoding="utf-8") as fh:
        fh.write(f"{story['title']}\n\n{story['description']}\n\n")
        fh.write(", ".join(story["tags"]) + "\n\n--- স্ক্রিপ্ট ---\n")
        fh.write("\n\n".join(s["text"] for s in story["scenes"]))
        fh.write("\n\nStock footage: Pexels (https://www.pexels.com)\n")

    scale = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,setsar=1"
    used, parts = set(), []
    for i, scene in enumerate(story["scenes"]):
        print(f"দৃশ্য {i + 1}/{len(story['scenes'])}", flush=True)
        voice, clip, subs, part = f"v{i}.mp3", f"c{i}.mp4", f"s{i}.ass", f"p{i}.mp4"
        asyncio.run(edge_tts.Communicate(scene["text"], VOICE, rate="-5%").save(f"{OUT}/{voice}"))
        secs = duration(voice) + 0.4
        get_clip(scene["search"], clip, used)
        write_ass(subs, cues_for(scene["text"], secs), 58 if SHORT else 52,
                  2, 420 if SHORT else 70)
        ff("-stream_loop", "-1", "-i", clip, "-i", voice,
           "-map", "0:v", "-map", "1:a", "-vf", f"{scale},subtitles={subs}",
           "-af", "apad", "-t", f"{secs:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-ar", "44100", "-ac", "2", part)
        parts.append(part)

    with open(f"{OUT}/list.txt", "w") as fh:
        fh.writelines(f"file '{p}'\n" for p in parts)
    ff("-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "joined.mp4")

    # music/ ফোল্ডারে গান থাকলে সেটা, না থাকলে হালকা অ্যাম্বিয়েন্ট সুর
    songs = glob.glob("music/*.mp3")
    if songs:
        music = ["-stream_loop", "-1", "-i", os.path.abspath(random.choice(songs))]
        level = "0.12"
    else:
        music = ["-f", "lavfi", "-i",
                 "aevalsrc=(sin(2*PI*220*t)+sin(2*PI*261.63*t)+sin(2*PI*329.63*t))"
                 "*(0.6+0.4*sin(2*PI*0.1*t))/3:s=44100"]
        level = "0.05"
    ff("-i", "joined.mp4", *music, "-filter_complex",
       f"[1:a]volume={level}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
       "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
       "-shortest", "-movflags", "+faststart", "final_video.mp4")

    write_ass("thumb.ass", [(0, 5, story["title"])], 130 if not SHORT else 100, 5, 40)
    ff("-i", "c0.mp4", "-vf", f"{scale},eq=brightness=-0.15,subtitles=thumb.ass",
       "-frames:v", "1", "-q:v", "2", "thumbnail.jpg")


if __name__ == "__main__":
    main()

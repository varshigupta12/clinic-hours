"""English dictation proposes partial fields only. The user owns the final entry."""

import os
import re
import wave
from datetime import date, timedelta
from functools import lru_cache
from io import BytesIO

import numpy as np
from dateutil.parser import parse
from word2number import w2n


@lru_cache(maxsize=1)
def model():
    from faster_whisper import WhisperModel

    from .db import root

    local = root() / "models" / "base.en"
    default = str(local) if (local / "model.bin").exists() else "base.en"
    return WhisperModel(
        os.getenv("WHISPER_MODEL", default), device="cpu", compute_type="int8", cpu_threads=2
    )


def transcribe(data: bytes):
    if len(data) > 2_000_000:
        raise ValueError("Please record less than one minute at a time.")
    with wave.open(BytesIO(data)) as audio:
        if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2):
            raise ValueError("Please use the microphone recorder.")
        samples = (
            np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2").astype(np.float32) / 32768
        )
    segments, _ = model().transcribe(
        samples, language="en", beam_size=3, condition_on_previous_text=False
    )
    text = " ".join(s.text.strip() for s in segments).strip()
    if not text:
        raise ValueError("No speech detected. Try again or type the details.")
    return text


NUM = r"\d+(?:\.\d+)?"
NUMWORDS = "|".join(k for k in w2n.american_number_system if k != "point")
WORD = rf"(?:{NUMWORDS})"
WORDS = rf"\b{WORD}(?:[ -](?:(?:and|point) )?{WORD})*\b"


def numeric(text):
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())
    text = re.sub(r"(\w+) and a half hours?", r"\1 hours 30 minutes", text)
    text = re.sub(r"(\d+)[½] hours?", r"\1 hours 30 minutes", text)
    text = re.sub(r"\bhalf an hour\b", "30 minutes", text)
    text = re.sub(r"\bfor an hour\b", "for 1 hour", text)
    text = re.sub(WORDS, lambda m: str(w2n.word_to_num(m[0])), text)
    text = re.sub(
        r"(\d+)\s+dollars? (?:and )?(\d{1,2}) cents?", lambda m: f"{m[1]}.{int(m[2]):02d} dollars", text
    )
    return text


def work_day(s, now):
    if "yesterday" in s:
        return now - timedelta(days=1)
    match = re.search(
        r"\b(?:\d{4}-\d{2}-\d{2}|(?:january|february|march|april|may|june|july|august|september|october|november|december) \d{1,2}(?:st|nd|rd|th)?(?:,? 20\d\d)?)\b",
        s,
    )
    if match:
        return parse(match[0], default=parse(str(now))).date()
    for i, name in enumerate(
        ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    ):
        if name in s:
            return now - timedelta(days=(now.weekday() - i) % 7 or 7)
    return now


def time_worked(s):
    clock = r"(\d{1,2})(?::(\d\d))?\s*([ap])\.?m\.?"
    span = re.search(clock + r"\s*(?:to|until|-)\s*" + clock, s)
    if span:

        def stamp(h, m, p):
            return ((int(h) % 12) + (12 if p == "p" else 0)) * 60 + int(m or 0)

        a, b, c, d, e, f = span.groups()
        minutes = (stamp(d, e, f) - stamp(a, b, c)) % 1440
        pause = re.search(r"(\d+)[ -]minutes? (?:unpaid )?(?:lunch|break)", s)
        return minutes - (int(pause[1]) if pause else 0)
    hrs = re.search(rf"({NUM})[ -]*(?:hours?|hrs?)\b", s)
    mins = re.search(r"(\d+)[ -]*min(?:ute)?s?\b", s)
    return round(float(hrs[1] if hrs else 0) * 60) + int(mins[1] if mins else 0)


def identify(raw, names):
    text = raw.casefold()
    exact = [n for n in names if re.search(r"\b" + re.escape(n.casefold()) + r"\b", text)]
    if exact:
        return max(exact, key=len)
    match = re.search(
        r"\b(?:at|from|for)\s+([a-z][a-z '&.-]*?)(?=\s+(?:at|today|yesterday|this|on|for|from|last|in|and|every|paid|\d)|[.,!?]|$)",
        text,
    )
    if not match:
        return ""
    value = match[1].strip()
    if value in ("the", "an", "a", "my", "this", "the year", "work"):
        return ""
    options = [n for n in names if n.casefold().startswith(value + " ")]
    return options[0] if len(options) == 1 else value.title()


def extract(text: str, kind: str, names: list[str], now: date):
    normalized = numeric(text)
    split = (
        re.split(rf"(?:,| and | then )\s*(?=(?:i worked )?{NUM} hours?\s+(?:at|for))", normalized)
        if kind == "shift"
        else [normalized]
    )
    results = []
    base = (
        work_day(normalized, now)
        if not any(day in normalized for day in ["today", "yesterday"]) or len(split) == 1
        else now
    )
    for part in split:
        fields = {}
        if kind == "annual":
            year = re.search(r"\b20\d\d\b", part)
            if year:
                fields["year"] = int(year[0])
        elif "today" in part or "yesterday" in part or work_day(part, now) != now:
            fields["day"] = work_day(part, now)
        elif base != now:
            fields["day"] = base
        cash = re.search(
            rf"(?:\$\s*|(?:spent|received|earned|paid|was|rate of) )({NUM})\b|({NUM})\s*(?:dollars?|per hour|/hour|an hour|/hr)\b",
            part,
        )
        if cash:
            fields["rate" if kind == "shift" else "amount"] = float(cash[1] or cash[2])
        name = identify(part, names)
        if kind == "expense" and not re.search(r"\b(at|from) ", part):
            name = ""
        if name:
            fields["name" if kind != "expense" else "vendor"] = name
        if minutes := time_worked(part):
            fields["hours"], fields["mins"] = divmod(minutes, 60)
        if kind == "expense":
            for token, category in {
                "suppl": "Supplies",
                "parking": "Travel & parking",
                "insurance": "Insurance",
                "licens": "Professional fees",
                "course": "Education",
                "phone": "Phone & internet",
                "accounting": "Accounting",
            }.items():
                if token in part:
                    fields["category"] = category
        results.append(fields)
    return results

"""Quiz: a multiple choice question (A to D) beside you. People type a letter in the Teams or
Zoom chat and the bars grow live. Press "reveal": the right answer lights up green and the
people who got it right are named, fastest first.

Questions live in config.yaml (effects: quiz: questions:), each with its answers and the right one.

Web addresses (Stream Deck):
  /effect/quiz               show / hide the quiz
  /effect/quiz/reveal        show the right answer and who got it right
  /effect/quiz/next          next question (votes cleared)
  /effect/quiz/prev          previous question
  /effect/quiz/go?n=3        question 3
  /effect/quiz/reset         clear the votes
  /effect/quiz/vote?name=Ana&answer=B    add a vote by hand (also handy for testing)

One vote per person; a new letter changes their vote, until the answer is revealed.
"""
import re

from effects._panel import SidePanel
from fx import blend, ease_out_back, ease_out_cubic, mix, rgb

LETTERS = "ABCDEF"
GREEN = (62, 200, 120)
_LETTER_ONLY = re.compile(r"^\s*(?:answer|antwoord|optie|option)?\s*[:\-]?\s*\(?([a-f])\)?\s*[.!)]*\s*$", re.I)
_LETTER_FIRST = re.compile(r"^\s*\(?([A-F])\)?(?:[.):!,]|\s)")      # "B because ...", "C) ..." (capital)


class Quiz(SidePanel):
    # what carries over when the Settings page changes this effect's settings
    keep_on_reload = ("index", "votes", "revealed_at")
    title = "Quiz"
    label = "Quiz"

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.questions = []
        for q in self.cfg.get("questions") or []:
            answers = [str(a) for a in (q.get("answers") or [])][:len(LETTERS)]
            if q.get("question") and len(answers) >= 2:
                correct = str(q.get("correct") or "").strip().upper()[:1]
                self.questions.append({"question": str(q["question"]), "answers": answers,
                                       "correct": LETTERS.index(correct) if correct and correct in LETTERS[:len(answers)] else None})
        if not self.questions:
            self.questions = [{"question": "Which share of work hours could AI save by 2030?",
                               "answers": ["About 5%", "About 15%", "About 30%", "More than 50%"], "correct": 2}]
        self.prompt = str(self.cfg.get("prompt", "Type A, B, C or D in the chat"))
        self.right_label = str(self.cfg.get("right_label", "Right"))
        self.index = 0
        self.votes = {}             # voter -> (answer index, time, name)
        self.revealed_at = None
        self.bars = {}              # answer index -> width shown now (0..1), glides to the target
        self._last = None

    # ---- the question ------------------------------------------------------------
    @property
    def q(self):
        return self.questions[self.index % len(self.questions)]

    def card_texts(self):
        letters = ", ".join(LETTERS[:len(self.q["answers"]) - 1]) + " or " + LETTERS[len(self.q["answers"]) - 1]
        prompt = self.prompt.replace("A, B, C or D", letters)
        return f"{self.label} · {self.index % len(self.questions) + 1}/{len(self.questions)}", self.q["question"], prompt

    def counter_texts(self):
        n = len(self.votes)
        if self.revealed_at is not None and self.q["correct"] is not None:
            right = sum(1 for a, _t, _n in self.votes.values() if a == self.q["correct"])
            return f"{right}/{n}", "right"
        return str(n), "answer" if n == 1 else "answers"

    def _go(self, index):
        self.index = index % len(self.questions)
        self.votes.clear()
        self.bars.clear()
        self.revealed_at = None

    def handle(self, action, now, options):
        if action == "chat":
            if self.fade.on and self.revealed_at is None:
                self._vote(str(options.get("voter") or options.get("name") or "?"),
                           str(options.get("name") or "Guest"), str(options.get("text") or ""), now)
        elif action == "vote":
            self._vote("hand:" + str(options.get("name") or len(self.votes)), str(options.get("name") or "Guest"),
                       str(options.get("answer") or ""), now)
        elif action == "reveal":
            if self.revealed_at is None:
                self.revealed_at = now
            else:
                self.revealed_at = None             # press again: hide the answer
        elif action == "next":
            self._go(self.index + 1)
        elif action == "prev":
            self._go(self.index - 1)
        elif action == "go":
            self._go(int(options.get("n", 1)) - 1)
        elif action == "reset":
            self._go(self.index)

    def set(self, on, now, options=None):
        if on and options and options.get("n"):
            self._go(int(options["n"]) - 1)
        super().set(on, now, options)

    def _vote(self, voter, name, text, now):
        answers = self.q["answers"]
        found = _LETTER_ONLY.match(text) or _LETTER_FIRST.match(text)
        choice = None
        if found and found.group(1).upper() in LETTERS[:len(answers)]:
            choice = LETTERS.index(found.group(1).upper())
        else:                                   # the answer itself, typed out
            plain = text.strip().lower().rstrip(".!")
            choice = next((i for i, a in enumerate(answers) if a.lower() == plain), None)
        if choice is not None:
            old = self.votes.get(voter)
            self.votes[voter] = (choice, old[1] if old and old[0] == choice else now, name)

    def summary(self) -> dict:
        counts = [0] * len(self.q["answers"])
        for a, _t, _n in self.votes.values():
            counts[a] += 1
        right = [n for a, t, n in sorted(self.votes.values(), key=lambda v: v[1]) if a == self.q["correct"]]
        return {"on": self.fade.on, "index": self.index, "total": len(self.questions),
                "questions": [q["question"] for q in self.questions],
                "question": self.q["question"], "answers": self.q["answers"],
                "correct": self.q["correct"], "counts": counts, "votes": len(self.votes),
                "revealed": self.revealed_at is not None, "right": right[:20], "rightCount": len(right)}

    # ---- drawing ---------------------------------------------------------------------
    def draw_content(self, frame, x0, y0, opacity, now):
        u, w = self.u, self.w
        dt = 0.0 if self._last is None else min(max(now - self._last, 0.0), 0.1)
        self._last = now
        answers = self.q["answers"]
        counts = [0] * len(answers)
        for a, _t, _n in self.votes.values():
            counts[a] += 1
        total = max(1, sum(counts))
        correct = self.q["correct"]
        reveal = 0.0 if self.revealed_at is None else ease_out_cubic((now - self.revealed_at) / 0.6)

        pad = int(28 * u)
        top = self.header + int(26 * u)
        bottom = self.h - int(150 * u)
        row_h = min(int(96 * u), (bottom - top) // len(answers) - int(14 * u))
        gap = int(14 * u)
        row_w = w - 2 * pad
        accent = self.colours["accent"]
        k = 1 - pow(2.718, -8 * dt) if dt else 1.0
        for i, answer in enumerate(answers):
            y = y0 + top + i * (row_h + gap)
            x = x0 + pad
            is_right = reveal > 0 and i == correct
            dim = 1 - 0.55 * reveal if reveal > 0 and correct is not None and i != correct else 1.0
            # row background
            bg = self.rounded(row_w, row_h, mix(self.colours["deep"], accent, 0.16), 255, radius=row_h * 0.28)
            blend(frame, bg, x, y, opacity * dim)
            # the bar
            target = counts[i] / total if sum(counts) else 0.0
            shown = self.bars.get(i, 0.0)
            shown += (target - shown) * k
            self.bars[i] = shown
            bar_w = int(row_w * shown)
            if bar_w > row_h * 0.6:
                colour = mix(mix(accent, self.colours["primary"], 0.15), GREEN, reveal) if i == correct else \
                    mix(accent, self.colours["primary"], 0.15)
                bar = self.rounded(bar_w // 4 * 4, row_h, colour, 235, radius=row_h * 0.28)
                blend(frame, bar, x, y, opacity * dim)
            # letter badge, answer, count
            badge_size = int(row_h * 0.62)
            badge_colour = GREEN if is_right else self.colours["deep"]
            badge = self.rounded(badge_size, badge_size, badge_colour, 255, radius=badge_size * 0.3,
                                 outline=mix(accent, self.colours["text"], 0.3) if not is_right else None)
            bx, by = x + int(row_h * 0.19), y + (row_h - badge_size) / 2
            if is_right:                         # a little pop when it is revealed
                pop = ease_out_back(min(1.0, (now - self.revealed_at) / 0.5), 2.5)
                by -= (1 - pop) * 6 * u
            blend(frame, badge, bx, by, opacity * dim)
            letter = "✓" if is_right and reveal > 0.5 else LETTERS[i]
            spr = self.text(letter, badge_size * 0.52, "bold", self.colours["text"], display=letter != "✓")
            blend(frame, spr, bx + (badge_size - spr.shape[1]) / 2, by + (badge_size - spr.shape[0]) / 2, opacity * dim)
            label = self.text(answer, row_h * 0.3, "semibold", self.colours["text"])
            blend(frame, label, bx + badge_size + int(16 * u), y + (row_h - label.shape[0]) / 2, opacity * dim)
            pct = round(100 * counts[i] / total) if sum(counts) else 0
            num = self.text(f"{counts[i]} · {pct}%", row_h * 0.26, "semibold",
                            mix(self.colours["text"], accent, 0.25))
            blend(frame, num, x + row_w - int(18 * u) - num.shape[1], y + (row_h - num.shape[0]) / 2, opacity * dim)

        # who got it right
        if reveal > 0 and correct is not None:
            right = [n for a, t, n in sorted(self.votes.values(), key=lambda v: v[1]) if a == correct]
            first_names = [n.split()[0] if n.split() else n for n in right]
            if right:
                shown_names = first_names[:6]
                line = ", ".join(shown_names) + (f" and {len(right) - 6} more" if len(right) > 6 else "")
                title = f"{self.right_label} ({len(right)}) · fastest first"
            else:
                line, title = "Nobody this time. Next question!", self.right_label
            ny = y0 + top + len(answers) * (row_h + gap) + int(26 * u) + (1 - reveal) * 16 * u
            head = self.text(title.upper(), 14 * u, "bold", GREEN)
            blend(frame, head, x0 + pad, ny, opacity * reveal)
            size = 26 * u
            names = self.text(line, size, "semibold", self.colours["text"])
            while names.shape[1] > w - 2 * pad and size > 14 * u:
                size -= 2 * u
                names = self.text(line, size, "semibold", self.colours["text"])
            blend(frame, names, x0 + pad, ny + int(26 * u), opacity * reveal)

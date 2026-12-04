# SurplyLive

My own lightweight presenter camera: Mac (Apple silicon). Elgato webcam in, calm animated overlays on top,
out through **OBS Virtual Camera** into Zoom, Teams and Meet. I never open OBS itself.

> Status: **Step 2**: six effects, a web address per effect, and Clear all. Stream Deck setup comes next.

## The control window (version 2.0)

The window is a calm "studio console":
* **Title bar:** a red **LIVE** status while you send to OBS Virtual Camera, grey **OFF AIR** when not.
  The settings button (top right) opens `config.yaml`, the slides folder, the SurplyLive folder or the log.
* **Preview:** exactly what your audience sees, with every effect.
* **Go live / Stop output**, your camera choice, and the output.
* **Slides:** choose a deck, click a thumbnail to jump to that slide, previous / next, shape,
  animation, and the blur / tint / frame switches. New PDFs in the slides folder appear when you
  open the deck list.
* **Effects**, grouped as Scenes, Moments and Overlays, plus timer lengths (3, 5, 10, 15 minutes)
  and **Clear all**.
* **Live poll** card while a poll runs, with Next question and Reset votes.
* **Status bar:** Zoom chat reader, the Stream Deck address and the camera in use.

The same window also opens in Safari at <http://127.0.0.1:8765/> while the app runs.
Your Stream Deck addresses are unchanged. Controls that switch your camera or start the output
only work from the SurplyLive window itself, so other web pages cannot use them.

Fonts: Inter and Space Grotesk (both free, SIL Open Font License; see the `fonts` folder).

## Timelines: your presentation, scene by scene (version 2.1)

A **timeline** is one presentation: an ordered list of **scenes**. A scene says exactly what is on
screen: which effects are visible (with the deck and slide, poll question, timer length, map).
Everything not in the scene is switched off, so a scene always looks the same, whatever happened
before. A running timer keeps running.

**In the window (Timeline panel, under the preview):**
* Choose the presentation. The scene strip shows every scene; **ON AIR** is the current one,
  **NEXT** the one after. Click a scene to jump to it.
* The big button goes to the next scene and shows its name. Pressing it on the last scene does nothing.
* **New** starts a presentation from what is on screen now. **Edit** opens the editor:
  add, rename, reorder, duplicate and delete scenes; choose what is visible and what plays once;
  **Use current look** fills a scene from the screen; **Try it now** shows a scene without moving
  in the timeline. Also duplicate, rename or delete the whole presentation.
* Each presentation is a file in the **`timelines`** folder (settings menu → Open timelines folder).
  Updates keep this folder.

**Stream Deck keys** (Website action, "GET request in background" ticked):

| Key | URL | Icon |
|---|---|---|
| Next scene | `http://127.0.0.1:8765/timeline/next` | `scene-next.png` |
| Previous scene | `http://127.0.0.1:8765/timeline/prev` | `scene-prev.png` |
| Back to scene 1 | `http://127.0.0.1:8765/timeline/first` | `scene-first.png` |
| Jump to scene 4 | `http://127.0.0.1:8765/timeline/go?n=4` | `scene-4.png` (`scene-1` to `scene-9` exist) |
| Next presentation | `http://127.0.0.1:8765/timeline/switch` | `presentation-switch.png` |
| A named presentation | `http://127.0.0.1:8765/timeline/switch?name=TVVL%20Keynote` | `presentation-tvvl-keynote.png` |

A key icon with the name of any presentation:
`.venv/bin/python tools/make_icons.py --presentation "Your Presentation Name"`
(it lands in `stream-deck-icons` as `presentation-your-presentation-name.png`).

Switching presentation does not change the screen yet; the next press of **Next scene** starts
its scene 1.

## Microsoft Teams chat (version 2.3)

Polls now read answers from the **Microsoft Teams** meeting chat too, just like Zoom. SurplyLive
reads whichever is in use; the status bar says e.g. **"Chat: reading the Teams chat"**.
* Keep the **meeting chat** open in Teams (in the meeting window or popped out).
* **Teams in Microsoft Edge** (teams.cloud.microsoft) works too: keep the Teams meeting as the
  **active tab** in its Edge window, with the meeting chat open. Other Edge windows are left alone.
  The status bar then says **"reading the Teams (Edge) chat"**.
* The same Accessibility permission as for Zoom is used.
* Names written as "Last, First" in Teams are shown as "First Last".
* Switch a reader off in `config.yaml` under `chat:` (`zoom: false` or `teams: false`).
* If Teams changes its layout in an update, run **`run_teams_probe.command`** again and send
  `teams_chat_probe.txt` to your developer.

## Chat panel and questions on screen (version 2.5)

The **Chat** panel (right side of the window) lists every message from the Teams or Zoom meeting
chat. Messages that were already there when SurplyLive found the chat are slightly dimmed.

**Select questions, then bring them on screen one by one:**
* **Click** messages to select them, in the order you want them: they get numbers 1, 2, 3...
  Click again to deselect.
* **Next question** (Stream Deck or the button in the panel): hides the question on screen and
  deselects it, then shows the new number 1. With nothing selected, nothing is shown.
* **Hide question**: hides the question on screen and deselects it; number 2 becomes number 1.
* Clear all and the Me key also hide (and deselect) it. Timeline scenes leave it alone, unless the
  scene says otherwise (below).
* The card shows the person's name, photo or initials and the question, on a slightly
  see-through background (`opacity` under `highlight:` in config.yaml, 0.5 to 1.0; default 0.85).
* **Pop out** opens the chat in its own small window that stays on top.
* **Photos:** Teams does not share participants' photos with other apps. Put photos of people you
  know in the **`people`** folder, named like they appear in the chat (`people/Ana Ribeiro.jpg`).

**In the timeline** (Edit → a scene → "Chat question when the scene starts"): leave as it is,
show the latest question from the chat, show my next selected question, or hide the question.

| Stream Deck key | URL | Icon |
|---|---|---|
| Next question | `http://127.0.0.1:8765/chat/next` | `chat-next.png` |
| Hide question | `http://127.0.0.1:8765/chat/hide` | `chat-hide.png` |
| Latest question from the chat (not from your selection) | `http://127.0.0.1:8765/chat/question` | `chat-question.png` |

## Stand-up deck (version 5.8)

The people of the active sprint as a small deck of face-down cards in the bottom-right corner. Press
*Draw a card*: the deck shuffles, one card flies out and flips over to show a name. Then it flips
once more and grows into that person's story card, beside you: what they work on, written by you
before the session. Your face stays free. No Jira and no points: a stand-up, not a score.

* **Before the session:** Sprints panel, *Stand-up deck*. Add each person with a first name, up to
  three lines on what they work on and, if needed, what they need help with. Start a line with a
  story key (like `SL-12 Login page`) and the key shows as a tag. *Same people as …* copies the names
  from an earlier sprint (the cards start empty).
* **During the stand-up:** *Show the deck*, then *Draw a card*. Whoever had a turn leaves the deck;
  the next draw sends the story card away and picks someone else. *Everyone back* puts them all in again.
* **Stream Deck:** `/sprint/standup` (show / hide), `/sprint/draw` (draw a card), `/sprint/everyone`
  (everyone back). Icons in `stream-deck-icons`: `sprint-standup.png`, `sprint-draw.png`,
  `sprint-everyone.png`. (The older addresses `/effect/standup`, `/effect/standup/spin` and
  `/effect/standup/reset` keep working.)

The names and cards are stored with the sprint in sprints.json, on this Mac only.

## Jira connection (version 5.5.1)

**Boards without sprints (5.6).** If your Jira board has no sprints yet (Kanban), make the sprint in
SurplyLive yourself (name, dates, goal) and press *Get stories from Jira*. The board's stories go into
your active SurplyLive sprint: everything not done yet, plus what was finished since the sprint's
start date. Name, dates and goal stay yours. To keep the backlog out, fill in *Only stories with this
label* (for example `sprint-1`) and give the stories of this sprint that label in Jira. Still read only.

**Connection trouble? (5.5.2)** Fill in the Jira tab and press **Check the connection**. SurplyLive tries each step one by one (address, email, token shape, reaching the site, classic token, scoped token in two ways) and lists what worked and what Jira answered. The list never contains your token, so you can copy and share it. Spaces that sneak into a pasted token are removed automatically.
Get your stories straight from Jira, with your own API token. No admin rights needed, and paste and
CSV keep working as before (nothing depends on the connection).

**Set it up once** (Sprints panel, *Update data*, the **Jira** tab):
1. **Jira address:** like `yourcompany.atlassian.net`.
2. **Your email** and **API token**. Jira Cloud: make the token at id.atlassian.com, Security, API
   tokens, Create API token. Jira Server or Data Center: leave the email empty and use a personal
   access token.
3. Press **Connect**. SurplyLive checks it with Jira first, and only saves it when Jira says yes.
4. **Find your board** (type part of its name) and choose it.

**Then, each time:** press **Get stories from Jira** (tick *Also save today's check-in* if you
like). It fetches the board's active sprint: key, summary, status, story points, created and
resolved dates. The first time a Jira sprint comes in, SurplyLive makes a sprint for it with the
name, dates and goal from Jira and makes it the active sprint; its commitment is the total at that
first fetch (you can change it). After that, the same sprint is updated. Your own goal and *why it
matters* are never overwritten. Stories that left the sprint in Jira are removed here too.

* A story counts as done when Jira puts its status in the done column, whatever the status is called.
* Sub-tasks are skipped. The story points field is found by itself (the board's estimate field).
* **People are never fetched:** assignee, reporter and similar fields are not even asked for.
* The connection is kept in `jira.json` in the SurplyLive folder, readable by you only. The token is
  never shown in the window, on screen or in the log. *Disconnect* removes it.
* When Jira cannot be reached (no internet, VPN, or your company blocks API tokens), the panel says
  why in plain words.
* SurplyLive only **reads** from Jira. It never sends, changes or deletes anything there.

**A read-only token (recommended).** At id.atlassian.com, Security, API tokens, choose *Create API
token with scopes*, pick **Jira**, and select only these read scopes:

| Scope | What SurplyLive reads with it |
|---|---|
| `read:board-scope:jira-software` | finding your board and its active sprint |
| `read:project:jira` | Jira also requires this to list boards (missing from the 5.5.1 list) |
| `read:sprint:jira-software` | the sprint and the stories in it |
| `read:issue-details:jira` | each story's summary, status, points and dates |
| `read:jql:jira` | needed by Jira for the list of stories in a sprint |
| `read:board-scope.admin:jira-software` | which field holds your story points (read-only, despite "admin" in the name) |
| `read:jira-work` | backup for finding the story points field |

Scopes cannot be added to an existing token: make a new one. If Check the connection says
"scope does not match", the token is right but misses one of these scopes. A classic token (*Create
API token*, no scopes) avoids this: it can read what you can read in Jira, and SurplyLive still only reads.

Tokens with scopes only work through api.atlassian.com; SurplyLive finds that route by itself (it
asks your Jira site for its public cloud id) and remembers it. If *Connect* works but *Get stories*
says Jira does not allow something, a scope is missing: make a new token with the full list.

| Key | Website address | Icon |
|---|---|---|
| Get the stories from Jira | `http://127.0.0.1:8765/sprint/jira` | `sprint-jira.png` |
| Get the stories and save the check-in | `http://127.0.0.1:8765/sprint/jira?checkin=1` | `sprint-jira.png` |

## Sprint value: goal, confidence and value cards (version 5.4)
Points show effort; these show value. All of it stays at team level: no names, no points per person.

**Why it matters.** Each sprint now has a line under the goal (Sprints panel, *Why it matters*), for
example *So new customers can pay in one click*. It shows under the title of Team stats, the
confidence vote and the value cards.

**Team stats, redesigned.** Six tiles (two rows beside you, one row in full screen), then the
points per working day, then the facts along the bottom. The three new tiles:
* **Say / do:** points done divided by points committed. The big number is the average of the last
  three closed sprints, with where this sprint is heading at the current pace. 80 to 100% shows as
  *healthy*; lower as *overcommitting*; always above 100% as *undercommitting*.
* **Scope change:** points added (or taken out) since the start, like *+4 pts added, 36 → 40*.
* **Cycle time:** the average number of days from created to done, for the stories done in this
  sprint. This needs the *Created* column in the Jira export (the CSV export has it). Strictly this
  is lead time, as the export has no "started" date.

**Goal confidence vote.** Press **Confidence vote**: the screen asks *How sure are we to reach the
goal?* and the team types 1 to 5 in the Teams or Zoom chat (a message that is just the number,
like `4` or `4/5`). A gauge shows the average, with a bar for each answer and the rounds before.
Someone who votes again changes their vote. People in the room can be added with the 1 to 5
buttons in the panel. Only the counts are saved, one round per day, never who voted what.

**Value cards.** In the panel under *Value cards*, write up to six things customers get from this
sprint, in their words (*Customers can now pay with iDEAL*), with one line more and an optional
picture (a screenshot works well). Press **Value cards** at the sprint review: they fly in one
after another. Press **Next** for one card at a time, so you can talk about each one. The pictures
are kept in the `sprint_images` folder; updates keep it.

In a session, the Sprint Road cue has two new moments: *Goal confidence vote* and *Value cards*.

| Key | Website address | Icon |
|---|---|---|
| Goal confidence vote | `http://127.0.0.1:8765/sprint/confidence` | `sprint-confidence.png` |
| Value cards | `http://127.0.0.1:8765/sprint/value` | `sprint-value.png` |
| Value cards, one per Next | `http://127.0.0.1:8765/sprint/value?step=1` | `sprint-value.png` |
| Next card (in the value cards) | `http://127.0.0.1:8765/sprint/next` | `sprint-next.png` |
| Add a confidence vote by hand | `http://127.0.0.1:8765/sprint/vote?n=4` | `sprint-confidence.png` |

## Team stats (version 5.3)
A statistics page for the whole team, next to the road and the gallery. Press **Team stats** (in
the Sprints panel under *On screen*, on the Show card, or the Stream Deck key below) and press it
again to go back to the road. It shows:
* **Last 7 days:** the points the team closed, with ▲ or ▼ against the week before.
* **Stories closed** in the last 7 days, and in the whole sprint.
* **Best day** of the sprint so far.
* **Points per working day** as bars that grow in, with the team's average as a dashed line and
  today marked. Days still to come are shown as empty outlines.
* Along the bottom: how much of the sprint is done, points per day, a streak of days with progress,
  the average of earlier sprints, and the biggest story closed.

Like everything in Sprints it is **team level only**: no people, no points per person. The same
numbers (smaller) are in the Sprints panel under *Team stats*. In a session, choose *Team stats* as
the moment of a Sprint Road cue.

## Sprints: the Road to success (version 5.2)

Make sprint reviews and check-ins feel like a team game. The sprint becomes a road trip: the road
follows the ideal line from **Sprint start** to a finish flag with your sprint goal, with a
checkpoint every week. Your team drives along it as one avatar: **green** when you are on or ahead
of the plan, **amber** when behind. A dotted line shows where the current pace leads ("At this pace
we finish 2 days early" or "We need 6 more points per week to make it"), the weather in the corner
tells the mood (**sunny** on track, **cloudy** a little behind, **storm** more than 15% behind), and
three big numbers say the rest: done, remaining, days left.

**Team level only.** No points per person, no leaderboards, no names of people on screen. Columns
such as Assignee or Reporter are never read or stored.

**No Jira connection needed** (no admin rights, no API). Everything is kept in `sprints.json` in the
SurplyLive folder, on this Mac only; updates keep it.

### The Sprints panel (Edit, left rail → Sprints)
* **Sprints:** make a new sprint (name, goal, start, end, committed points). One sprint is active;
  closed sprints stay for the gallery. A demo sprint (with three finished ones) is there to try it.
* **Now:** total, done, remaining, days left, the weather, the forecast and a small chart.
* **Update data**, three ways:
  * **Paste:** copy the rows from a Jira list or a spreadsheet (with the header line), paste, press
    *Read the rows*. You see how many stories are new or changed, which closed since the last
    check-in, and which rows could not be read (and why). Then *Import*.
  * **CSV file:** Jira → Filters → your sprint → Export → CSV. Any columns are fine.
  * **Manual:** just type the points done (or remaining) for today. Works fully on its own.
* Column names are recognised in many forms (Issue key / Key, Summary, Status, Resolved, Sprint,
  Story Points / Story point estimate / Custom field (Story Points)). If a needed column is not
  found, SurplyLive asks which one it is and remembers that. Dates like `03/Dec/26 2:15 PM`,
  `2026-12-03` and `3-12-2026` all work.
* A story counts as done when it has a resolved date, or its status is in your done list (Settings
  in the panel; Done, Closed, Resolved to start with). Importing again updates stories by their key,
  never twice. *This is the full sprint list* removes stories that are no longer in it.
* **Save check-in** stores today's numbers (one per day). The road and the forecast use these.
* **On screen:** Show, Check-in, Next story, Celebrate, Gallery, Full screen, and Burndown / Burnup
  (burnup also shows an honest scope line, so you see when work was added).

### The moments
* **Reveal:** the road draws itself, then the team drives to where it is now.
* **Check-in:** the stories closed since the last check-in appear as cards and fly to the team, one
  by one; with each card the line drops and the team moves on. Without stories (manual numbers)
  the team drives from the last check-in to today.
* **Next story:** the same, one story per press, so you can talk about each one.
* **Celebrate:** confetti and the goal banner. Also by itself when the goal is reached, or when the
  team moves from behind to ahead of the plan.
* **Gallery:** the last closed sprints side by side as small roads, with team records (Most points,
  Fastest finish, Steadiest road).

In a session, add **Sprint Road** from + (Moments); in the cue choose *Reveal the road*, *Check-in*
or *Gallery*, and *Beside you* or *Full screen*.

### Stream Deck
Website action, "Access in background" on. The icons are in the `stream-deck-icons` folder.

| Key | Website address | Icon |
|---|---|---|
| Show / hide | `http://127.0.0.1:8765/sprint/toggle` | `sprint.png` |
| Show (reveal) | `http://127.0.0.1:8765/sprint/show` | `sprint.png` |
| Hide | `http://127.0.0.1:8765/sprint/hide` | `sprint.png` |
| Check-in moment | `http://127.0.0.1:8765/sprint/checkin` | `sprint-checkin.png` |
| Next story | `http://127.0.0.1:8765/sprint/next` | `sprint-next.png` |
| Celebrate | `http://127.0.0.1:8765/sprint/celebrate` | `sprint-celebrate.png` |
| Burndown / burnup | `http://127.0.0.1:8765/sprint/mode` | `sprint-mode.png` |
| Full screen / beside you | `http://127.0.0.1:8765/sprint/fullscreen` | `sprint-fullscreen.png` |
| Gallery | `http://127.0.0.1:8765/sprint/gallery` | `sprint-gallery.png` |
| Team stats | `http://127.0.0.1:8765/sprint/stats` | `sprint-stats.png` |
| Save today's check-in (from the stories) | `http://127.0.0.1:8765/sprint/save` | `sprint-save.png` |

Each answers with a short JSON line, for example `{"ok": true, "sprint": "checkin"}`. The same
list is in the Sprints panel under *Stream Deck keys*.

**Also new:** the confetti of Guess the number is now shared with the sprint celebration. Tests for
the sprint calculations and the import are in the `tests` folder (`python -m unittest discover tests`).

## One look for every moment (version 5.1)

The quiz, rating, live map, guessing game and spin wheel now share the look of the new poll card:
a dark see-through glass card with a glowing teal border, a small label with the bar icon, the
question in the display font, answers as pills, and teal fill bars (the right quiz answer and the
wheel's winner still light up in green and gold).

* **Quiz** and **Rating**: the glass card beside you; quiz answers as pills with round letter badges.
* **Live map**: the map in a glass frame with the label.
* **Guess the number**: the question panel, the counter and the name bubbles in glass; the winner's
  big card too. The measuring tape stays.
* **Spin the wheel**: a teal rim and pointer, the label as a glass pill (now top right, clear of
  your logo) and a glass card for the winner.
* The accent colour can be changed per moment in Settings (`accent_colour`).

**Spin from the Stream Deck with an empty wheel:** the wheel now gets the names from Teams by
itself and spins as soon as they are in (it says "waiting for names" meanwhile).

## Queue, older chat, participants (version 5.0.4)

* **The queue is back** in the new window: **+ Queue** on any message lines it up (#1, #2 …). At the
  top of the Chat tab, the Chat drawer and the questions list: what is **on screen** (Hide), what
  is **next**, and **Show next ▶** (the same as the Stream Deck key `/chat/next`).
* **Older chat is left out:** when your call comes from an existing Teams chat or is a recurring
  meeting, messages from more than 15 minutes before SurplyLive started reading no longer appear.
  Messages from those 15 minutes show as "before" (the pre-show chat).
* **Participants now and Peak:** the number is also read from the badge next to Teams' People
  button, and from the People panel ("In this meeting (4)"). When Teams does not show it on the
  button, SurplyLive refreshes it from the People panel at most every 5 minutes while you are live.

## Teams chat reading, faster (version 5.0.3)

The Teams reader could get stuck at "starting": Teams makes every chat and conversation readable,
and SurplyLive searched all of it several times per round. Now it finds the meeting window first
(the one with the microphone and People buttons) and only looks there, never inside long chat
histories, reads the chat first and the people count and names after it, and never searches for
longer than a moment per step. System shows what it is doing ("looking for the meeting in Teams",
"join a meeting in Teams", "open the meeting chat in Teams") and which windows it saw.

## Fixes (version 5.0.2)

* The chat status shows **Teams first**; Zoom's message only when Teams is not running.
* Teams is also found when it was started after SurplyLive.
* **System** (top right) lists the Teams and Zoom chat on a line each, and when Teams is not read,
  what SurplyLive saw (its windows, meeting buttons, chat lists): send that line to your developer.

## Fixes (version 5.0.1)

* **The logo stays put:** the poll card (and the poll's Gauge and Jars looks) move only your camera
  picture aside; the logo and other overlays stay where they are.
* **Teams meeting chat found again:** SurplyLive takes the chat in the window with the meeting
  buttons (its only chat, or the one at the "Meeting chat" heading), whatever the window is called.
  It still never reads a private or group chat.
* The **Chat** button at the top has a dot: green when the chat is read, amber when not (point at
  it for the reason).

## The new window: Edit and Show (version 5.0)

SurplyLive has a new window with two screens; switch with **Edit | Show** at the top.
(The previous window is still there as a fallback: System → Classic window, or
`http://127.0.0.1:8765/classic`.)

### Edit: build your session
* **Your session** (top left): switch sessions, make a new one, set its length and start time,
  rename or delete it. A new session asks **how long it is** (30, 45, 60, 90 minutes or your own)
  and, if you like, **when it starts**: the timeline then shows clock times (14:00, 14:10, …).
* **Add interaction** (the + on the left): Poll, Yes / No, Quiz, Rating, Map, Word cloud, Guess
  the number, Spin wheel, and scenes: Slides, Pre-show, Just me, Back soon, Break. A new cue lands
  after the selected one. **On top of the selected cue**: Logo, People count, Countdown.
* **The timeline** at the bottom: every cue is a card as wide as its time, with its step number,
  start time and length. Drag a card to move it. The budget says how your plan fits:
  "Planned 25 min of 30 min · 5 min to spare" (or "over").
* **The panel on the right** shows the selected cue: its name, **time** (− and +; the cues after it
  move along), **trigger timing** (on cue: it stays until you press Next; or automatically when its
  time is up), its own settings (question, look, answer options, deck, map …), what is also on
  screen, the chat question, and your **notes**. **Test interaction** fills it with made-up
  answers; **Preview scene** shows it in the preview. Selecting a cue shows it in the preview too
  (not while you are live).
* Everything saves by itself ("Saved" at the top).
* **Library** (your sessions), **Assets** (slide decks, the slides folder) and **Notes** on the left;
  **Chat** and **System** (health check, iPad / phone, log) at the top; at the bottom **Go Live**,
  **Record**, the camera, the output, the microphone meter (while recording) and the total time.

### Show: run it
* At the top: **LIVE**, the time since you started, your session, **Audience**, camera and output,
  and **End Session** (asks first; then off air, recording saved, summary saved, clock back to 0).
* **Next cue** with the **stage timer** of the current cue (time spent / planned; red when over) and
  your **pace**: "2 min behind · ends 14:47" against your plan (hover for the session's own end).
* The **program view**: exactly what your audience sees.
* **Previous**, **Hold** (pauses the stage timer; time on hold does not count against you, and an
  automatic cue waits), **Me** (back to just you) and the big **Next**. Arrow keys work too.
* The **cue strip**: current, next and after, with the whole session as a line and a red "now".
* **Engagement**: **Call participants** (now, change, the last 10 minutes, peak, joined, how many
  took part), the **live results** of what is on screen with its buttons (close the poll, reveal
  the quiz, spin the wheel, the guessing game's steps …) and **incoming questions & messages**:
  questions first, with **Show on screen** and **Mark answered**. **Chat**: every message.
* On the **iPad** the same screen stacks: program and buttons on top, Engagement below.

### Poll with answer options
A new poll beside you as a glass card: your question with 2 to 8 options ("Zeer goed, Goed,
Neutraal, Kan beter"). People type the number (`2`), the letter (`B`) or the option itself
(`goed`); **multiple choice** allows `1 3`. Each option fills with its share and the leader glows;
**Close poll** freezes the result (the winner turns gold). Set it per cue in Edit, or in
Settings → Poll with answer options. (The Yes / No poll with its five looks is still there.)

### Timing in the session summary
The summary lists every cue with its planned and its real time ("took 4:20 · 1.3 min longer").

### Stream Deck
| Key | Website address | Icon |
|---|---|---|
| Next cue | `http://127.0.0.1:8765/timeline/next` | `scene-next.png` |
| Previous cue | `http://127.0.0.1:8765/timeline/prev` | `scene-prev.png` |
| Hold / continue | `http://127.0.0.1:8765/timeline/hold` | `hold.png` |
| Poll with options: show / hide | `http://127.0.0.1:8765/effect/choice` | `choice.png` |
| Close the poll / open again | `http://127.0.0.1:8765/effect/choice/close` | `choice-close.png` |

## Names from Teams by themselves (version 4.5.4)

Teams only shows names in its People panel. SurplyLive now gets them by itself when it helps:
* when people join the call (it waits 20 seconds for a group to settle, then reads once);
* a few seconds after you go live;
* at most once every 2 minutes, and never when it already knows as many names as there are people.

Each time, People opens for 2 to 3 seconds on your screen and Chat comes back by itself; the
audience sees nothing of it (they see SurplyLive's picture). Messages sent in the meantime still
come in. Settings → Chat reading → **Get names from Teams by itself**: when_people_join (standard),
every 5 min, every 10 min, or off. "Get names from Teams" in the wheel card still works any time.

## Only this meeting's chat and people (version 4.5.2 and 4.5.3)

* **Never a private or group chat:** SurplyLive only reads the chat of a running Teams meeting:
  the chat under the "Meeting chat" heading, in the window with the meeting buttons (microphone,
  People). Chatting with a colleague before or during your session no longer ends up in
  SurplyLive, on the wheel or in the people count. Before the meeting starts, the chat line says
  "open the meeting chat in Teams". The same goes for Zoom: never its Team Chat.

* **Recurring Teams meetings** keep one chat for all their sessions. SurplyLive now only reads the
  messages since the latest "Meeting started" in that chat, so messages and names from earlier
  sessions no longer appear.
* **Scrolling up** in the chat loads older messages. Those now count as old (shown in grey, never a
  poll answer, guess or new name on the wheel), in Teams and in Zoom.
* **Spin the wheel** only adds people who write in the chat during the session.
* **Zoom:** participant names are only read from the meeting's own windows (meeting and
  Participants), never from Zoom Team Chat or your contacts.

## Guess the number (version 4.5)

A guessing game for the whole room, drawn on a measuring tape along the bottom of the picture.
You ask a question with a number for an answer ("How many keys does a piano have?") and everyone
types a guess in the Zoom or Teams chat.

1. **The question.** Each guess lands on the tape as a dot, with the first name and the number over
   it for a moment. The tape draws its own scale from the guesses, so nothing on it gives the answer
   away; one wild guess does not stretch it but stands past the end, under a small arrow.
2. **The real number.** Guessing closes and a coral pin runs along the tape, counting, to the answer.
3. **The closest, revealed.** The panel says "And the closest is…" and the other guesses go out one
   by one, from the farthest towards the answer: fast at first, slower at the end, with a breath
   before the last runner-up goes. The last dot left glows, then pops up as the winner's initials
   with light rays and confetti, and a big name card shows their name, guess and how far off they
   were. After a few seconds the card settles into the panel, with up to three runners-up (their
   dots light up gold), and the stretch between the guess and the answer is marked on the tape.
   Settings → Guess the number → **Big reveal** off: the winner appears straight away. A tie goes to whoever typed first; changing your guess
   puts you at the back of that line.

**What counts as a guess:** one number, alone or in a short line: `90`, `1,284`, `1 284`, `7.5`,
`7,5`, `90 keys`, `$500`, `30%`, `2k`, `14 million`, `2 mil`, `about 90`, `90 for me`, `I say 90!`,
`ik denk 85`. One guess per person; their last one counts.
Left out: `+1`, two numbers (`8/10`, `10:30`, `80-90`), `2nd`, `5pm`, and words on both sides of
the number (`back in 5 minutes`). A lone `k` or `m` counts as thousand or million only when the
real number is big enough (`5k` for a 5 km race stays 5). `1.284` and `1,284` are read the way
that is nearer the real number.

**In the window** (also on the iPad) the **Guess the number** card shows, for your eyes only, the
answer and who is closest right now. Buttons: **Reveal the number** / **Show the closest**,
**Lock in** (stop taking guesses) / **Reopen**, **Hide guesses** (the room sees only the count
until the reveal), **Back to the question** (guessing opens again, guesses kept), **New round**
(next question, guesses cleared), and **Sit out** beside every guess (e.g. a co-host who knows the
answer).

**Settings → Guess the number:** your questions, each with its answer and unit (`88 keys`, `$1,200`,
`330 m`); who wins: **closest** or **no_over** (closest without going over; if everyone went over,
nobody wins); show guesses as they come in; runners-up (0 to 3); people who never count; size;
tape and panel colours with their opacity; and every word on screen, for your own phrasing or Dutch.

**Timeline:** add Guess the number to a scene and choose which question it asks.
**Session summary:** each round with the answer, the closest and the runners-up.

**Stream Deck** (Website action, "GET request in background" ticked). Keys that cannot be undone
ask twice: press once, then again within 4 seconds (the window card says when one is waiting).

| Key | Website address | Icon |
|---|---|---|
| Show / hide the game | `http://127.0.0.1:8765/effect/guess` | `guess.png` |
| Reveal the number, then the closest (twice) | `http://127.0.0.1:8765/effect/guess/next` | `guess-next.png` |
| Lock in / reopen | `http://127.0.0.1:8765/effect/guess/lock` | `guess-lock.png` |
| Hide / show the guesses | `http://127.0.0.1:8765/effect/guess/hide` | `guess-hide.png` |
| New round (twice) | `http://127.0.0.1:8765/effect/guess/round` | `guess-round.png` |

## Names from Teams with one press (version 4.4)

Spin the wheel now gets the names from Teams by itself: see "Who is on the wheel" below.
Big meetings: Teams may only list the people that fit on screen in its People panel; press
**Get names from Teams** again later, and people who write in the chat are always added.

## Teams chat after opening it late (version 4.3.1)

* Opening the Teams meeting chat after SurplyLive started now works without a restart. SurplyLive
  always picks the chat of the meeting (the window with the microphone and People buttons) and
  never reads another Teams chat, such as a private chat in the main window, during a meeting.
* If no meeting chat is found for a while, SurplyLive reconnects to Teams by itself.

## Spin the wheel (version 4.3)

A big wheel rises from the bottom of the picture with the names of the people in your call. It
spins, slows down and stops on one name under the gold pointer; that name appears large above the
wheel ("You're up!"). You stay in the middle of the picture.

**Who is on the wheel**
* **Everyone in the call:** SurplyLive reads the names from the participants list and keeps them.
  **Teams:** Teams shows People *or* Chat, never both. SurplyLive handles that for you: when the
  wheel appears and has no names from the call yet, it opens **People** for a moment, takes the
  names from "In this meeting" (not "Others invited" or the lobby) and goes back to **Chat**.
  Press **Get names from Teams** in the wheel card (or the Stream Deck key) to do it again, e.g.
  for people who joined late. **Zoom:** open the **Participants** panel; it can stay open next to
  the chat.
* **Everyone who writes in the chat**, also when the panel is closed.
* **Names you add by hand:** in the wheel card, "Add names by hand" (separate names with ";").
* **Never picked:** Settings → Spin the wheel → Never pick (for example yourself, your co-host or
  the organiser). In the window you can also tap a name to leave that person out; tap again to
  put them back.
* With fewer than 12 people every name comes round more than once; with more than 36 each spin
  shows a fair sample. The winner is always drawn from everyone, so everyone has the same chance.

**In the window** (also on the iPad): the **Spin the wheel** card shows the names, **Spin**,
**Take winner off** (so the next spin picks someone new) and **Everyone back**.

**Timeline:** add Spin the wheel to a scene; the scene editor has a **Wheel question** line
(e.g. "Who wins the book?"). The **session summary** lists everyone the wheel picked.

**Stream Deck** (Website action, "GET request in background" ticked; icons in `stream-deck-icons`):

| Key | Website address | Icon |
|---|---|---|
| Show / hide the wheel | `http://127.0.0.1:8765/effect/wheel` | `wheel.png` |
| Spin (shows the wheel first if needed) | `http://127.0.0.1:8765/effect/wheel/spin` | `wheel-spin.png` |
| Take the winner off | `http://127.0.0.1:8765/effect/wheel/remove` | `wheel-remove.png` |
| Get names from Teams | `http://127.0.0.1:8765/effect/wheel/names` | `wheel-names.png` |

**Settings → Spin the wheel:** the question, the text above the winner, whether names come from the
call and/or the chat, extra names, never pick, winners leave the wheel automatically, spin time.

**Checking the names (once, in a real meeting):** reading the names from Teams' People panel is
built on a probe of a real meeting; Zoom's Participants panel has not been checked yet. In a meeting with the Participants or People panel open, double-click
`run_people_probe.command`. At the end of `people_probe.txt` it lists the names the wheel would
use. If they are wrong or missing, send that file to your developer. (It contains the names of
the people in that meeting, so share it only with them.)

## Five poll looks (version 4.2)

The Yes / No poll now has five looks of its own, so it no longer looks like other tools:

| Look | What people see |
|---|---|
| **Tug of war** (`tug`) | A wide bar across the bottom; green and red push against each other, a glowing seam moves with every vote, faces of the voters at both ends. |
| **Live gauge** (`gauge`) | A card beside you with a half circle meter from No to Yes; the needle swings with each vote, voters' names gather below. |
| **Ballot jars** (`jars`) | Two glass jars beside you; every vote drops in as a ball with the voter's initials. |
| **Scoreboard** (`score`) | A sports scoreboard at the bottom with flipping numbers, YES against NO. |
| **Swipe** (`swipe`) | Every vote flies in as a name card, left for No and right for Yes, with a balance bar below. |

Gauge and Jars sit beside you, so (like slides and the map) they move your camera picture aside.

Where you choose the look:
* **In the window, during a poll:** the Live poll card has a button for each look. Switching keeps the votes.
* **Per scene in a timeline:** the scene editor has a **Look** choice next to the poll question.
  "As in Settings" uses your standard look.
* **Your standard look:** Settings → Poll → Style.
* **Stream Deck:** one key per look, each with its own icon from the `stream-deck-icons` folder:

  | Key | Website address | Icon |
  |---|---|---|
  | Tug of war | `http://127.0.0.1:8765/effect/poll/style?style=tug` | `poll-tug.png` |
  | Live gauge | `http://127.0.0.1:8765/effect/poll/style?style=gauge` | `poll-gauge.png` |
  | Ballot jars | `http://127.0.0.1:8765/effect/poll/style?style=jars` | `poll-jars.png` |
  | Scoreboard | `http://127.0.0.1:8765/effect/poll/style?style=score` | `poll-score.png` |
  | Swipe | `http://127.0.0.1:8765/effect/poll/style?style=swipe` | `poll-swipe.png` |

  Use the Website action with "GET request in background" ticked. A look key changes the look of
  a running poll (votes stay) and sets the look for the next poll you start.

## Speaker notes, co-host suggestions and the session summary (version 4.1)

### Speaker notes
Every timeline scene has a **Speaker notes** field (Edit timeline → scene). In Show mode the notes of
the current scene stand under Before · Now · Next in a calm yellow box, with the first line of the
next scene's notes below it. Only you and your co-host see them, never the audience.

### Co-host suggestions
Every chat message has a small ☆. When your co-host taps it on the iPad, the message is marked
**★ SUGGESTED BY CO-HOST** in your chat (yellow edge), and the chat header shows "★ 2 suggested";
click that to see only the suggested messages (click again for all). You decide what goes on
screen: click the message as usual. A suggestion disappears once the message is on screen, or when
the ☆ is tapped again. You can also star messages yourself, as a reminder.
In Show mode **Next on screen (name)** is now a big button under the chat.

### Session summary
While you present, SurplyLive keeps the results of every poll, quiz (with who was right), rating
(with before and after), word cloud and map, each with a picture of what the audience saw, plus the
chat messages you put on screen, the questions from the chat, the number of participants and the
time on air. Prepare mode → **Session summary**:
* **View**: opens the page in your browser.
* **Save to share**: saves it as one HTML file in the **summaries** folder (pictures inside), to e-mail
  or share with your audience. In the browser, File → Print → Save as PDF gives a PDF.
* **New session**: start collecting again (e.g. before the next session on the same day).

## Show mode and Prepare mode (version 4.0)

SurplyLive now has two modes, switched with **Show | Prepare** at the top right (or ⌘M):

### Show mode: your control room during the session
Only what you need while presenting, big and calm:
* **Status line:** ON AIR (click to go live or stop), REC with the time (click to start or stop
  recording), people in the call, whether the chat is being read, a ⚠ when something needs
  attention (click it for Prepare mode), and the clock: time on air while live, otherwise the time.
* **Me** (green): back to just you, every effect off, the same as your Me key. Always in the same place.
* **Preview**, with a red edge while on air, and under it what the audience sees now
  ("On screen: Quiz · Logo · People count").
* **Timeline:** progress bar plus **Before · Now · Next**. Your Stream Deck runs it; clicking Next or
  Before does the same.
* **Now showing:** only the controls of what is on screen (Reveal, Next question, Ask again ...).
* **Chat**, the whole right column: every message; the one on screen pinned on top with **Hide**,
  your selection numbered, and **Next on screen (name)** in yellow.

The iPad or phone (remote control) always shows Show mode, so your colleague sees the same
overview. On a phone: tabs Control and Chat.

### Prepare mode: before the session
The full window you know: timeline editor, slides, effects to try out, camera, Settings (menu),
plus a **Ready for the session?** checklist at the top right: camera, OBS output, chat, timeline,
slides decks used by your scenes, and anything else that needs attention.

SurplyLive remembers the mode you used last. The pop-out chat window is not affected.

## Recording, and chat messages during the pre-show (version 3.9)

### Record button
Next to **Go live** there is now a **Record** button. It records exactly what SurplyLive sends to
the meeting (your camera with every effect, slide, quiz and map) plus your voice, as an MP4 file
that plays everywhere (QuickTime, a browser, YouTube, Teams, ...).

* Press **Record**; it turns red and counts the time ("Stop recording · 12:34"), and the status at
  the top shows ● REC. Press again to stop. Closing SurplyLive also stops and saves it.
* The files go to the **recordings** folder: menu → **Open recordings folder**. Named like
  "SurplyLive 2026-11-29 10.15.00.mp4". Updates never touch this folder.
* Recording works with or without Go live, so you can also record a rehearsal.
* Sound: your Mac's default microphone (Settings → Recording → Microphone to pick another, e.g.
  "Elgato"). It records **your** voice, not the other people in the meeting; for the whole meeting
  use the recording of Zoom or Teams itself.
* **One-time step for the Mac app:** double-click `make_app_mac.command` once after this update, so
  macOS can ask whether SurplyLive may use the microphone (click **OK**). Until then SurplyLive
  records without sound and says so under the button.
* While recording, a small **sound meter** on the REC button shows that your voice comes in (green
  bars). If the microphone gives only silence, REC turns yellow with "no sound" and tells you why
  (permission, muted, or another microphone is the default). The Prepare checklist also shows
  whether recordings will get sound (since 4.1.1).

| Stream Deck key | URL | Icon |
|---|---|---|
| Start / stop recording | `http://127.0.0.1:8765/record` | `record.png` |
| Start recording | `http://127.0.0.1:8765/record/start` | |
| Stop recording | `http://127.0.0.1:8765/record/stop` | |

### Chat messages during the pre-show
Messages you select in the Chat panel (and **Next question**) now also appear during the pre-show,
on top of it, in a spot that fits each style: bottom right for Glass ring, bottom middle for
Aurora, under the camera window for Editorial. During the pre-show the card says "From the chat"
instead of "Question from".

## Logo in the corner, also when it is big (version 3.8.1)

Empty, transparent space around your logo file is now cut away automatically, so a big logo
(e.g. `height: 300`) still sits right in the corner you chose. The distance from the edges is
the new **Margin** setting (Settings → Logo, default 36 pixels). The pre-show uses the trimmed
logo too.

## Tidier window (version 3.8)

The window no longer needs a long scroll:

* **Chat is always in view** on the right and uses all the height that is left; it scrolls on its own.
* **Effects** are smaller tiles, three per row. A tile shows a live number while it is on screen
  ("6 answers", "Average 7.4", "23 in the call", "Slide 4 of 18").
* **Now showing** (under Go live): the controls of the quiz, rating, poll, word cloud or map appear
  only while that activity is on screen, and disappear when you switch it off. The preview gets a
  little smaller meanwhile, so everything fits.
* **People in the call** only shows its card when it needs you (the count was not found, or you typed
  your own number). "Add by hand" for the map and word cloud sits behind a small "Add ... by hand" link.
* No slides in the slides folder: the Slides panel is a single line.
* On a **phone** (remote control) there are two tabs at the bottom: **Control** and **Chat**, with a
  badge counting new messages.

## Remote control from an iPad or phone (version 3.7)

Run your show from an iPad or phone next to you: the same SurplyLive window, over the Wi-Fi.

1. On the Mac: menu at the top right → **Remote control (iPad / phone)** → switch it **On**.
2. Point the camera of the iPad or phone at the QR code and tap the link. That is all.
3. Tip: in Safari, Share → **Add to Home Screen** gives you a SurplyLive icon that opens it directly.
4. The first time, macOS may ask whether SurplyLive (or Python) may accept incoming network
   connections: click **Allow**.

* Everything works from the iPad or phone: Go live, effects, timeline, slides, chat questions,
  quiz reveal, map, Settings. Opening folders on the Mac is left out there.
* Safe: the QR code holds a secret key. Devices without it get "not connected". **New code** in the
  same dialog makes a new key and disconnects every device that had the old one. Switching it
  **Off** closes the Wi-Fi door completely; your Stream Deck keeps working either way.
* The iPad or phone must be on the same Wi-Fi as the Mac. It uses port 8766 (`remote_port` under
  `server:` in `config.yaml` to change it). The preview is a bit smaller over Wi-Fi to keep it smooth.
* SurplyLive remembers whether remote control was on, and the key, so the Home Screen icon keeps
  working after a restart.

## Pre-show camera blur (version 3.6)

How blurred you are behind the pre-show is adjustable, from 0 (sharp) to 100 (very strong);
60 is the look it had before.

* **Default:** Settings → Pre-show → Blur (or `blur:` under `preshow:` in `config.yaml`).
* **Per scene:** Edit timeline → scene with Pre-show → **Camera blur** (None, Light, Soft, Medium,
  Strong, Very strong, or the default).
* **While it runs:** `http://127.0.0.1:8765/effect/preshow/blur?n=30` changes it at once, handy as
  a Stream Deck key. Also works as `.../effect/preshow?blur=30` when starting the pre-show.

The pre-show styles still darken the camera a little behind their texts, also at blur 0.

## Settings page (version 3.5)

All settings can now be changed inside SurplyLive: menu at the top right (the sliders icon) →
**Settings**. Every block of `config.yaml` has its own section (Video output, Colours, Slides,
Quiz, Live map, Pre-show and so on), with the explanations from the file shown under each field.

* On/off settings are switches, colours have a colour picker, choices are drop-down lists, and
  lists (poll questions, agenda) are one item per line. Quiz questions are cards with their
  answers and the right letter; **+ Add** makes a new one, **Remove** deletes one.
* **Save** (or ⌘S) writes `config.yaml` (the old version is kept as `config.yaml.bak`) and the
  effects use the new settings straight away. What is on screen stays on screen: a running
  countdown keeps counting, quiz votes and map pins stay.
* Video output, Camera, Stream Deck address and Chat reading need a restart of SurplyLive; the page
  says so when you change them.
* A typing mistake (like a colour that is not a colour) is refused with a message, and nothing is
  saved until it is fixed. **Close** with unsaved changes asks you to Save or Discard first.
* `config.yaml` stays a normal text file with its comments; "Open config.yaml (advanced)" in the
  same menu still opens it in TextEdit.

## Quiz and rating scale (version 3.4)

### Quiz (multiple choice)
Switch on **Quiz** (Effects → Moments, a scene, or the Stream Deck). A card beside you shows the
question with answers A to D; people type a letter in the chat and the bars grow live.
Press **Reveal**: the right answer turns green with a check, the others fade, and the people who
got it right are named, fastest first ("Ana, Sophie, Lena and 9 more"). Top right shows "8/14 right".

* Accepted: "C", "c", "C!", "Answer: C", "C) because..." and the answer typed out ("About 30%").
  A lowercase "a" at the start of a sentence ("a great question") is not a vote.
* One vote per person; a new letter changes it, until you reveal.
* Questions, answers (2 to 6) and the right letter are in `config.yaml` → `quiz:` → `questions:`.
  The window's Quiz card shows which answer is right (only you see that), lets you pick a question,
  and has Reveal, Next question and Clear. A timeline scene can pick a question number.

| Stream Deck key | URL | Icon |
|---|---|---|
| Show / hide the quiz | `http://127.0.0.1:8765/effect/quiz` | `quiz.png` |
| Reveal the answer (again: hide it) | `http://127.0.0.1:8765/effect/quiz/reveal` | `quiz-reveal.png` |
| Next question | `http://127.0.0.1:8765/effect/quiz/next` | `quiz-next.png` |
| Question 3 | `http://127.0.0.1:8765/effect/quiz/go?n=3` | |

### Rating scale
Switch on **Rating** and ask "How confident are you about AI at work, 1 to 10?". People type a
number; the big average glides along a coloured slider, with small bars showing how the answers
are spread.

* **Ask again (compare):** at the end of your talk, press it. The first round stays on the slider
  as a faint "Before 4.7" marker, the cloud of answers starts empty, and next to the new average
  a chip shows the change ("+3.0 since before"). In a timeline scene choose "Ask again and compare".
* The last round of each question is remembered in `ratings.json`, so the comparison still works
  if SurplyLive was restarted in between. **Clear** in the window forgets it.
* "7", "7/10", "7.5" all count; long messages with numbers in them do not.
* Questions, the range and the words at both ends: `config.yaml` → `rating:`.

| Stream Deck key | URL | Icon |
|---|---|---|
| Show / hide the rating | `http://127.0.0.1:8765/effect/rating` | `rating.png` |
| Ask again and compare | `http://127.0.0.1:8765/effect/rating/again` | `rating-again.png` |
| Next question | `http://127.0.0.1:8765/effect/rating/next` | |
| With your own question | `http://127.0.0.1:8765/effect/rating?text=How%20energetic%20do%20you%20feel%3F` | |

## Word cloud and people count (version 3.3)

### Word cloud
Ask a question ("One word: how do you feel today?") and switch on **Word cloud** (Effects →
Moments, a scene, or the Stream Deck). A card slides in beside you; every word typed in the
Teams or Zoom chat appears in it. The more people type a word, the bigger it grows, and the
words glide to new places as the cloud fills up. The most popular word is shown in yellow.

* Short answers stay together ("team spirit"); longer messages give their important words.
  Filler words ("I feel", "a bit", "very", "ik ben") are left out.
* Every person counts once per word. Words typed up to 2 minutes before you show the cloud count.
* The **Word cloud** card in the window lists the top words. **Next question** goes to the next
  question in `config.yaml` (`words:` → `questions:`) and empties the cloud. You can also type a
  word yourself, and a timeline scene can have its own question.

| Stream Deck key | URL | Icon |
|---|---|---|
| Show / hide the word cloud | `http://127.0.0.1:8765/effect/words` | `words.png` |
| Next question (empty cloud) | `http://127.0.0.1:8765/effect/words/next` | `words-next.png` |
| Empty the cloud | `http://127.0.0.1:8765/effect/words/reset` | `words-reset.png` |
| With your own question | `http://127.0.0.1:8765/effect/words?text=One%20word%3A%20what%20makes%20a%20team%20great%3F` | `words.png` |

### People in the call
**People count** (Effects → Overlays) shows a glass badge in a corner with a pulsing green live
dot and the number of people in the meeting. When people join, the number rolls up and a small
"+3" rises from the badge.

* **Zoom:** the number comes from Zoom's Participants button (always there in a meeting).
* **Teams:** from the number on the People button, or from the People panel when it is open.
* If the number is not found, the **People in the call** card in the window says so. Type your own
  number there (or use the Stream Deck), and press **Automatic** to go back.
* If Teams never shows a number, run `run_people_probe.command` during a meeting and send me the
  `people_probe.txt` it makes (it only notes where the meeting app shows people counts).
* `config.yaml` → `people:`: the corner, the text ("in the call"), and `adjust: -1` to leave
  yourself out of the count.

| Stream Deck key | URL | Icon |
|---|---|---|
| Show / hide the people count | `http://127.0.0.1:8765/effect/people` | `people.png` |
| Use your own number | `http://127.0.0.1:8765/effect/people/set?n=40` | |
| Back to the meeting's number | `http://127.0.0.1:8765/effect/people/auto` | |

## Version 3.0: provinces, and fewer effects

* The **Netherlands map** now shows the twelve provinces, each in a slightly different shade with
  its name in small letters. A province lights up as soon as someone from there answers.
  (Province borders: Natural Earth, public domain.)
* **Key word**, **Confetti** and **Warm glow** are gone. Their files are removed automatically the
  first time the new version starts. If a timeline scene used them, the scene simply skips them.
  Remove their Stream Deck keys yourself. Since 3.5.1 their old blocks are also removed from
  `config.yaml` automatically (backup in `config.yaml.bak`).

## Map choice: Europe, World or the Netherlands (version 2.9)

The live map comes in three versions. Choose one with **Europe | World | Netherlands** in the
**Live map** card (remembered for next time), per timeline scene (Edit → scene with Map →
"Map"), or from the Stream Deck. You can switch while the map is showing: it cross-fades.

* **Europe**: cities and towns from about 5,000 people, and every European country.
* **World**: cities from 15,000 people all over the world, and every country ("USA", "Brazilië").
  A name that exists twice prefers Europe (Valencia, Spain), unless the other one is far bigger.
* **Netherlands**: towns and villages from about 1,000 people, provinces and regions
  ("Friesland", "Brabant", "Twente") and the Wadden islands. Names prefer the Dutch place:
  "Bergen" is Bergen in Noord-Holland here, but Bergen in Norway on the Europe map.

Everyone keeps their answer when you switch maps. People who are not on the current map are
counted at the top right ("+3 outside this map") and appear when you switch to a bigger map.

| Stream Deck key | URL | Icon |
|---|---|---|
| Europe map (shows it; press again to hide) | `http://127.0.0.1:8765/effect/map/area?name=europe` | `map-europe.png` |
| World map | `http://127.0.0.1:8765/effect/map/area?name=world` | `map-world.png` |
| Netherlands map | `http://127.0.0.1:8765/effect/map/area?name=netherlands` | `map-netherlands.png` |
| Show the map with a choice | `http://127.0.0.1:8765/effect/map?area=world` | `map.png` |

The Netherlands map has its own line under the question (`prompt_netherlands` in
`config.yaml`, e.g. "Typ je woonplaats in de chat").

## Live map: "Where are you calling from?" (version 2.8)

Ask people to type their city or country in the Teams or Zoom chat. Switch on **Map**
(Effects → Moments, a timeline scene, or the Stream Deck) and a map of Europe slides in beside
you. Every person gets a glowing pin that drops onto their city, with a short bubble
("Ana · Lyon, France"). Places with more people get a bigger pin and a count ("Amsterdam ×3"),
the countries where people are light up, and the top right shows "19 people · 16 places".

* SurplyLive understands English, Dutch and local names: "Den Haag", "The Hague", "München",
  "Keulen", "Lissabon", "Gent", and whole sentences like "calling from Utrecht!" or
  "groeten uit Zwolle". A country alone ("Belgium", "Duitsland") puts the pin in that country.
* Small talk is ignored ("Nice to see you" is not Nice in France). Towns from about 5,000 people
  are known; a very small village is not, so suggest "village or nearest city".
* Answers typed up to 3 minutes **before** you show the map also count (`lookback_seconds`).
* One pin per person: if someone writes another place, their pin moves.
* The **Live map** card in the window lists the top places. Type a place and press **Add** to
  put a pin by hand (someone in the room, or a test). **Reset map** removes all pins.

| Stream Deck key | URL | Icon |
|---|---|---|
| Show / hide the map | `http://127.0.0.1:8765/effect/map` | `map.png` |
| Remove all pins | `http://127.0.0.1:8765/effect/map/reset` | `map-reset.png` |

Texts and colours: `config.yaml` → `effects:` → `map:` (title, prompt, pin colour; e.g.
`prompt: "Typ je woonplaats in de chat"`).
Map data: Natural Earth (public domain). Places: GeoNames (geonames.org, CC BY 4.0); the map
shows a small "Map: Natural Earth · Places: GeoNames" credit, as the licence asks.

## Pre-show styles (version 2.7)

The pre-show comes in three styles, chosen **per scene** in a timeline (Edit → scene →
Pre-show style), or as the default in `config.yaml` (`preshow:` → `style:`):

* **Glass ring** (`ring`): you fully blurred, rising specks of light, a glass disc with your logo,
  the countdown, a filling ring with a circling spark, and music bars.
* **Aurora** (`aurora`): soft drifting light over your blurred camera, a pulsing "Live soon",
  the countdown in a ring, the presentation title, and a "Now playing" card.
* **Editorial** (`editorial`): a calm magazine layout with a big title, countdown and time slot,
  a short agenda, and you behind frosted glass ("[name] is getting ready").

Each scene can also set its own texts: presentation title, the line under it, organisation and
date, your name, time slot and agenda (Editorial). Empty fields use the defaults from
`config.yaml`. The music bars move with the loudness of the music. Stream Deck:
`http://127.0.0.1:8765/effect/preshow?style=aurora` (also `ring`, `editorial`).

## Pre-show (version 2.6)

A full-screen waiting card before you start: your camera **heavily blurred** (people see you are
there, but not yet who), your **logo slowly growing and shrinking**, **"We start in"** with a big
countdown, an optional subtitle (e.g. the workshop name), and **music**. At zero it shows
"We're starting!". Settings: `config.yaml` → `effects:` → `preshow:`.

* **Pre-show** button (under Scenes), or as a scene in your timeline: choose minutes, or a start
  time (e.g. 10:00) so the countdown runs to that time.
* Stream Deck: `http://127.0.0.1:8765/effect/preshow` (`?minutes=10` or `?at=10:00` to set the
  countdown), icon `preshow.png`.

**Music.** By default a short placeholder loop plays (original, made with
`tools/make_preshow_music.py`, free to use). For your own track: put it in the **`music`** folder
(MP3, WAV, M4A): it is picked up by itself (the first file, alphabetically). To choose one of several files, set `music: your-track.mp3`. If a named file is not found, the window says so. Only use music you are allowed to use
(e.g. YouTube Audio Library, Pixabay Music, or a track you licensed). It fades in when the
pre-show starts and out when it ends.

**Important: getting the music into the meeting.** SurplyLive plays music on your Mac. Zoom and
Teams only send your *microphone* to participants and filter out your speakers. To let them hear
the music you need a virtual audio cable (the free **BlackHole 2ch**) and a one-time setup in
Audio MIDI Setup (an aggregate device of your microphone + BlackHole, chosen as the microphone in
Zoom/Teams). Then add BlackHole as a second output under `outputs:` in config.yaml. Ask your
developer for the step-by-step guide before installing anything.

## SurplyLive as a Mac app

Double-click **`make_app_mac.command`** once. It creates **SurplyLive** in your personal
Applications folder (`~/Applications`), with its own icon. From then on:
* Start it from **Launchpad** or **Spotlight** (Cmd+Space, type *SurplyLive*), or drag it to your **Dock**.
* No Terminal window. If something goes wrong, a message appears, and details are written to
  **`surplylive.log`** in the SurplyLive folder.
* **Start at login (optional):** System Settings → General → **Login Items & Extensions** →
  under "Open at Login" click **+** → choose SurplyLive (in your home folder → Applications).
* The first time, macOS asks again for the **camera** and (for polls) **Accessibility**, now for
  *SurplyLive* instead of Terminal. Allow both once.
* Moved the SurplyLive folder? Run `make_app_mac.command` again.
* `run_mac.command` keeps working too.

## Updating to a new version

1. Save the new **SurplyLive ZIP** in your **Downloads** folder (do not unzip it).
2. Double-click **`update_mac.command`** in your SurplyLive folder.

New settings that come with an update are **added to your `config.yaml` automatically** the next
time SurplyLive starts (only blocks that are missing; your own values stay as they are; a backup
is saved as `config.yaml.bak`). The log says what was added.

It copies in the new version, **keeps your own files** (`config.yaml`, the `slides` folder, your
`assets/logo.png`, remembered choices), removes macOS's "downloaded from the internet" flag so
you are not asked to approve scripts again, and updates the helpers. New example settings land in
`config.example.yaml`, so you can copy anything new into your own `config.yaml`.

## Step 0: test the camera route

### One-time preparation
1. **Python 3.14** from <https://www.python.org/downloads/macos/> (3.11 to 3.14 work; 3.15 is
   not supported yet by the virtual camera library). This is the only
   thing installed system-wide, and you do it yourself).
2. **OBS Studio 30 or newer** from <https://obsproject.com>.
3. Wake up the OBS virtual camera driver once:
   open OBS → click **Start Virtual Camera** → allow anything your computer asks →
   click **Stop Virtual Camera** → quit OBS. You never need to open OBS again after this.
   - macOS asks you to allow a "system extension". Where to find it:
     macOS 14/15: System Settings → General → Login Items & Extensions;
     macOS 26: System Settings → Privacy & Security → Media Extensions.
4. Run the setup: double-click **`setup_mac.command`**. It creates a private `.venv`
   folder *inside this folder*; nothing else on your computer changes.
   - The first time, macOS may say the file "can't be opened because it is from an
     unidentified developer". Right-click (or Control-click) the file → **Open** → **Open**.
     You only do this once per file.

### The test
1. Double-click **`run_step0_mac.command`**. A Terminal window opens and shows progress.
2. Open Zoom → Settings → Video → Camera → **OBS Virtual Camera**.
   (If it isn't in the list, quit Zoom completely and open it again.)
3. **You should see:** a slowly shifting rainbow, a white ball gliding smoothly left
   and right, and the clock ticking. The window prints the frame rate every 5 seconds;
   it should say about 30 fps.
4. Press Control+C (or close the Terminal window) to stop.

If the ball glides smoothly, Step 0 passed.

## Step 1: the control window

1. Double-click **`setup_mac.command`** again (it adds a few new pieces). Do this whenever
   I tell you the requirements changed.
2. Double-click **`run_mac.command`**. The SurplyLive window opens.
3. The first time, macOS asks: *"Terminal" would like to access the camera*. Click **Allow**.
   (The app runs inside Terminal, so Terminal is the name macOS shows.) If you missed it:
   System Settings → Privacy & Security → Camera → switch on **Terminal**, then restart the app.
4. Choose your camera in the **Camera** list. The app picks anything called "Elgato" by
   itself and remembers your choice next time. "Test pattern" works without any camera.
5. Press **Start camera output**, then pick **OBS Virtual Camera** in Zoom.
6. Close the window to quit.

The line under the button shows the frame rate (should be about 30 fps) and how long one frame
takes to build (must stay well under 33 ms).

### Changing settings
Open **`config.yaml`** in TextEdit, change a value, save, restart the app. It holds the
output size, the camera resolution and your colours (Marine Blue is the main one).

## Step 2: the effects

| Button | What it does | Web address |
|---|---|---|
| Countdown | Timer in the top-right corner; press again to stop | `http://127.0.0.1:8765/effect/countdown` |
| Logo | Your logo rests in a corner (on/off) | `http://127.0.0.1:8765/effect/logo` |
| Back in a moment | Calm full-screen card over a blurred camera (on/off) | `http://127.0.0.1:8765/effect/brb` |
| Clear all | Removes every effect | `http://127.0.0.1:8765/clear` |

Extras you can add to any address:
* `/on` or `/off` at the end switches an effect on or off for sure, e.g. `.../effect/brb/on`
* Countdown with a different length: `http://127.0.0.1:8765/effect/countdown?minutes=10`

**Try it:** with the app open, visit <http://127.0.0.1:8765/> in Safari. You get a page with a
button for each effect. The web addresses only work on your own Mac, and only while the app is open.

### Changing texts, colours and timings
Easiest: menu at the top right → **Settings** (see "Settings page" above). Everything is also in
**`config.yaml`** under `effects:`: countdown minutes, logo, the "Back in a
moment" text, poll questions, map texts and more. Save and restart the app.

### Your own logo
Save your logo as a PNG with a transparent background and name it **`logo.png`** in the
**`assets`** folder. Until then a "Your logo" placeholder is shown. Change its size or corner in
`config.yaml` under `logo:`.

### Adding a new effect
1. Copy **`effects/_example.py`** and name the copy, for example, `effects/hello.py` (no underscore).
2. Change the `title` and what it draws. Restart the app.
3. It appears as a button and at `http://127.0.0.1:8765/effect/hello` automatically.
Settings for it go in `config.yaml` under `effects:` → `hello:`.
If an effect has a mistake, the app still starts; the status line tells you which effect failed.

### Fonts
The app uses **Inter** (free, SIL Open Font License; see `fonts/Inter-LICENSE.txt`).

## Step 3: the Stream Deck

Every button uses the Stream Deck's **built-in "Website" action** with **"GET request in
background"** ticked. It calls the app's web address silently, no browser opens and no plugin
is needed. (BarRaider's API Ninja plugin is Windows-only, so it does not apply to a Mac.)

### Set up one button
1. Open the **Stream Deck** app on your Mac.
2. In the action list on the right, type **Website** in the search box (it sits under **System**).
3. Drag **Website** onto an empty key.
4. In the settings below the keys:
   * **URL:** paste the address from the table below, e.g. `http://127.0.0.1:8765/effect/logo`
   * Tick **GET request in background**.
   * **Title:** leave it empty (the icon already has a label).
5. Click the **icon square** next to Title → **Set from File** → choose the matching PNG from the
   **`stream-deck-icons`** folder.
6. Repeat for each effect.

| Key | URL | Icon |
|---|---|---|
| Countdown 5 min | `http://127.0.0.1:8765/effect/countdown` | `countdown.png` |
| Logo | `http://127.0.0.1:8765/effect/logo` | `logo.png` |
| Back in a moment | `http://127.0.0.1:8765/effect/brb` | `brb.png` |
| Clear all | `http://127.0.0.1:8765/clear` | `clear.png`, or the green `me.png` ("Me": back to just your camera) |

Extra idea: a "10 min" countdown key with `http://127.0.0.1:8765/effect/countdown?minutes=10`.

Tip: put all keys in their own Stream Deck **profile** or **folder** called "SurplyLive".

### If a key does nothing
1. Is the SurplyLive app open? The addresses only work while it runs.
2. Paste the address into Safari. If the effect appears, the app is fine and the key's URL or
   checkbox needs another look.
3. The icons can be re-made in your colours: `.venv/bin/python tools/make_icons.py`

## Step 4: slides beside you

Show your slide deck on the right, with you on the left (the camera moves over a little and the
area behind the slide darkens so the slide stands out).

### Getting your deck in
1. **PowerPoint:** File → Export → File Format **PDF** → Export.
   (Keynote: File → Export To → PDF. Google Slides: File → Download → PDF.)
2. Put the PDF in the **`slides`** folder inside SurplyLive. Several decks are fine.
   A folder of images (Slide1.png, Slide2.png ...) also works.
3. Restart the app. Choose your deck in the **Slides** list in the window.

### In the window
* **Slides** button: show / hide.  **‹ Back** / **Next ›**: previous / next slide.
* **Auto shape / Landscape / Portrait / Full screen:** Auto follows each slide's own shape.
  Landscape or Portrait force that shape; a slide of the other shape is cropped to fit.
  **Full screen** fills the whole picture with the slide (you are not visible; no frame or tilt).
* **Slide in / Fade:** how the slide appears.
* **3D tilt:** the slide turns slightly, as if it stands at an angle next to you (its left edge
  leans away). Switch it off for a flat slide. Stronger or softer: `tilt_amount` in `config.yaml`
  (`slides:`), e.g. 0.5 or 1.5.
* **Blur camera**, **Tint camera** (Marine Blue), **Frame** (thin white border).
The app remembers these choices. Fine-tuning (darkness, how far you move, slide size) is in
`config.yaml` under `slides:`.

### Stream Deck keys (Website action, "GET request in background" ticked)
| Key | URL | Icon |
|---|---|---|
| Slides on/off | `http://127.0.0.1:8765/effect/slides` | `slides.png` |
| Next slide | `http://127.0.0.1:8765/effect/slides/next` | `slide-next.png` |
| Previous slide | `http://127.0.0.1:8765/effect/slides/prev` | `slide-prev.png` |
| Back to slide 1 | `http://127.0.0.1:8765/effect/slides/first` | |
| Jump to slide 5 | `http://127.0.0.1:8765/effect/slides/go?n=5` | |
| Landscape / Portrait / Auto / Full screen | `http://127.0.0.1:8765/effect/slides/landscape` (or `/portrait`, `/auto`, `/full`) | |
| Next deck in the folder | `http://127.0.0.1:8765/effect/slides/deck` | |

Note: the slides are pictures of your deck, so animations and videos inside PowerPoint do not play.
After changing the deck, export the PDF again and choose it in the list (or restart the app).

## Step 5: Yes / No poll

A poll card at the bottom of the picture: the question in the middle, **Yes** on the left and
**No** on the right with live counts, the names of the latest voters, and a balance bar.
Each person counts once; if they change their answer, they move to the other side.

### Running a poll
* **Poll** button (or Stream Deck): starts the next question from `config.yaml`; press again to hide.
* People answer in the chat. The first word counts: *yes, ja, y, j, 👍* or *no, nee, n, 👎*
  (change the words under `poll:` in `config.yaml`).

| Key | URL | Icon |
|---|---|---|
| Poll on/off | `http://127.0.0.1:8765/effect/poll` | `poll.png` |
| Next question (votes cleared) | `http://127.0.0.1:8765/effect/poll/next` | `poll-next.png` |
| Clear the votes | `http://127.0.0.1:8765/effect/poll/reset` | |
| Your own question | `http://127.0.0.1:8765/effect/poll?text=Did%20you%20enjoy%20this%3F` | |
| Add a vote by hand | `http://127.0.0.1:8765/effect/poll/vote?name=Ana&answer=yes` | |

(`%20` is a space, `%3F` is a question mark.)

### Reading the Zoom chat
The app reads new messages from Zoom's chat panel on your Mac (the way a screen reader does).
Nothing leaves your Mac. The line **"Zoom chat:"** at the bottom of the window shows how it goes:

| It says | What to do |
|---|---|
| reading the chat | All good. |
| open the Chat panel in Zoom | Open Chat in the meeting (popped-out chat window also works). |
| Zoom is not running | Start or join the meeting. |
| allow Terminal under ... Accessibility | System Settings → Privacy & Security → Accessibility → switch on Terminal, restart the app. |
| Chat stopped being read after rebuilding the app (the Accessibility switch looks on) | macOS forgets the permission when SurplyLive.app is rebuilt. System Settings → Privacy & Security → Accessibility: select SurplyLive, remove it with the minus button, add it again with the plus button (it is in your Applications folder), then restart SurplyLive. From 4.1.2, make_app_mac.command clears the old entry itself, so macOS simply asks again. |

Good to know:
* Only messages sent **while the poll is showing** count. Older chat is ignored.
* Keep the chat panel open during the poll. While you **share your screen**, Zoom moves the chat to
  a floating window that may not be readable; test this once.
* Your own messages count too (handy for testing).
* Switch the reader off in `config.yaml`: `chat:` → `zoom: false`.
* If Zoom changes its layout in an update, run **`run_zoom_probe.command`** again and send the
  `zoom_chat_probe.txt` file to your developer.
